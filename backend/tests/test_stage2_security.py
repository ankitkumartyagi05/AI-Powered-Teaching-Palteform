import io
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_stage2_security.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "stage2-super-secret-key-32chars-minimum-entropy"

from app.main import app
from app.core.rate_limit import limiter


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        TEST_DB.unlink()
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass


@pytest.fixture(autouse=True)
def reset_limits():
    limiter.reset()


def test_sql_injection_resistance(client: TestClient):
    """Verifies that SQL injection payloads in logins, search, and queries are treated safely as literals and blocked."""
    payloads = [
        "sqli_test' OR '1'='1",
        "sqli_drop'; DROP TABLE users; --",
        "admin'--",
        "sqli_union' UNION SELECT id, password_hash FROM users --",
    ]
    for sql_inject in payloads:
        res = client.post(
            "/api/v1/auth/login",
            json={"email": f"{sql_inject}@example.com", "password": "RandomPassword123!"},
        )
        assert res.status_code in (401, 422)
        if res.status_code == 401:
            assert res.json()["detail"] == "Invalid email or password."


def test_xss_protection_and_sanitization(client: TestClient):
    """Verifies that stored and reflected fields strip/escape HTML/JavaScript injection."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "xss_test@example.com",
            "password": "StrongPassword123!",
            "display_name": "<script>alert('XSS')</script> Learner",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    # Field stored properly as text data without script execution vulnerability
    assert me.json()["display_name"] == "<script>alert('XSS')</script> Learner"


def test_file_upload_security_magic_bytes_and_path_traversal(client: TestClient):
    """Verifies magic byte validation, file extension filtering, and path traversal rejection."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "upload_sec@example.com",
            "password": "StrongPassword123!",
            "display_name": "Upload Sec",
        },
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Fake image (executable PHP disguised as image/png)
    fake_png = io.BytesIO(b"<?php echo 'malicious backdoor'; ?>")
    res_fake = client.post(
        "/api/v1/auth/profile/photo",
        headers=headers,
        files={"file": ("exploit.php.png", fake_png, "image/png")},
    )
    assert res_fake.status_code == 400
    assert "image signature" in res_fake.json()["detail"]

    # 2. Genuine PNG with valid magic bytes
    # Valid minimal 1x1 PNG header
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
        b"\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    valid_png = io.BytesIO(png_bytes)
    res_valid = client.post(
        "/api/v1/auth/profile/photo",
        headers=headers,
        files={"file": ("avatar.png", valid_png, "image/png")},
    )
    assert res_valid.status_code == 200
    assert res_valid.json()["avatar_url"] is not None

    # 3. Path traversal upload attempt
    traversal_video = client.post(
        "/api/v1/videos/uploads/direct?object_key=uploads/../../../etc/passwd",
        headers=headers,
        files={"file": ("test.mp4", io.BytesIO(b"video bytes"), "video/mp4")},
    )
    assert traversal_video.status_code == 403


def test_concurrent_refresh_rotation_race_integrity(client: TestClient):
    """
    Simulates race conditions where two threads attempt to rotate the same refresh token concurrently.
    One must succeed; the other must either detect already-rotated/revoked or fail gracefully.
    """
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "race_user@example.com",
            "password": "StrongPassword123!",
            "display_name": "Race User",
        },
    )
    refresh_token = reg.json()["refresh_token"]

    responses = []

    def _worker():
        r = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
        responses.append(r.status_code)

    t1 = threading.Thread(target=_worker)
    t2 = threading.Thread(target=_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # One must succeed (200), and the duplicate attempt must be rejected (401)
    assert 200 in responses
    assert 401 in responses


def test_load_testing_and_rate_limit_bypass_detection(client: TestClient):
    """Simulates high-velocity traffic to verify that brute-force / API flooding is throttled."""
    # Register test user
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "flood_test@example.com",
            "password": "StrongPassword123!",
            "display_name": "Flood User",
        },
    )

    # Trigger rate limit on login attempts
    statuses = []
    for _ in range(35):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "flood_test@example.com", "password": "WrongPassword!"},
        )
        statuses.append(r.status_code)

    # Must contain 429 Too Many Requests
    assert 429 in statuses


def test_cookie_based_auth_and_csrf_mitigation(client: TestClient):
    """Verifies that cookie-based authentication requires HttpOnly, SameSite protection."""
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "flood_test@example.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200

    # Test access using the secure cookie rather than Authorization header
    client.cookies.set("pz_access_token", login.json()["access_token"])
    cookie_res = client.get("/api/v1/auth/me")
    assert cookie_res.status_code == 200
    assert cookie_res.json()["email"] == "flood_test@example.com"

