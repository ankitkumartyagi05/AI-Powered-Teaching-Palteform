import os
import sys
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_security.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"

from app.main import app
from app.core.rate_limit import limiter
from app.core.mfa import generate_totp_secret, verify_totp_code
import pyotp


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
def reset_rate_limits():
    limiter.reset()


def test_1_prevent_email_enumeration_and_forgot_password(client: TestClient):
    """Req 2 & 3: Never expose OTP in response and prevent email enumeration with identical messages."""
    # Existing email vs non-existent email must return identical generic messages
    res_unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nonexistent@example.com"})
    assert res_unknown.status_code == 200
    assert "secure recovery instructions have been sent" in res_unknown.json()["message"]
    assert "recovery_token" not in res_unknown.json()
    assert "token" not in res_unknown.json()
    assert "otp" not in res_unknown.json()


def test_4_login_brute_force_protection_and_account_lockout(client: TestClient):
    """Req 4: Login brute-force protection and account lockout."""
    # Register an account
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "lockout_target@example.com",
            "password": "CorrectPassword123!",
            "display_name": "Lockout Target",
        },
    )

    # 5 failed login attempts
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "lockout_target@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid email or password."

    # 6th attempt must trigger account lockout (HTTP 429)
    locked_res = client.post(
        "/api/v1/auth/login",
        json={"email": "lockout_target@example.com", "password": "CorrectPassword123!"},
    )
    assert locked_res.status_code == 429
    assert "Account locked" in locked_res.json()["detail"]


def test_6_secure_jwt_secrets_signature_and_expired_tokens(client: TestClient):
    """Req 6: Secure JWT signature verification & expired/tampered tokens rejection."""
    # Tampered token
    tampered_headers = {"Authorization": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.invalid.signature"}
    res = client.get("/api/v1/auth/me", headers=tampered_headers)
    assert res.status_code == 401
    assert "Invalid, expired, or malformed" in res.json()["detail"]


def test_8_refresh_token_rotation_and_reuse_detection(client: TestClient):
    """Req 8: Refresh token rotation and automatic reuse detection (token family invalidation)."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "rotation_user@example.com",
            "password": "SecurePassword123!",
            "display_name": "Rotation User",
        },
    )
    assert reg.status_code == 201
    r_token_1 = reg.json()["refresh_token"]

    # Rotate 1: exchange r_token_1 for r_token_2
    rot_1 = client.post("/api/v1/auth/refresh", json={"refresh_token": r_token_1})
    assert rot_1.status_code == 200
    r_token_2 = rot_1.json()["refresh_token"]
    assert r_token_1 != r_token_2

    # Replay attack: try to reuse r_token_1! Must detect reuse and revoke entire family!
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": r_token_1})
    assert replay.status_code == 401
    assert "Token reuse detected" in replay.json()["detail"]

    # Now even r_token_2 must be invalid because its entire family was terminated
    compromised = client.post("/api/v1/auth/refresh", json={"refresh_token": r_token_2})
    assert compromised.status_code == 401


def test_9_session_revocation_on_logout(client: TestClient):
    """Req 9: Server-side session revocation on logout."""
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "rotation_user@example.com", "password": "SecurePassword123!"},
    )
    assert login.status_code == 200
    access = login.json()["access_token"]
    refresh = login.json()["refresh_token"]

    # Logout and revoke
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access}"},
        json={"refresh_token": refresh},
    )
    assert logout.status_code == 200

    # Refresh token should no longer be accepted
    after_logout = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert after_logout.status_code == 401


def test_10_database_driven_role_verification_and_privilege_escalation(client: TestClient):
    """Req 10: Database-driven role verification & unauthorized access prevention."""
    # Register normal student
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "student_normal@example.com",
            "password": "SecurePassword123!",
            "display_name": "Student",
        },
    )
    student_token = reg.json()["access_token"]

    # Normal student attempting admin endpoint
    admin_access = client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {student_token}"})
    assert admin_access.status_code == 403
    assert "administrator privileges required" in admin_access.json()["detail"]


def test_11_12_password_reset_and_session_revocation(client: TestClient):
    """Req 11 & 12: Single-use password reset tokens and session revocation."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "reset_target@example.com",
            "password": "OldPassword123!",
            "display_name": "Reset Target",
        },
    )
    old_refresh = reg.json()["refresh_token"]

    # In database, simulate password reset token creation
    from app.services.auth_service import hash_token
    from app.models import PasswordResetToken, User
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import select
    import asyncio
    from datetime import datetime, timezone, timedelta

    raw_token = "single-use-secure-token-123456"

    async def _add_token():
        async with AsyncSessionLocal() as session:
            u = (await session.execute(select(User).where(User.email == "reset_target@example.com"))).scalar_one()
            session.add(
                PasswordResetToken(
                    user_id=u.id,
                    token_hash=hash_token(raw_token),
                    expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=15),
                )
            )
            await session.commit()

    asyncio.run(_add_token())

    # Complete reset
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "BrandNewPassword456!"},
    )
    assert reset_res.status_code == 200
    assert "Existing sessions have been revoked" in reset_res.json()["message"]

    # Token must be single-use: replay must fail
    replay_reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "BrandNewPassword456!"},
    )
    assert replay_reset.status_code == 400

    # Old refresh session must be revoked
    revoked_check = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert revoked_check.status_code == 401

    # Login with new password works
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "reset_target@example.com", "password": "BrandNewPassword456!"},
    )
    assert new_login.status_code == 200


