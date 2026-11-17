import logging
import secrets
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)
from typing import Dict, Optional, Tuple
from fastapi import BackgroundTasks, HTTPException, Response, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_security_event
from app.core.config import get_settings
from app.core.mfa import generate_totp_qr_png_base64, generate_totp_secret, get_totp_provisioning_uri, verify_totp_code
from app.core.rate_limit import limiter
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models import ConsentRecord, EmailChangeRequest, PasswordResetToken, RefreshToken, User, Video
from app.schemas.auth import TokenResponse, UserResponse
from app.services.email_service import (
    send_email_change_otp_email,
    send_password_reset_otp_email,
    send_registration_otp_email,
)

MIN_DOB = date(1962, 1, 1)
HTTP_422_UNPROCESSABLE_CONTENT = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)


def is_expired(expires_at: Optional[datetime]) -> bool:
    """Check expiry cleanly supporting both offset-naive and offset-aware datetimes across engines."""
    if expires_at is None:
        return True
    now = datetime.now(timezone.utc)
    target = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at.astimezone(timezone.utc)
    return target < now


def compute_age(dob: Optional[date]) -> Optional[int]:
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def validate_dob_and_guardian(
    dob: Optional[date],
    guardian_name: Optional[str],
    guardian_relationship: Optional[str],
    guardian_phone: Optional[str],
) -> None:
    if not dob:
        return
    today = date.today()
    if dob < MIN_DOB or dob > today:
        raise HTTPException(
            status_code=HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Date of birth must be between {MIN_DOB.isoformat()} and {today.isoformat()}.",
        )
    age = compute_age(dob)
    if age is not None and age < 18:
        if not (guardian_name and guardian_relationship and guardian_phone):
            raise HTTPException(
                status_code=HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Guardian name, relationship, and phone are required for learners under 18.",
            )


def user_to_response(user: User) -> UserResponse:
    age = compute_age(user.date_of_birth)
    avatar_url = f"/api/v1/auth/avatar/{user.id}" if user.avatar_object_key else None
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        is_active=user.is_active,
        is_verified=bool(getattr(user, "is_verified", True)),
        totp_enabled=bool(user.totp_enabled),
        avatar_url=avatar_url,
        date_of_birth=user.date_of_birth,
        age=age,
        is_minor=bool(age is not None and age < 18),
        phone=user.phone,
        institution=user.institution,
        grade_or_course=user.grade_or_course,
        learning_goal=user.learning_goal,
        bio=user.bio,
        city=user.city,
        preferred_theme=user.preferred_theme or "light",
        guardian_name=user.guardian_name,
        guardian_relationship=user.guardian_relationship,
        guardian_phone=user.guardian_phone,
        guardian_email=user.guardian_email,
        created_at=user.created_at,
    )


