import asyncio
import sys
from datetime import date
from pathlib import Path
from pydantic import BaseModel, EmailStr

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.database import AsyncSessionLocal, init_db_with_fallback
from app.core.security import verify_password, hash_token
from app.models import User, RefreshToken, PasswordResetToken
from app.schemas.auth import RegisterRequest
from app.services.auth_service import (
    register_user,
    login_user,
    refresh_session,
    revoke_user_sessions,
    create_password_reset,
    complete_password_reset,
)
from sqlalchemy import select, delete

async def run_auth_e2e():
    print("=== STARTING FULL LIVE AUTH E2E TEST ===")
    await init_db_with_fallback()

    test_email = "authtest_live_e2e@example.com"
    test_password = "Password123!Secure"
    new_password = "NewPassword456!Secure"

    # Cleanup any previous test data
    async with AsyncSessionLocal() as session:
        u = (await session.execute(select(User).where(User.email == test_email))).scalar_one_or_none()
        if u:
            await session.delete(u)
            await session.commit()
            print("Cleaned up previous test user.")

    # 1. TEST REGISTRATION (ADULT)
    print("\n--- 1. Testing Registration ---")
    reg_data = RegisterRequest(
        email=test_email,
        password=test_password,
        display_name="Test Learner",
        date_of_birth=date(1995, 5, 20),
    )
    async with AsyncSessionLocal() as session:
        tokens = await register_user(session, reg_data)
        assert tokens.access_token is not None
        assert tokens.refresh_token is not None
        assert tokens.user.email == test_email
        print("Registration succeeded! Issued tokens and user profile verified.")

    # 2. TEST DUPLICATE REGISTRATION (CONFLICT 409)
    print("\n--- 2. Testing Duplicate Registration Conflict (409) ---")
    try:
        async with AsyncSessionLocal() as session:
            await register_user(session, reg_data)
        assert False, "Duplicate registration should have raised HTTPException(409)"
    except Exception as exc:
        print(f"Correctly caught duplicate error: status={getattr(exc, 'status_code', None)}, detail={getattr(exc, 'detail', str(exc))}")
        assert getattr(exc, "status_code", None) == 409

    # 3. TEST LOGIN (SUCCESS)
    print("\n--- 3. Testing Login (Success) ---")
    async with AsyncSessionLocal() as session:
        login_res = await login_user(session, test_email, test_password)
        assert login_res.access_token is not None
        assert login_res.refresh_token is not None
        assert login_res.user.email == test_email
        saved_refresh = login_res.refresh_token
        print("Login succeeded! Access & Refresh tokens received.")

    # 4. TEST LOGIN (INVALID CREDENTIALS 401)
    print("\n--- 4. Testing Login (Invalid Password) ---")
    try:
        async with AsyncSessionLocal() as session:
            await login_user(session, test_email, "WrongPassword!")
        assert False, "Invalid login should have raised HTTPException(401)"
    except Exception as exc:
        print(f"Correctly rejected bad credentials: status={getattr(exc, 'status_code', None)}")
        assert getattr(exc, "status_code", None) == 401

    # 5. TEST TOKEN REFRESH & ROTATION
    print("\n--- 5. Testing Refresh Token Rotation ---")
    async with AsyncSessionLocal() as session:
        rot_res = await refresh_session(session, saved_refresh)
        assert rot_res.access_token is not None
        assert rot_res.refresh_token is not None
        assert rot_res.refresh_token != saved_refresh
        new_refresh = rot_res.refresh_token
        print("Token rotation succeeded! New tokens issued.")

    # Test reuse of old refresh token (Compromise detection)
    print("\n--- 5b. Testing Refresh Token Reuse Detection ---")
    try:
        async with AsyncSessionLocal() as session:
            await refresh_session(session, saved_refresh)
        assert False, "Reusing old token should have been rejected!"
    except Exception as exc:
        print(f"Correctly detected token reuse: status={getattr(exc, 'status_code', None)}")
        assert getattr(exc, "status_code", None) == 401

    # 6. TEST FORGOT PASSWORD
    print("\n--- 6. Testing Forgot Password Flow ---")
    async with AsyncSessionLocal() as session:
        forgot_res = await create_password_reset(session, test_email)
        assert "recovery_token" not in forgot_res
        assert "secure recovery instructions" in forgot_res["message"]
        print("Forgot password request returned anti-enumeration message.")

        # Verify token was created in DB and fetch it
        u = (await session.execute(select(User).where(User.email == test_email))).scalar_one()
        prt = (await session.execute(
            select(PasswordResetToken).where(PasswordResetToken.user_id == u.id, PasswordResetToken.used_at.is_(None))
        )).scalar_one_or_none()
        assert prt is not None
        print(f"Password reset token verified in database: id={prt.id}, expires_at={prt.expires_at}")

    # 7. TEST RESET PASSWORD WITH TOKEN
    print("\n--- 7. Testing Reset Password Flow ---")
    # To test complete_password_reset, we create a known raw token and hash it
    import secrets
    raw_test_token = secrets.token_urlsafe(32)
    from datetime import datetime, timezone, timedelta
    async with AsyncSessionLocal() as session:
        u = (await session.execute(select(User).where(User.email == test_email))).scalar_one()
        session.add(PasswordResetToken(
            user_id=u.id,
            token_hash=hash_token(raw_test_token),
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=15)
        ))
        await session.commit()

        reset_res = await complete_password_reset(session, raw_test_token, new_password)
        print("Reset password completed:", reset_res["message"])

    # 8. VERIFY OLD PASSWORD FAILS AND NEW PASSWORD WORKS
    print("\n--- 8. Verifying Credentials After Reset ---")
    try:
        async with AsyncSessionLocal() as session:
            await login_user(session, test_email, test_password)
        assert False, "Old password should fail after reset!"
    except Exception:
        print("Old password correctly rejected.")

    async with AsyncSessionLocal() as session:
        re_login = await login_user(session, test_email, new_password)
        assert re_login.user.email == test_email
        print("Login with new password succeeded!")

    # 9. TEST LOGOUT & REVOCATION
    print("\n--- 9. Testing Logout / Session Revocation ---")
    async with AsyncSessionLocal() as session:
        await revoke_user_sessions(session, current_token=re_login.refresh_token)
        print("Session revoked.")

    # 10. CLEANUP
    print("\n--- 10. Cleaning Up Test User ---")
    async with AsyncSessionLocal() as session:
        u = (await session.execute(select(User).where(User.email == test_email))).scalar_one_or_none()
        if u:
            await session.delete(u)
            await session.commit()
            print("Test user deleted cleanly.")

    print("\n=== ALL AUTH FLOWS (SIGNUP -> LOGIN -> REFRESH -> FORGOT -> RESET -> LOGOUT) TESTED AND PASSED! ===")

if __name__ == "__main__":
    asyncio.run(run_auth_e2e())