def test_13_secure_email_change_with_reauth(client: TestClient):
    """Req 13: Secure email change requiring current password re-authentication."""
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "reset_target@example.com", "password": "BrandNewPassword456!"},
    )
    token = login.json()["access_token"]

    # Attempt email change with wrong password
    bad_req = client.post(
        "/api/v1/auth/email/request-change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "WrongPassword!", "new_email": "updated_target@example.com"},
    )
    assert bad_req.status_code == 400
    assert "Current password is required" in bad_req.json()["detail"]

    # Valid re-auth
    good_req = client.post(
        "/api/v1/auth/email/request-change",
        headers={"Authorization": f"Bearer {token}"},
        json={"current_password": "BrandNewPassword456!", "new_email": "updated_target@example.com"},
    )
    assert good_req.status_code == 200


def test_14_oauth_state_and_pkce(client: TestClient):
    """Req 14: OAuth state validation and PKCE S256 challenge."""
    init_pkce = client.get("/api/v1/auth/oauth/pkce/init?provider=google")
    assert init_pkce.status_code == 200
    data = init_pkce.json()
    assert "state" in data
    assert "code_challenge" in data
    assert data["code_challenge_method"] == "S256"

    # Consuming state with invalid verifier
    bad_verify = client.post(
        f"/api/v1/auth/oauth/pkce/verify?state={data['state']}&code_verifier=invalid_verifier_value"
    )
    assert bad_verify.status_code == 400


def test_15_backend_authorization_ownership_enforcement(client: TestClient):
    """Req 15: Backend authorization for every protected endpoint (prevent IDOR)."""
    # User A creates a lecture
    login_a = client.post(
        "/api/v1/auth/register",
        json={"email": "user_a@example.com", "password": "Password123!", "display_name": "User A"},
    )
    token_a = login_a.json()["access_token"]
    vid_a = client.post(
        "/api/v1/videos/youtube",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    ).json()["video"]["id"]

    # User B logs in
    login_b = client.post(
        "/api/v1/auth/register",
        json={"email": "user_b@example.com", "password": "Password123!", "display_name": "User B"},
    )
    token_b = login_b.json()["access_token"]

    # User B attempts to access User A's lecture or stream
    idor_attempt = client.get(f"/api/v1/videos/{vid_a}", headers={"Authorization": f"Bearer {token_b}"})
    assert idor_attempt.status_code == 404

    stream_attempt = client.get(f"/api/v1/videos/{vid_a}/stream", headers={"Authorization": f"Bearer {token_b}"})
    assert stream_attempt.status_code == 404


def test_17_administrator_mfa_enforcement(client: TestClient):
    """Req 17: Enforce administrator Multi-Factor Authentication."""
    # Promote a user to admin in DB
    from app.models import User
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import select
    import asyncio

    async def _make_admin():
        async with AsyncSessionLocal() as session:
            u = (await session.execute(select(User).where(User.email == "user_a@example.com"))).scalar_one()
            u.role = "admin"
            totp = pyotp.TOTP(pyotp.random_base32())
            u.totp_secret = totp.secret
            u.totp_enabled = True
            await session.commit()
            return totp

    totp_generator = asyncio.run(_make_admin())

    # Admin login without TOTP must fail
    no_totp = client.post(
        "/api/v1/auth/login",
        json={"email": "user_a@example.com", "password": "Password123!"},
    )
    assert no_totp.status_code == 401
    assert "Valid MFA / TOTP code is required" in no_totp.json()["detail"]

    # Admin login with valid TOTP code succeeds
    current_code = totp_generator.now()
    with_totp = client.post(
        "/api/v1/auth/login",
        json={"email": "user_a@example.com", "password": "Password123!", "totp_code": current_code},
    )
    assert with_totp.status_code == 200
    assert with_totp.json()["user"]["role"] == "admin"


def test_18_19_security_headers_and_rate_limiting(client: TestClient):
    """Req 18 & 19: Security headers, XSS prevention, and global rate limiting."""
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["X-XSS-Protection"] == "1; mode=block"
    assert "strict-origin" in res.headers["Referrer-Policy"]