def attach_secure_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Stores authentication tokens in secure, HttpOnly, SameSite cookies."""
    settings = get_settings()
    access_max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    refresh_max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400

    response.set_cookie(
        key="pz_access_token",
        value=access_token,
        max_age=access_max_age,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        key="pz_refresh_token",
        value=refresh_token,
        max_age=refresh_max_age,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path="/api/v1/auth",
    )


def clear_secure_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="pz_access_token", path="/")
    response.delete_cookie(key="pz_refresh_token", path="/api/v1/auth")


async def issue_tokens(
    db: AsyncSession,
    user: User,
    response: Optional[Response] = None,
    family_id: Optional[str] = None,
) -> TokenResponse:
    settings = get_settings()
    access = create_access_token(user.id, role=user.role)
    raw_refresh = generate_opaque_token()
    token_family = family_id or generate_opaque_token()
    expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            family_id=token_family,
            expires_at=expires,
        )
    )
    await db.commit()

    if response:
        attach_secure_auth_cookies(response, access, raw_refresh)

    return TokenResponse(access_token=access, refresh_token=raw_refresh, user=user_to_response(user))


def generate_recovery_otp() -> str:
    """Generate a clean 6-digit cryptographically secure numeric OTP for fast copying and instant verification."""
    return f"{secrets.randbelow(900000) + 100000}"


@dataclass
class OtpEntry:
    token_hash: str
    expires_at: float
    attempts: int = 0
    max_attempts: int = 5
    purpose: str = "signup"


_active_otps: Dict[str, OtpEntry] = {}
_registration_otps: Dict[str, Tuple[str, float]] = {}  # Compatibility reference


def store_verification_otp(
    email: str,
    otp: str,
    purpose: str = "signup",
    expire_minutes: int = 5,
    max_attempts: int = 5,
) -> None:
    """Stores SHA-256 hashed OTP in memory with 5-minute expiry and attempt limit."""
    now = time.time()
    norm_email = email.strip().lower()
    key = f"{purpose}:{norm_email}"

    # Purge stale expired OTPs to prevent memory leaks
    if len(_active_otps) > 100:
        stale = [k for k, v in _active_otps.items() if v.expires_at < now]
        for k in stale:
            _active_otps.pop(k, None)

    hashed = hash_token(otp.strip())
    expires = now + (expire_minutes * 60)
    _active_otps[key] = OtpEntry(
        token_hash=hashed,
        expires_at=expires,
        attempts=0,
        max_attempts=max_attempts,
        purpose=purpose,
    )
    # Also maintain compatibility mapping
    _registration_otps[norm_email] = (hashed, expires)


def verify_otp_code(email: str, otp: str, purpose: str = "signup") -> Tuple[bool, str]:
    """
    Verifies a 6-digit OTP code against its SHA-256 hash.
    Enforces 5-minute expiry and maximum 5 incorrect attempts.
    Deletes the OTP immediately upon successful verification to prevent reuse.
    """
    now = time.time()
    norm_email = email.strip().lower()
    key = f"{purpose}:{norm_email}"

    entry = _active_otps.get(key)
    # Fallback to legacy dictionary if not in _active_otps
    if not entry:
        stored = _registration_otps.get(norm_email)
        if not stored:
            return False, "No verification code found. Please request a new code."
        exp_hash, exp_time = stored
        if now > exp_time:
            _registration_otps.pop(norm_email, None)
            return False, "Verification code has expired. Please request a new code."
        if exp_hash == hash_token(otp.strip()):
            _registration_otps.pop(norm_email, None)
            return True, "Verification successful."
        return False, "Invalid verification code."

    if now > entry.expires_at:
        _active_otps.pop(key, None)
        _registration_otps.pop(norm_email, None)
        return False, "Verification code has expired. Please request a new code."

    if entry.attempts >= entry.max_attempts:
        _active_otps.pop(key, None)
        _registration_otps.pop(norm_email, None)
        return False, "Maximum verification attempts (5) exceeded. Please request a new code."

    if entry.token_hash == hash_token(otp.strip()):
        # Correct OTP! Prevent OTP reuse
        _active_otps.pop(key, None)
        _registration_otps.pop(norm_email, None)
        return True, "Verification successful."

    entry.attempts += 1
    remaining = entry.max_attempts - entry.attempts
    if remaining <= 0:
        _active_otps.pop(key, None)
        _registration_otps.pop(norm_email, None)
        return False, "Maximum verification attempts exceeded. Please request a new code."

    return False, f"Invalid verification code. {remaining} attempt(s) remaining."


def store_registration_otp(email: str, otp: str, expire_minutes: int = 5) -> None:
    store_verification_otp(email, otp, purpose="signup", expire_minutes=expire_minutes)


def verify_registration_otp_code(email: str, otp: str) -> bool:
    ok, _ = verify_otp_code(email, otp, purpose="signup")
    return ok


async def register_user(
    db: AsyncSession,
    data,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
    background_tasks: Optional[BackgroundTasks] = None,
) -> TokenResponse:
    settings = get_settings()
    email = data.email.strip().lower()
    limiter.check_rate_limit(f"reg:{ip_address}", max_requests=10, window_seconds=3600)

    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        if getattr(existing, "is_verified", True):
            log_security_event("AUTH_REGISTER_FAIL", "register", "duplicate_email", email=email, ip_address=ip_address)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered. Please sign in.")
        # Existing unverified registration: update details for pending activation
        user = existing
        user.password_hash = hash_password(data.password)
        user.display_name = data.display_name.strip()
        if data.date_of_birth:
            user.date_of_birth = data.date_of_birth
        user.guardian_name = data.guardian_name
        user.guardian_relationship = data.guardian_relationship
        user.guardian_phone = data.guardian_phone
        user.guardian_email = str(data.guardian_email) if data.guardian_email else None
    else:
        if getattr(data, "agree_terms", True) is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You must accept the Terms and Conditions and acknowledge the Privacy Policy to create an account.",
            )

        validate_dob_and_guardian(data.date_of_birth, data.guardian_name, data.guardian_relationship, data.guardian_phone)

        # Accounts start unverified in production or when REQUIRE_EMAIL_VERIFICATION is active
        is_verified_initial = False if (settings.is_production or settings.REQUIRE_EMAIL_VERIFICATION) else True

        user = User(
            email=email,
            password_hash=hash_password(data.password),
            display_name=data.display_name.strip(),
            date_of_birth=data.date_of_birth,
            guardian_name=data.guardian_name,
            guardian_relationship=data.guardian_relationship,
            guardian_phone=data.guardian_phone,
            guardian_email=str(data.guardian_email) if data.guardian_email else None,
            is_verified=is_verified_initial,
        )
        db.add(user)
        await db.flush()

        # Record statutory DPDP Act, 2023 Consent Audit Trail
        terms_consent = ConsentRecord(
            user_id=user.id,
            consent_type="terms_and_privacy",
            policy_version="2026.1",
            is_given=True,
            ip_address=ip_address,
        )
        db.add(terms_consent)
        user_age = compute_age(data.date_of_birth)
        if user_age is not None and user_age < 18:
            guardian_consent = ConsentRecord(
                user_id=user.id,
                consent_type="parental_guardian_consent",
                policy_version="2026.1",
                is_given=True,
                ip_address=ip_address,
            )
            db.add(guardian_consent)

    # Generate and store registration confirmation OTP (5-minute expiry, max 5 attempts)
    reg_otp = generate_recovery_otp()
    store_verification_otp(
        email,
        reg_otp,
        purpose="signup",
        expire_minutes=settings.OTP_EXPIRE_MINUTES,
        max_attempts=settings.MAX_OTP_ATTEMPTS,
    )

    # Dispatch real registration verification email via SMTP
    if background_tasks:
        background_tasks.add_task(send_registration_otp_email, user.email, reg_otp, user.display_name)
    else:
        await send_registration_otp_email(user.email, reg_otp, user.display_name)

    log_security_event("AUTH_REGISTER_SUCCESS", "register", "created", user_id=user.id, email=email, ip_address=ip_address)
    return await issue_tokens(db, user, response=response)


async def login_user(
    db: AsyncSession,
    email: str,
    password: str,
    totp_code: Optional[str] = None,
    otp: Optional[str] = None,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
    background_tasks: Optional[BackgroundTasks] = None,
) -> TokenResponse:
    settings = get_settings()
    norm_email = email.strip().lower()

    # Rate limiting & brute force lockout protection
    limiter.check_rate_limit(f"login:ip:{ip_address}", max_requests=30, window_seconds=300)
    limiter.check_login_lockout(f"user:{norm_email}")

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user or not verify_password(password, user.password_hash):
        remaining = limiter.record_login_failure(f"user:{norm_email}")
        log_security_event(
            "AUTH_LOGIN_FAIL",
            "login",
            "invalid_credentials",
            email=norm_email,
            ip_address=ip_address,
            details={"attempts_remaining": remaining},
        )
        # Constant error message to prevent enumeration
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        log_security_event("AUTH_LOGIN_DEACTIVATED", "login", "disabled_account", user_id=user.id, email=norm_email)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    # Requirement 4.3: If email is not verified, require OTP verification
    email_verification_enforced = settings.is_production or settings.REQUIRE_EMAIL_VERIFICATION
    if email_verification_enforced and not getattr(user, "is_verified", True):
        if otp:
            ok, reason = verify_otp_code(norm_email, otp, purpose="signup")
            if not ok:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
            user.is_verified = True
            await db.commit()
            await db.refresh(user)
            log_security_event("AUTH_LOGIN_VERIFIED", "login_verify", "verified_during_login", user_id=user.id, email=norm_email)
        else:
            try:
                limiter.check_resend_cooldown(f"reg:{norm_email}", cooldown_seconds=settings.OTP_COOLDOWN_SECONDS)
                reg_otp = generate_recovery_otp()
                store_verification_otp(
                    norm_email,
                    reg_otp,
                    purpose="signup",
                    expire_minutes=settings.OTP_EXPIRE_MINUTES,
                    max_attempts=settings.MAX_OTP_ATTEMPTS,
                )
                # Must directly await email transmission because HTTPException prevents background_tasks execution
                await send_registration_otp_email(user.email, reg_otp, user.display_name)
            except HTTPException:
                pass  # Cooldown active; previous unexpired OTP remains valid

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Email verification required. A 6-digit verification code has been sent to your email.",
            )

    # Administrator MFA Enforcement & User MFA Check
    is_admin = user.role == "admin"
    if is_admin or user.totp_enabled:
        if not user.totp_secret:
            if is_admin:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Administrator MFA is mandatory. Please complete initial MFA setup via /auth/mfa/setup.",
                )
        if not totp_code or not verify_totp_code(user.totp_secret, totp_code):
            limiter.record_login_failure(f"user:{norm_email}")
            log_security_event("AUTH_MFA_FAIL", "login_mfa", "invalid_totp", user_id=user.id, email=norm_email)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Valid MFA / TOTP code is required for this account.",
            )

    limiter.record_login_success(f"user:{norm_email}")
    log_security_event("AUTH_LOGIN_SUCCESS", "login", "authenticated", user_id=user.id, email=norm_email, ip_address=ip_address)
    return await issue_tokens(db, user, response=response)


async def refresh_session(
    db: AsyncSession,
    raw_refresh: str,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
) -> TokenResponse:
    thash = hash_token(raw_refresh.strip())
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Atomic rotation with row-level condition update to avoid race conditions:
    # Atomically mark current token revoked if and only if it is NOT currently revoked
    res = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == thash, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    if res.rowcount == 0:
        # Either token does not exist, or was already revoked in a concurrent race!
        rt = (await db.execute(select(RefreshToken).where(RefreshToken.token_hash == thash))).scalar_one_or_none()
        if not rt:
            log_security_event("AUTH_REFRESH_UNKNOWN", "refresh", "token_not_found", ip_address=ip_address)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")
        
        # Token reuse detected! Revoke the whole family
        log_security_event(
            "AUTH_REFRESH_REUSE_DETECTED",
            "token_rotation",
            "compromise_revocation",
            user_id=rt.user_id,
            details={"family_id": rt.family_id},
        )
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == rt.family_id)
            .values(revoked_at=now)
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token reuse detected. All sessions in this family have been terminated for security.",
        )

    # Fetch token details
    rt = (await db.execute(select(RefreshToken).where(RefreshToken.token_hash == thash))).scalar_one()

    if is_expired(rt.expires_at):
        log_security_event("AUTH_REFRESH_EXPIRED", "refresh", "expired", user_id=rt.user_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = (await db.execute(select(User).where(User.id == rt.user_id))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account is inactive.")

    await db.commit()

    log_security_event("AUTH_REFRESH_SUCCESS", "refresh", "rotated", user_id=user.id, ip_address=ip_address)
    return await issue_tokens(db, user, response=response, family_id=rt.family_id)


async def revoke_user_sessions(
    db: AsyncSession,
    user_id: Optional[str] = None,
    current_token: Optional[str] = None,
) -> None:
    """Revokes all server-side refresh tokens for a user, or a specific token."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if current_token:
        thash = hash_token(current_token.strip())
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == thash)
            .values(revoked_at=now)
        )
    elif user_id:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    await db.commit()


