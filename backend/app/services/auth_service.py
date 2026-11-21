import base64
import binascii
import hashlib
import hmac
import secrets
from urllib.parse import quote
from datetime import date, datetime, timedelta, timezone

from typing import Optional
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
from app.models import ConsentRecord, EmailChangeRequest, EmailOTP, RefreshToken, User, Video
from app.schemas.auth import TokenResponse, UserResponse
from app.services.email_service import (
    EmailDeliveryError,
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


def hash_email_otp(email: str, otp: str, purpose: str) -> str:
    """Hash an OTP with a dedicated secret and bind it to its email and purpose."""
    secret = get_settings().OTP_HASH_SECRET
    if len(secret) < 32 or secret == get_settings().SECRET_KEY:
        raise RuntimeError("Configure a distinct OTP_HASH_SECRET of at least 32 characters.")
    message = f"{purpose}:{email.strip().lower()}:{otp.strip()}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def create_registration_verification_token(email: str, otp: str) -> str:
    settings = get_settings()
    expires = int((datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)).timestamp())
    payload = f"{email.strip().lower()}|registration|{otp.strip()}|{expires}".encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    signature = hmac.new(
        settings.OTP_HASH_SECRET.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{base64.urlsafe_b64encode(signature).decode('ascii').rstrip('=')}"


def parse_registration_verification_token(token: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    try:
        encoded, signature_encoded = token.strip().split(".", 1)
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        signature = base64.urlsafe_b64decode(signature_encoded + "=" * (-len(signature_encoded) % 4))
        expected = hmac.new(
            get_settings().OTP_HASH_SECRET.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature, expected):
            return None, None, "Invalid verification link."
        email, purpose, otp, expires_text = payload.decode("utf-8").split("|", 3)
        if purpose != "registration":
            return None, None, "Invalid verification link."
        if int(expires_text) < int(datetime.now(timezone.utc).timestamp()):
            return email, None, "This verification link has expired."
        return email, otp, None
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return None, None, "Invalid verification link."


def _limit_otp_send(ip_address: str, email: str, purpose: str) -> None:
    norm_email = email.strip().lower()
    limiter.check_rate_limit(
        f"otp_send:ip:{purpose}:{ip_address}", max_requests=5, window_seconds=900
    )
    limiter.check_rate_limit(
        f"otp_send:email:{purpose}:{norm_email}", max_requests=3, window_seconds=900
    )


def _check_otp_cooldown(sent_at: Optional[datetime]) -> None:
    if not sent_at:
        return
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    elapsed = (datetime.now(timezone.utc) - sent_at).total_seconds()
    cooldown = get_settings().OTP_COOLDOWN_SECONDS
    if elapsed < cooldown:
        remaining = int(cooldown - elapsed) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait before requesting another code. Try again in {remaining} seconds.",
            headers={"Retry-After": str(remaining)},
        )


async def _issue_email_otp(
    db: AsyncSession,
    email: str,
    purpose: str,
    display_name: Optional[str] = None,
) -> None:
    settings = get_settings()
    norm_email = email.strip().lower()
    previous = (
        await db.execute(
            select(EmailOTP)
            .where(EmailOTP.email == norm_email, EmailOTP.purpose == purpose)
            .with_for_update()
        )
    ).scalar_one_or_none()
    _check_otp_cooldown(previous.last_sent_at if previous else None)

    otp = generate_recovery_otp()
    sender = {
        "registration": send_registration_otp_email,
        "password_reset": send_password_reset_otp_email,
    }.get(purpose)
    if not sender:
        raise ValueError(f"Unsupported OTP purpose: {purpose}")
    otp_hash = hash_email_otp(norm_email, otp, purpose)
    try:
        if purpose == "registration":
            verification_token = create_registration_verification_token(norm_email, otp)
            settings = get_settings()
            verification_url = (
                f"{settings.FRONTEND_URL.rstrip('/')}/api/v1/auth/register/verify-link"
                f"?email={quote(norm_email)}&token={quote(verification_token, safe='')}"
            )
            await sender(norm_email, otp, display_name, verification_url)
        else:
            await sender(norm_email, otp, display_name)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send the verification email. Please try again later.",
        ) from exc

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if previous:
        previous.otp_hash = otp_hash
        previous.expires_at = now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
        previous.attempts = 0
        previous.last_sent_at = now
        previous.verified = False
    else:
        db.add(
            EmailOTP(
                email=norm_email,
                purpose=purpose,
                otp_hash=otp_hash,
                expires_at=now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES),
                attempts=0,
                last_sent_at=now,
                verified=False,
            )
        )
    await db.commit()


