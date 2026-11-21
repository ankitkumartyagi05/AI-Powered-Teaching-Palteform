import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_captcha.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"
os.environ["OTP_HASH_SECRET"] = "separate-otp-hmac-secret-for-test-suite-32chars"

from app.main import app
from app.services.captcha_service import (
    _active_captchas,
    generate_captcha,
    verify_captcha,
    CaptchaEntry,
)
from app.core.security import hash_token
from auth_helpers import verify_registration


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass


def test_captcha_generation_endpoint(client: TestClient):
    """Req: /api/v1/auth/captcha returns valid captcha_id and SVG markup."""
    res = client.get("/api/v1/auth/captcha")
    assert res.status_code == 200
    data = res.json()
    assert "captcha_id" in data
    assert "captcha_svg" in data
    assert len(data["captcha_id"]) == 32
    assert "<svg" in data["captcha_svg"]
    assert "</svg>" in data["captcha_svg"]


def test_captcha_service_validation():
    """Verify correct answer passes and single-use consumption works."""
    cid, svg = generate_captcha()
    assert cid in _active_captchas

    # Retrieve answer hash
    entry = _active_captchas[cid]
    test_code = "XYZ99"
    entry.answer_hash = hash_token(test_code)

    # Wrong code must fail
    ok, err = verify_captcha(cid, "WRONG1")
    assert not ok
    assert "Incorrect CAPTCHA code" in err

    # Re-generate and verify correct code passes
    cid2, _ = generate_captcha()
    _active_captchas[cid2].answer_hash = hash_token("TEST2")
    ok, msg = verify_captcha(cid2, "test2")  # Case insensitive
    assert ok
    assert "successfully" in msg

    # Replay attempt on consumed captcha must fail
    ok2, err2 = verify_captcha(cid2, "test2")
    assert not ok2
    assert "expired or already been used" in err2


def test_login_with_captcha_validation(client: TestClient):
    """Test login enforces CAPTCHA validation."""
    # First create a test user
    client.post(
        "/api/v1/auth/register",
        json={"email": "captcha_user@example.com", "password": "Password123!", "display_name": "Captcha User"},
    )
    verify_registration(client, "captcha_user@example.com")

    # 1. Attempt login with invalid captcha
    bad_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "captcha_user@example.com",
            "password": "Password123!",
            "captcha_id": "invalid_cid_123",
            "captcha_code": "XXXXX",
        },
    )
    assert bad_login.status_code == 400
    assert "CAPTCHA" in bad_login.json()["detail"]

    # 2. Attempt login with valid captcha
    cid, _ = generate_captcha()
    _active_captchas[cid].answer_hash = hash_token("ABC12")

    good_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "captcha_user@example.com",
            "password": "Password123!",
            "captcha_id": cid,
            "captcha_code": "abc12",
        },
    )
    assert good_login.status_code == 200
    assert "access_token" in good_login.json()


def test_register_with_captcha_validation(client: TestClient):
    """Test signup enforces CAPTCHA validation."""
    # 1. Attempt signup with invalid captcha
    bad_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new_captcha_reg@example.com",
            "password": "Password123!",
            "display_name": "New Reg",
            "captcha_id": "fake_cid_999",
            "captcha_code": "BADCODE",
        },
    )
    assert bad_reg.status_code == 400
    assert "CAPTCHA" in bad_reg.json()["detail"]

    # 2. Attempt signup with valid captcha
    cid, _ = generate_captcha()
    _active_captchas[cid].answer_hash = hash_token("PASS5")

    good_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new_captcha_reg@example.com",
            "password": "Password123!",
            "display_name": "New Reg",
            "captcha_id": cid,
            "captcha_code": "pass5",
        },
    )
    assert good_reg.status_code == 201
    assert "access_token" not in good_reg.json()
    verified = verify_registration(client, "new_captcha_reg@example.com")
    assert "access_token" in verified.json()