async def create_password_reset(
    db: AsyncSession,
    email: str,
    ip_address: str = "unknown",
    background_tasks: Optional[BackgroundTasks] = None,
) -> dict:
    settings = get_settings()
    norm_email = email.strip().lower()

    # Rate limit and resend cooldown to prevent spamming
    limiter.check_rate_limit(f"pwreset:ip:{ip_address}", max_requests=5, window_seconds=900)
    limiter.check_rate_limit(f"pwreset:email:{norm_email}", max_requests=3, window_seconds=900)
    limiter.check_resend_cooldown(f"pwreset:{norm_email}", cooldown_seconds=settings.OTP_COOLDOWN_SECONDS)

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()

    # Prevent email enumeration: Always respond with identical message and timing
    generic_msg = (
        "If an active account matches this email, secure recovery instructions have been sent. "
        "(Please check your Spam / Junk folder if not seen in Inbox)."
    )

    if user and user.is_active:
        raw_token = generate_recovery_otp()
        expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
        # Store only cryptographic SHA-256 hash
        db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw_token), expires_at=expires))
        await db.commit()
        log_security_event("AUTH_RESET_REQUESTED", "forgot_password", "token_created", user_id=user.id, ip_address=ip_address)
        logger.info("Generated recovery OTP token for %s", user.email)

        # Dispatch real password reset email via SMTP
        if background_tasks:
            background_tasks.add_task(send_password_reset_otp_email, user.email, raw_token, user.display_name)
        else:
            await send_password_reset_otp_email(user.email, raw_token, user.display_name)

    return {"message": generic_msg}


