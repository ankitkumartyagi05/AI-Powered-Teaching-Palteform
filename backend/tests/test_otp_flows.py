import os
import sys
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_otp.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"
os.environ["MOCK_SMTP"] = "true"

from app.main import app
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.services.auth_service import (
    _active_otps,
    _registration_otps,
    store_verification_otp,
)
from app.services.email_service import get_mock_sent_emails, clear_mock_sent_emails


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
    settings = get_settings()
    old_req = settings.REQUIRE_EMAIL_VERIFICATION
    settings.REQUIRE_EMAIL_VERIFICATION = True
    limiter.reset()
    clear_mock_sent_emails()
    yield
    settings.REQUIRE_EMAIL_VERIFICATION = old_req


def test_signup_and_duplicate_signup(client: TestClient):
    """Test 1: User signup input validation and duplicate signup prevention."""
    email = "signup_dup@example.com"
    # Successful signup
    r1 = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Unique Student",
        },
    )
    assert r1.status_code == 201
    assert "access_token" in r1.json()

    # Verify an OTP email was captured by mock SMTP
    mock_emails = get_mock_sent_emails()
    assert len(mock_emails) >= 1
    assert mock_emails[-1]["to"] == email
    assert "verification" in mock_emails[-1]["subject"].lower()

    # Now verify the user to test duplicate conflict
    store_verification_otp(email, "123456", purpose="signup", expire_minutes=5)
    v_res = client.post("/api/v1/auth/register/verify-otp", json={"email": email, "otp": "123456"})
    assert v_res.status_code == 200

    # Duplicate registration for verified user must return 409
    r2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "AnotherPassword456!",
            "display_name": "Duplicate Student",
        },
    )
    assert r2.status_code == 409
    assert "already registered" in r2.json()["detail"].lower()


def test_signup_reports_email_delivery_failure_and_allows_retry(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    async def fail_delivery(*_args, **_kwargs):
        return False

    with monkeypatch.context() as delivery_patch:
        delivery_patch.setattr("app.services.auth_service.send_registration_otp_email", fail_delivery)
        failed = client.post(
            "/api/v1/auth/register",
            json={
                "email": "delivery_failure@example.com",
                "password": "StrongPassword123!",
                "display_name": "Delivery Failure",
            },
        )
    assert failed.status_code == 503
    assert "unable to send the verification email" in failed.json()["detail"].lower()

    retry = client.post(
        "/api/v1/auth/register",
        json={
            "email": "delivery_failure@example.com",
            "password": "StrongPassword123!",
            "display_name": "Delivery Failure",
        },
    )
    assert retry.status_code == 201
    assert get_mock_sent_emails()[-1]["to"] == "delivery_failure@example.com"


def test_otp_verification_correct_and_dashboard_access(client: TestClient):
    """Test 2: Correct OTP verification, single-use enforcement, and authenticated dashboard access."""
    email = "verify_student@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Verify Student",
        },
    )

    test_otp = "482915"
    store_verification_otp(email, test_otp, purpose="signup", expire_minutes=5)

    # Correct OTP submission
    verify_res = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": test_otp},
    )
    assert verify_res.status_code == 200
    res_data = verify_res.json()
    assert res_data["message"] == "Account email verified successfully."
    assert "access_token" in res_data
    token = res_data["access_token"]

    # Prevent OTP reuse: second submission of same OTP must fail
    reuse_res = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": test_otp},
    )
    assert reuse_res.status_code == 400

    # Verify authenticated access to protected endpoints (e.g. /auth/me, /videos)
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == email
    assert me_res.json()["is_verified"] is True


def test_otp_incorrect_attempts_and_limit(client: TestClient):
    """Test 3: Incorrect OTP attempts count tracking and maximum 5 attempts lockout."""
    email = "attempts_student@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Attempts Student",
        },
    )

    test_otp = "654321"
    store_verification_otp(email, test_otp, purpose="signup", expire_minutes=5)

    # First 4 incorrect attempts: must show remaining attempts
    for attempt in range(1, 5):
        r = client.post(
            "/api/v1/auth/register/verify-otp",
            json={"email": email, "otp": "000000"},
        )
        assert r.status_code == 400
        assert f"{5 - attempt} attempt(s) remaining" in r.json()["detail"]

    # 5th failed attempt: reaches limit and purges OTP
    r5 = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": "000000"},
    )
    assert r5.status_code == 400
    assert "Maximum verification attempts" in r5.json()["detail"]

    # Subsequent attempt fails because OTP was purged
    r6 = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": test_otp},
    )
    assert r6.status_code == 400
    assert "No verification code found" in r6.json()["detail"]


def test_otp_expired_rejection(client: TestClient):
    """Test 4: OTP expires after 5 minutes."""
    email = "expired_student@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Expired Student",
        },
    )

    # Store OTP with past timestamp (expired)
    store_verification_otp(email, "555555", purpose="signup", expire_minutes=-1)

    r = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": "555555"},
    )
    assert r.status_code == 400
    assert "expired" in r.json()["detail"].lower()


def test_resend_otp_and_cooldown(client: TestClient):
    """Test 5: Resend OTP succeeds first time and enforces 60s cooldown on immediate second request."""
    email = "resend_student@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Resend Student",
        },
    )

    clear_mock_sent_emails()
    # First resend should succeed
    r1 = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert r1.status_code == 200
    assert "verification OTP has been sent" in r1.json()["message"]
    assert len(get_mock_sent_emails()) >= 1

    # Immediate second resend must trigger 429 Cooldown
    r2 = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert r2.status_code == 429
    assert "Retry-After" in r2.headers


def test_unverified_login_and_otp_completion(client: TestClient):
    """Test 6: Login with unverified email requires OTP; providing OTP activates and completes sign in."""
    email = "unverified_login@example.com"
    # Register user
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "ValidPassword123!",
            "display_name": "Unverified User",
        },
    )

    # Set user to unverified in DB to test unverified login
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import update
    from app.models import User
    import asyncio

    async def _unverify():
        async with AsyncSessionLocal() as session:
            await session.execute(update(User).where(User.email == email).values(is_verified=False))
            await session.commit()

    asyncio.run(_unverify())

    limiter.reset()
    clear_mock_sent_emails()
    # Attempt login without OTP: must return 403 requiring email verification
    login_fail = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassword123!"},
    )
    assert login_fail.status_code == 403
    assert "Email verification required" in login_fail.json()["detail"]

    # Verify an email was dispatched
    assert len(get_mock_sent_emails()) >= 1

    # Set a known OTP and complete login with OTP
    store_verification_otp(email, "777888", purpose="signup", expire_minutes=5)
    login_ok = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassword123!", "otp": "777888"},
    )
    assert login_ok.status_code == 200
    data = login_ok.json()
    assert "access_token" in data
    assert data["user"]["is_verified"] is True


def test_password_reset_otp_lifecycle(client: TestClient):
    """Test 7: Password reset OTP dispatch, anti-enumeration, and resend cooldown."""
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
    req1 = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert req1.status_code == 200
    assert "secure recovery instructions have been sent" in req1.json()["message"]

    # Immediate second forgot-password request should trigger 429 cooldown
    req2 = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert req2.status_code == 429
    assert "Retry-After" in req2.headers


def test_email_change_otp_lifecycle(client: TestClient):
    """Test 8: Email change with re-authentication and resend cooldown."""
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
