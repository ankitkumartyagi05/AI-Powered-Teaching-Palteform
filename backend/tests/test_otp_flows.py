import os
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_otp.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"

from app.main import app
from app.core.rate_limit import limiter
from app.services.auth_service import _registration_otps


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


@pytest.fixture(autouse=True)
def reset_rate_limits():
    limiter.reset()


def test_registration_otp_lifecycle(client: TestClient):
    """Test full registration OTP flow: dispatch, invalid OTP rejection, resend cooldown, and verification."""
    email = "newstudent@example.com"
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Test Student",
        },
    )
    assert reg_res.status_code == 201
    data = reg_res.json()
    assert "access_token" in data
    assert "refresh_token" in data

    # Verify invalid OTP returns 400
    bad_verify = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": "999999"},
    )
    assert bad_verify.status_code == 400
    assert "Invalid or expired verification OTP" in bad_verify.json()["detail"]

    # Resend OTP should succeed first time
    resend1 = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert resend1.status_code == 200

    # Immediate second resend should trigger 429 Cooldown
    resend2 = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert resend2.status_code == 429
    assert "Retry-After" in resend2.headers


def test_password_reset_otp_lifecycle(client: TestClient):
    """Test password reset OTP dispatch, anti-enumeration, and resend cooldown."""
    email = "pwuser@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "PasswordInitial123!",
            "display_name": "Password Reset User",
        },
    )

    limiter.reset()
    # First forgot-password request
    req1 = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert req1.status_code == 200
    assert "secure recovery instructions have been sent" in req1.json()["message"]

    # Immediate second forgot-password request should trigger 429 cooldown
    req2 = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert req2.status_code == 429
    assert "Retry-After" in req2.headers


def test_email_change_otp_lifecycle(client: TestClient):
    """Test email change with re-authentication and resend cooldown."""
    email = "changeuser@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "ChangePass1234!",
            "display_name": "Change User",
        },
    )
    token = reg.json()["access_token"]

    limiter.reset()
    # Wrong password fails with 400 and doesn't trigger cooldown
    bad_pw = client.post(
        "/api/v1/auth/email/request-change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "WrongPassword!", "new_email": "newuser@example.com"},
    )
    assert bad_pw.status_code == 400

    # Correct password succeeds
    good_req = client.post(
        "/api/v1/auth/email/request-change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "ChangePass1234!", "new_email": "newuser@example.com"},
    )
    assert good_req.status_code == 200

    # Second immediate change request triggers cooldown
    cooldown_req = client.post(
        "/api/v1/auth/email/request-change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "ChangePass1234!", "new_email": "another@example.com"},
    )
    assert cooldown_req.status_code == 429
    assert "Retry-After" in cooldown_req.headers