async def complete_password_reset(db: AsyncSession, token: str, new_password: str, ip_address: str = "unknown") -> dict:
    limiter.check_rate_limit(f"pwreset_try:ip:{ip_address}", max_requests=10, window_seconds=300)

    thash = hash_token(token.strip())
    prt = (
        await db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == thash))
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if not prt or prt.used_at is not None or is_expired(prt.expires_at):
        log_security_event("AUTH_RESET_FAIL", "reset_password", "invalid_or_expired_token", ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired recovery token.")

    user = (await db.execute(select(User).where(User.id == prt.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.password_hash = hash_password(new_password)
    prt.used_at = now  # Single-use enforcement

    # Revoke all existing user sessions upon password reset (Requirement 12)
    await revoke_user_sessions(db, user.id)
    await db.commit()

    log_security_event("AUTH_RESET_SUCCESS", "reset_password", "completed", user_id=user.id, ip_address=ip_address)
    return {"message": "Password updated successfully. Existing sessions have been revoked."}


async def initiate_email_change(
    db: AsyncSession,
    user: User,
    current_password: str,
    new_email: str,
    ip_address: str = "unknown",
    background_tasks: Optional[BackgroundTasks] = None,
) -> dict:
    """Enforces re-authentication before email change, validates uniqueness, and sends OTP via SMTP."""
    settings = get_settings()
    limiter.check_rate_limit(f"emailchange:{user.id}", max_requests=3, window_seconds=1800)

    if not verify_password(current_password, user.password_hash):
        log_security_event("AUTH_EMAIL_CHANGE_FAIL", "email_change", "bad_password", user_id=user.id, ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is required to change email.")

    clean_new = new_email.strip().lower()
    existing = (await db.execute(select(User).where(User.email == clean_new))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="New email address is already registered.")

    limiter.check_resend_cooldown(f"emailchange:{user.id}", cooldown_seconds=settings.OTP_COOLDOWN_SECONDS)

    raw_token = generate_recovery_otp()
    expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
    db.add(EmailChangeRequest(user_id=user.id, new_email=clean_new, token_hash=hash_token(raw_token), expires_at=expires))
    await db.commit()

    if background_tasks:
        background_tasks.add_task(send_email_change_otp_email, clean_new, raw_token, user.display_name)
    else:
        await send_email_change_otp_email(clean_new, raw_token, user.display_name)

    log_security_event("AUTH_EMAIL_CHANGE_INIT", "email_change", "initiated", user_id=user.id, details={"new_email": clean_new})
    return {"message": "Verification token sent to new email address."}


async def verify_registration_account(
    db: AsyncSession,
    email: str,
    otp: str,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
) -> dict:
    """Verifies registration OTP for user account activation, marks verified, issues session tokens."""
    limiter.check_rate_limit(f"reg_verify:{ip_address}", max_requests=10, window_seconds=300)
    norm_email = email.strip().lower()
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found.")

    ok, reason = verify_otp_code(norm_email, otp, purpose="signup")
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid or expired verification OTP. {reason}")

    user.is_verified = True
    user.is_active = True
    await db.commit()
    await db.refresh(user)

    log_security_event("AUTH_EMAIL_VERIFIED", "register_verify", "verified", user_id=user.id, email=norm_email, ip_address=ip_address)
    token_resp = await issue_tokens(db, user, response=response)
    return {
        "message": "Account email verified successfully.",
        "access_token": token_resp.access_token,
        "refresh_token": token_resp.refresh_token,
        "token_type": "bearer",
        "user": token_resp.user,
    }


async def resend_registration_otp(
    db: AsyncSession,
    email: str,
    ip_address: str = "unknown",
    background_tasks: Optional[BackgroundTasks] = None,
) -> dict:
    """Resends registration verification OTP subject to 60-second cooldown and rate limits."""
    settings = get_settings()
    norm_email = email.strip().lower()
    limiter.check_rate_limit(f"reg_resend_ip:{ip_address}", max_requests=5, window_seconds=900)
    limiter.check_rate_limit(f"reg_resend_email:{norm_email}", max_requests=3, window_seconds=900)
    limiter.check_resend_cooldown(f"reg:{norm_email}", cooldown_seconds=settings.OTP_COOLDOWN_SECONDS)

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user:
        return {"message": "If an account matches this email, a fresh verification OTP has been sent."}

    reg_otp = generate_recovery_otp()
    store_verification_otp(
        norm_email,
        reg_otp,
        purpose="signup",
        expire_minutes=settings.OTP_EXPIRE_MINUTES,
        max_attempts=settings.MAX_OTP_ATTEMPTS,
    )

    if background_tasks:
        background_tasks.add_task(send_registration_otp_email, user.email, reg_otp, user.display_name)
    else:
        await send_registration_otp_email(user.email, reg_otp, user.display_name)

    log_security_event("AUTH_REG_OTP_RESENT", "register_resend", "dispatched", user_id=user.id, email=norm_email, ip_address=ip_address)
    return {"message": "If an account matches this email, a fresh verification OTP has been sent."}


async def confirm_email_change(db: AsyncSession, token: str, ip_address: str = "unknown") -> dict:
    thash = hash_token(token.strip())
    req = (await db.execute(select(EmailChangeRequest).where(EmailChangeRequest.token_hash == thash))).scalar_one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if not req or req.used_at is not None or is_expired(req.expires_at):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification token.")

    user = (await db.execute(select(User).where(User.id == req.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.email = req.new_email
    req.used_at = now
    # Re-authentication: revoke existing sessions so user logs in with new verified email
    await revoke_user_sessions(db, user.id)
    await db.commit()

    log_security_event("AUTH_EMAIL_CHANGE_SUCCESS", "email_change", "confirmed", user_id=user.id, email=user.email)
    return {"message": "Email address updated successfully. Please log in with your new email."}


async def clear_user_data(db: AsyncSession, user: User, include_profile: bool = False) -> dict:
    videos = (await db.execute(select(Video).where(Video.user_id == user.id))).scalars().all()
    deleted_count = len(videos)
    await db.execute(delete(Video).where(Video.user_id == user.id))
    if include_profile:
        user.phone = None
        user.institution = None
        user.grade_or_course = None
        user.learning_goal = None
        user.bio = None
        user.city = None
        user.date_of_birth = None
        user.guardian_name = None
        user.guardian_relationship = None
        user.guardian_phone = None
        user.guardian_email = None
    await db.commit()
    await db.refresh(user)
    return {
        "message": "User lecture data cleared.",
        "deleted_videos": deleted_count,
        "profile_reset": include_profile,
        "user": user_to_response(user),
    }


def save_avatar_bytes(user_id: str, ext: str, data: bytes) -> str:
    settings = get_settings()
    avatars_dir = settings.storage_root_path / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)
    key = f"avatars/{user_id}{ext}"
    (settings.storage_root_path / key).write_bytes(data)
    return key


def delete_avatar_file(object_key: Optional[str]) -> None:
    if not object_key:
        return
    path = get_settings().storage_root_path / object_key
    if path.exists():
        path.unlink(missing_ok=True)