async def _validate_email_otp(
    db: AsyncSession,
    email: str,
    otp: str,
    purpose: str,
) -> tuple[Optional[EmailOTP], Optional[str]]:
    norm_email = email.strip().lower()
    record = (
        await db.execute(
            select(EmailOTP)
            .where(EmailOTP.email == norm_email, EmailOTP.purpose == purpose)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not record:
        return None, "No active verification code found. Please request a new code."
    if is_expired(record.expires_at):
        return None, "Verification code has expired. Please request a new code."
    if record.verified:
        return None, "This verification code has already been used."

    maximum = get_settings().MAX_OTP_ATTEMPTS
    if record.attempts >= maximum:
        return None, f"Maximum verification attempts ({maximum}) exceeded. Please request a new code."
    expected_hash = hash_email_otp(norm_email, otp, purpose)
    if len(otp) != 6 or not otp.isdigit() or not hmac.compare_digest(record.otp_hash, expected_hash):
        record.attempts += 1
        await db.commit()
        remaining = maximum - record.attempts
        if remaining <= 0:
            return None, f"Maximum verification attempts ({maximum}) exceeded. Please request a new code."
        return None, f"Invalid verification code. {remaining} attempt(s) remaining."
    return record, None


def _limit_otp_verification(ip_address: str, email: str, purpose: str) -> None:
    norm_email = email.strip().lower()
    limiter.check_rate_limit(
        f"otp_verify:ip:{purpose}:{ip_address}", max_requests=10, window_seconds=300
    )
    limiter.check_rate_limit(
        f"otp_verify:email:{purpose}:{norm_email}", max_requests=10, window_seconds=300
    )


def _create_password_reset_grant(record: EmailOTP) -> str:
    settings = get_settings()
    expires = int(record.expires_at.replace(tzinfo=timezone.utc).timestamp())
    payload = f"{record.id}:{expires}".encode("utf-8")
    signature = hmac.new(settings.SECRET_KEY.encode("utf-8"), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload + b"." + signature).decode("ascii").rstrip("=")


def _read_password_reset_grant(token: str) -> tuple[str, int]:
    settings = get_settings()
    try:
        encoded = token.encode("ascii")
        decoded = base64.urlsafe_b64decode(encoded + b"=" * (-len(encoded) % 4))
        if len(decoded) <= 33 or decoded[-33:-32] != b".":
            raise ValueError("Malformed grant.")
        payload, signature = decoded[:-33], decoded[-32:]
        expected = hmac.new(settings.SECRET_KEY.encode("utf-8"), payload, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid grant signature.")
        record_id, expires = payload.decode("utf-8").split(":", 1)
        return record_id, int(expires)
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired recovery code.") from exc


async def register_user(
    db: AsyncSession,
    data,
    ip_address: str = "unknown",
    response: Optional[Response] = None,
) -> dict:
    email = data.email.strip().lower()
    if getattr(data, "agree_terms", True) is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must accept the Terms and Conditions and acknowledge the Privacy Policy to create an account.",
        )
    validate_dob_and_guardian(data.date_of_birth, data.guardian_name, data.guardian_relationship, data.guardian_phone)
    _limit_otp_send(ip_address, email, "registration")

    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        if getattr(existing, "is_verified", True):
            log_security_event("AUTH_REGISTER_FAIL", "register", "duplicate_email", email=email, ip_address=ip_address)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered. Please sign in.")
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
        user = User(
            email=email,
            password_hash=hash_password(data.password),
            display_name=data.display_name.strip(),
            date_of_birth=data.date_of_birth,
            guardian_name=data.guardian_name,
            guardian_relationship=data.guardian_relationship,
            guardian_phone=data.guardian_phone,
            guardian_email=str(data.guardian_email) if data.guardian_email else None,
            is_verified=False,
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

    await db.commit()
    await db.refresh(user)
    await _issue_email_otp(db, email, "registration", user.display_name)
    log_security_event("AUTH_REGISTER_SUCCESS", "register", "created", user_id=user.id, email=email, ip_address=ip_address)
    return {
        "message": "A verification code has been sent to your email address.",
        "email": email,
        "verification_required": True,
    }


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

    # Requirement 4.3: If email is not verified, require OTP verification
    email_verification_enforced = settings.is_production or settings.REQUIRE_EMAIL_VERIFICATION
    if email_verification_enforced and not getattr(user, "is_verified", True):
        if otp:
            _limit_otp_verification(ip_address, norm_email, "registration")
            record, reason = await _validate_email_otp(db, norm_email, otp, "registration")
            if not record:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
            user.is_verified = True
            await db.delete(record)
            await db.commit()
            await db.refresh(user)
            log_security_event("AUTH_LOGIN_VERIFIED", "login_verify", "verified_during_login", user_id=user.id, email=norm_email)
        else:
            try:
                _limit_otp_send(ip_address, norm_email, "registration")
                await _issue_email_otp(db, norm_email, "registration", user.display_name)
            except HTTPException as exc:
                if exc.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
                    raise

            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Email verification required. A 6-digit verification code is being sent or is already available in your email.",
            )

    if not user.is_active:
        log_security_event("AUTH_LOGIN_DEACTIVATED", "login", "disabled_account", user_id=user.id, email=norm_email)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    # Administrator MFA Enforcement & User MFA Check
    # If the user has TOTP enabled and configured, require a valid 6-digit code
    if user.totp_enabled and user.totp_secret:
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
    if (get_settings().is_production or get_settings().REQUIRE_EMAIL_VERIFICATION) and not user.is_verified:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email verification is required.")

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
) -> dict:
    norm_email = email.strip().lower()
    limiter.check_rate_limit(f"pwreset:ip:{ip_address}", max_requests=5, window_seconds=900)
    limiter.check_rate_limit(f"pwreset:email:{norm_email}", max_requests=3, window_seconds=900)

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()

    # Prevent email enumeration: Always respond with identical message and timing
    generic_msg = (
        "If an active account matches this email, secure recovery instructions have been sent. "
        "(Please check your Spam / Junk folder if not seen in Inbox)."
    )

    if user and user.is_active and user.is_verified:
        try:
            await _issue_email_otp(db, norm_email, "password_reset", user.display_name)
        except HTTPException as exc:
            if exc.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
                raise
            return {"message": generic_msg}
        log_security_event("AUTH_RESET_REQUESTED", "forgot_password", "token_created", user_id=user.id, ip_address=ip_address)

    return {"message": generic_msg}


async def verify_password_reset_otp(
    db: AsyncSession,
    email: str,
    otp: str,
    ip_address: str = "unknown",
) -> dict:
    norm_email = email.strip().lower()
    _limit_otp_verification(ip_address, norm_email, "password_reset")
    record, reason = await _validate_email_otp(db, norm_email, otp, "password_reset")
    if not record:
        log_security_event("AUTH_RESET_OTP_FAIL", "verify_reset_otp", "invalid_or_expired", ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user or not user.is_active or not user.is_verified:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired recovery code.")

    record.verified = True
    await db.commit()
    return {
        "message": "Recovery code verified. You can now set a new password.",
        "reset_token": _create_password_reset_grant(record),
    }


async def complete_password_reset(db: AsyncSession, token: str, new_password: str, ip_address: str = "unknown") -> dict:
    limiter.check_rate_limit(f"pwreset_try:ip:{ip_address}", max_requests=10, window_seconds=300)
    record_id, grant_expiry = _read_password_reset_grant(token.strip())
    record = (
        await db.execute(
            select(EmailOTP)
            .where(
                EmailOTP.id == record_id,
                EmailOTP.purpose == "password_reset",
                EmailOTP.verified.is_(True),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if (
        not record
        or is_expired(record.expires_at)
        or int(record.expires_at.replace(tzinfo=timezone.utc).timestamp()) != grant_expiry
    ):
        log_security_event("AUTH_RESET_FAIL", "reset_password", "invalid_or_expired_token", ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired recovery code.")

    user = (await db.execute(select(User).where(User.email == record.email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired recovery code.")

    user.password_hash = hash_password(new_password)
    await revoke_user_sessions(db, user.id)
    await db.delete(record)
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
    """Enforces re-authentication before email change and sends a Brevo verification code."""
    settings = get_settings()
    limiter.check_rate_limit(f"emailchange:ip:{ip_address}", max_requests=5, window_seconds=1800)
    limiter.check_rate_limit(f"emailchange:user:{user.id}", max_requests=3, window_seconds=1800)

    if not verify_password(current_password, user.password_hash):
        log_security_event("AUTH_EMAIL_CHANGE_FAIL", "email_change", "bad_password", user_id=user.id, ip_address=ip_address)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is required to change email.")

    clean_new = new_email.strip().lower()
    existing = (await db.execute(select(User).where(User.email == clean_new))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="New email address is already registered.")

    raw_token = generate_recovery_otp()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    previous = (
        await db.execute(
            select(EmailChangeRequest)
            .where(EmailChangeRequest.user_id == user.id, EmailChangeRequest.used_at.is_(None))
            .order_by(EmailChangeRequest.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    _check_otp_cooldown(previous.created_at if previous else None)
    _limit_otp_send(ip_address, clean_new, "email_change")
    otp_hash = hash_email_otp(clean_new, raw_token, "email_change")
    try:
        await send_email_change_otp_email(clean_new, raw_token, user.display_name)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send the verification email. Please try again later.",
        ) from exc

    if previous:
        await db.delete(previous)
    db.add(
        EmailChangeRequest(
            user_id=user.id,
            new_email=clean_new,
            token_hash=otp_hash,
            expires_at=now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES),
            attempts=0,
            created_at=now,
        )
    )
    await db.commit()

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
    norm_email = email.strip().lower()
    _limit_otp_verification(ip_address, norm_email, "registration")
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found.")

    record, reason = await _validate_email_otp(db, norm_email, otp, "registration")
    if not record:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid or expired verification OTP. {reason}")

    user.is_verified = True
    user.is_active = True
    await db.delete(record)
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
) -> dict:
    """Resends registration verification OTP subject to 60-second cooldown and rate limits."""
    norm_email = email.strip().lower()
    _limit_otp_send(ip_address, norm_email, "registration")
    user = (await db.execute(select(User).where(User.email == norm_email))).scalar_one_or_none()
    if not user or user.is_verified:
        return {"message": "If an account matches this email, a fresh verification OTP has been sent."}

    try:
        await _issue_email_otp(db, norm_email, "registration", user.display_name)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            return {"message": "If an account matches this email, a fresh verification OTP has been sent."}
        raise

    log_security_event("AUTH_REG_OTP_RESENT", "register_resend", "dispatched", user_id=user.id, email=norm_email, ip_address=ip_address)
    return {"message": "If an account matches this email, a fresh verification OTP has been sent."}


async def confirm_email_change(
    db: AsyncSession,
    email: str,
    token: str,
    ip_address: str = "unknown",
) -> dict:
    norm_email = email.strip().lower()
    _limit_otp_verification(ip_address, norm_email, "email_change")
    req = (
        await db.execute(
            select(EmailChangeRequest)
            .where(EmailChangeRequest.new_email == norm_email, EmailChangeRequest.used_at.is_(None))
            .order_by(EmailChangeRequest.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not req or is_expired(req.expires_at):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification token.")
    if req.attempts >= get_settings().MAX_OTP_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum verification attempts (5) exceeded. Request a new code.",
        )
    expected_hash = hash_email_otp(norm_email, token.strip(), "email_change")
    if len(token) != 6 or not token.isdigit() or not hmac.compare_digest(req.token_hash, expected_hash):
        req.attempts += 1
        await db.commit()
        remaining = get_settings().MAX_OTP_ATTEMPTS - req.attempts
        if remaining <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maximum verification attempts (5) exceeded. Request a new code.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid verification code. {remaining} attempt(s) remaining.",
        )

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
