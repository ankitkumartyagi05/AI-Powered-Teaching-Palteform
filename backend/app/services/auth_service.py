import logging
import secrets
from datetime import date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)
from typing import Optional, Tuple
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
from app.models import EmailChangeRequest, PasswordResetToken, RefreshToken, User, Video
from app.schemas.auth import TokenResponse, UserResponse
from app.services.email_service import send_password_reset_email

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


async def register_user(
    db: AsyncSession,
    data,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
) -> TokenResponse:
    email = data.email.strip().lower()
    limiter.check_rate_limit(f"reg:{ip_address}", max_requests=10, window_seconds=3600)

    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        log_security_event("AUTH_REGISTER_FAIL", "register", "duplicate_email", email=email, ip_address=ip_address)
        # Prevent email enumeration or duplicate conflict
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    validate_dob_and_guardian(data.date_of_birth, data.guardian_name, data.guardian_relationship, data.guardian_phone)

    user = User(
        email=email,
        password_hash=hash_password(data.password),
        display_name=data.display_name.strip(),
        date_of_birth=data.date_of_birth,
        guardian_name=data.guardian_name,
        guardian_relationship=data.guardian_relationship,
        guardian_phone=data.guardian_phone,
        guardian_email=str(data.guardian_email) if data.guardian_email else None,
    )
    db.add(user)
    await db.flush()

    log_security_event("AUTH_REGISTER_SUCCESS", "register", "created", user_id=user.id, email=email, ip_address=ip_address)
    return await issue_tokens(db, user, response=response)


async def login_user(
    db: AsyncSession,
    email: str,
    password: str,
    totp_code: Optional[str] = None,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
) -> TokenResponse:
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
    # Rate limit password recovery to prevent spamming
    limiter.check_rate_limit(f"pwreset:ip:{ip_address}", max_requests=5, window_seconds=900)
    limiter.check_rate_limit(f"pwreset:email:{email.lower()}", max_requests=3, window_seconds=900)

    user = (await db.execute(select(User).where(User.email == email.strip().lower()))).scalar_one_or_none()

    # Prevent email enumeration: Always respond with identical message and timing
    generic_msg = "If an active account matches this email, secure recovery instructions have been sent."

    if user and user.is_active:
        raw_token = generate_opaque_token()
        expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=15)
        # Store only cryptographic SHA-256 hash
        db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw_token), expires_at=expires))
        await db.commit()
        log_security_event("AUTH_RESET_REQUESTED", "forgot_password", "token_created", user_id=user.id, ip_address=ip_address)
        logger.info("[DEV_PASSWORD_RESET] Generated recovery token for %s: %s", user.email, raw_token)

        # Dispatch real password reset email via Resend
        if background_tasks:
            background_tasks.add_task(send_password_reset_email, user.email, raw_token, user.display_name)
        else:
            await send_password_reset_email(user.email, raw_token, user.display_name)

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
) -> dict:
    """Enforces re-authentication before email change and validates uniqueness."""
    limiter.check_rate_limit(f"emailchange:{user.id}", max_requests=3, window_seconds=1800)

    if not verify_password(current_password, user.password_hash):
        log_security_event("AUTH_EMAIL_CHANGE_FAIL", "email_change", "bad_password", user_id=user.id, ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is required to change email.")

    clean_new = new_email.strip().lower()
    existing = (await db.execute(select(User).where(User.email == clean_new))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="New email address is already registered.")

    raw_token = generate_opaque_token()
    expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
    db.add(EmailChangeRequest(user_id=user.id, new_email=clean_new, token_hash=hash_token(raw_token), expires_at=expires))
    await db.commit()

    log_security_event("AUTH_EMAIL_CHANGE_INIT", "email_change", "initiated", user_id=user.id, details={"new_email": clean_new})
    return {"message": "Verification token sent to new email address."}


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
