import mimetypes
from urllib.parse import quote
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    File,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user, invalidate_user_cache
from app.core.audit import extract_client_ip, log_security_event
from app.core.config import get_settings
from app.core.database import get_db
from app.core.mfa import generate_totp_qr_png_base64, generate_totp_secret, get_totp_provisioning_uri, verify_totp_code
from app.core.oauth import pkce_store
from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.auth import (
    CaptchaResponse,
    ChangePasswordRequest,
    ConfirmEmailChange,
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    RegistrationResponse,
    RequestEmailChange,
    ResendOtpRequest,
    ResetPasswordRequest,
    TokenResponse,
    TotpSetupResponse,
    TotpVerifyRequest,
    UserResponse,
    VerifyPasswordResetOtpRequest,
    VerifyRegistrationOtpRequest,
)
from app.services.captcha_service import generate_captcha, verify_captcha
from app.services.auth_service import (
    clear_secure_auth_cookies,
    clear_user_data,
    complete_password_reset,
    confirm_email_change,
    create_password_reset,
    delete_avatar_file,
    initiate_email_change,
    login_user,
    refresh_session,
    register_user,
    resend_registration_otp,
    revoke_user_sessions,
    save_avatar_bytes,
    user_to_response,
    validate_dob_and_guardian,
    verify_registration_account,
    verify_password_reset_otp,
    parse_registration_verification_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/captcha", response_model=CaptchaResponse)
async def get_captcha():
    """Generates a secure cryptographic alphanumeric CAPTCHA challenge."""
    captcha_id, svg = generate_captcha()
    return CaptchaResponse(captcha_id=captcha_id, captcha_svg=svg)


@router.post("/register", response_model=RegistrationResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    ok, reason = verify_captcha(payload.captcha_id, payload.captcha_code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    tokens = await register_user(db, payload, ip_address=ip, response=response)
    return tokens


@router.post("/register/verify-otp")
@router.post("/verify-otp")
async def verify_registration(
    payload: VerifyRegistrationOtpRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    result = await verify_registration_account(db, payload.email, payload.otp, ip_address=ip, response=response)
    invalidate_user_cache(result["user"].id)
    return result


@router.post("/register/resend-otp")
@router.post("/resend-otp")
async def resend_registration(
    payload: ResendOtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    return await resend_registration_otp(db, payload.email, ip_address=ip)


@router.get("/register/verify-link", include_in_schema=False)
async def verify_registration_link(
    email: str,
    token: str,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    frontend_login = f"{settings.FRONTEND_URL.rstrip('/')}/pages/login.html"
    link_email, otp, error = parse_registration_verification_token(token)
    if error or not link_email or not otp or link_email.lower() != email.strip().lower():
        return RedirectResponse(
            f"{frontend_login}?verified=error&reason={quote(error or 'Invalid verification link.')}",
            status_code=302,
        )
    try:
        await verify_registration_account(
            db,
            link_email,
            otp,
            ip_address=extract_client_ip(request),
            response=response,
        )
        invalidate_user_cache(
            (await db.execute(select(User).where(User.email == link_email.lower()))).scalar_one().id
        )
    except HTTPException as exc:
        return RedirectResponse(
            f"{frontend_login}?verified=error&reason={quote(str(exc.detail))}",
            status_code=302,
        )
    return RedirectResponse(f"{frontend_login}?verified=1", status_code=302)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    ok, reason = verify_captcha(payload.captcha_id, payload.captcha_code)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    result = await login_user(
        db,
        payload.email,
        payload.password,
        totp_code=payload.totp_code,
        otp=payload.otp,
        ip_address=ip,
        response=response,
        background_tasks=background_tasks,
    )
    invalidate_user_cache(result.user.id)
    return result


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    response: Response,
    refresh_cookie: Optional[str] = Cookie(None, alias="pz_refresh_token"),
    db: AsyncSession = Depends(get_db),
):
    token = payload.refresh_token or refresh_cookie
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token required in request body or cookie.",
        )
    ip = extract_client_ip(request)
    return await refresh_session(db, token, ip_address=ip, response=response)


@router.post("/logout")
async def logout(
    payload: LogoutRequest,
    response: Response,
    refresh_cookie: Optional[str] = Cookie(None, alias="pz_refresh_token"),
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Enforces server-side session revocation on logout (Requirement 9)."""
    token = payload.refresh_token or refresh_cookie
    clear_secure_auth_cookies(response)
    user_id = user.id if user else None
    if token or user_id:
        await revoke_user_sessions(db, user_id=user_id, current_token=token)
        if user_id:
            invalidate_user_cache(user_id)
    if user:
        log_security_event("AUTH_LOGOUT", "logout", "revoked_sessions", user_id=user.id)
    return {"message": "Logged out successfully. Server-side session revoked."}


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Generates cryptographically random single-use reset token and prevents enumeration."""
    ip = extract_client_ip(request)
    return await create_password_reset(db, payload.email, ip_address=ip)


@router.post("/forgot-password/verify-otp")
async def verify_forgot_password_otp(
    payload: VerifyPasswordResetOtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    return await verify_password_reset_otp(db, payload.email, payload.otp, ip_address=ip)


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Consumes single-use reset token and revokes all existing sessions."""
    ip = extract_client_ip(request)
    return await complete_password_reset(db, payload.token, payload.new_password, ip_address=ip)


@router.post("/email/request-change")
async def request_email_change(
    payload: RequestEmailChange,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enforces re-authentication and initiates secure email change (Requirement 13)."""
    ip = extract_client_ip(request)
    return await initiate_email_change(
        db,
        user,
        payload.current_password,
        payload.new_email,
        ip_address=ip,
    )


@router.post("/email/confirm-change")
async def confirm_email(
    payload: ConfirmEmailChange,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    ip = extract_client_ip(request)
    return await confirm_email_change(db, payload.email, payload.token, ip_address=ip)


@router.get("/mfa/setup", response_model=TotpSetupResponse)
async def setup_totp(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Sets up RFC 6238 TOTP MFA for administrators or learners."""
    secret = generate_totp_secret()
    user.totp_secret = secret
    await db.commit()

    uri = get_totp_provisioning_uri(secret, user.email)
    qr_b64 = generate_totp_qr_png_base64(uri)
    return TotpSetupResponse(secret=secret, provisioning_uri=uri, qr_code_base64=qr_b64)


@router.post("/mfa/enable")
async def enable_totp(
    payload: TotpVerifyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not user.totp_secret:
        raise HTTPException(status_code=400, detail="MFA setup not initialized. Call /auth/mfa/setup first.")
    if not verify_totp_code(user.totp_secret, payload.totp_code):
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    user.totp_enabled = True
    await db.commit()
    log_security_event("MFA_ENABLED", "totp", "enabled", user_id=user.id)
    return {"message": "Two-factor authentication enabled successfully."}


@router.post("/mfa/disable")
async def disable_totp(
    payload: TotpVerifyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator MFA is mandatory and cannot be disabled.",
        )
    if not user.totp_enabled or not user.totp_secret:
        raise HTTPException(status_code=400, detail="MFA is not enabled.")
    if not verify_totp_code(user.totp_secret, payload.totp_code):
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    user.totp_enabled = False
    user.totp_secret = None
    await db.commit()
    log_security_event("MFA_DISABLED", "totp", "disabled", user_id=user.id)
    return {"message": "Two-factor authentication disabled."}


@router.get("/oauth/pkce/init")
async def init_oauth_pkce(provider: str = "google"):
    """Generates cryptographically random OAuth state and PKCE S256 challenge (Requirement 14)."""
    return pkce_store.create_state_and_challenge(provider=provider)


@router.post("/oauth/pkce/verify")
async def verify_oauth_pkce(state: str, code_verifier: str):
    """Validates and consumes OAuth state and verifies PKCE code challenge."""
    data = pkce_store.validate_and_consume_state(state)
    if not data:
        raise HTTPException(status_code=400, detail="Invalid, expired, or previously consumed OAuth state.")
    if not pkce_store.verify_pkce_challenge(code_verifier, data["challenge"]):
        raise HTTPException(status_code=400, detail="PKCE code verification failed.")
    return {"status": "verified", "provider": data["provider"]}


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(get_current_user)):
    return user_to_response(user)


@router.put("/password")
async def change_password(
    payload: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    user.password_hash = hash_password(payload.new_password)
    # Revoke other sessions on password change
    await revoke_user_sessions(db, user.id)
    await db.commit()
    return {"message": "Password updated. Other active sessions have been revoked."}


@router.put("/profile", response_model=UserResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    updates = payload.model_dump(exclude_unset=True)
    dob = updates.get("date_of_birth", user.date_of_birth)
    g_name = updates.get("guardian_name", user.guardian_name)
    g_rel = updates.get("guardian_relationship", user.guardian_relationship)
    g_phone = updates.get("guardian_phone", user.guardian_phone)
    validate_dob_and_guardian(dob, g_name, g_rel, g_phone)

    for k, v in updates.items():
        setattr(user, k, str(v) if k == "guardian_email" and v is not None else v)
    await db.commit()
    await db.refresh(user)
    invalidate_user_cache(user.id)
    return user_to_response(user)


@router.post("/profile/photo", response_model=UserResponse)
async def upload_photo(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Strict extension check against double extension and path traversal
    clean_filename = (file.filename or "").lower()
    allowed_exts = {".png", ".jpg", ".jpeg", ".webp", ".jfif", ".gif", ".bmp"}
    ext = Path(clean_filename).suffix
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Allowed extensions: .png, .jpg, .jpeg, .webp, .jfif, .gif, .bmp",
        )
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Only verified image content-types are supported.")
    
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image must be under 5 MB.")
    if len(data) < 16:
        raise HTTPException(status_code=400, detail="File too small or corrupted.")

    # Magic byte inspection: prevent malicious file disguised as image
    is_png = data.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpg = data.startswith(b"\xff\xd8\xff")
    is_webp = data.startswith(b"RIFF") and b"WEBP" in data[:16]
    is_gif = data.startswith(b"GIF87a") or data.startswith(b"GIF89a")
    is_bmp = data.startswith(b"BM")
    if not (is_png or is_jpg or is_webp or is_gif or is_bmp):
        raise HTTPException(status_code=400, detail="File content does not match genuine image signature.")

    delete_avatar_file(user.avatar_object_key)
    user.avatar_object_key = save_avatar_bytes(user.id, ext, data)
    await db.commit()
    await db.refresh(user)
    invalidate_user_cache(user.id)
    return user_to_response(user)


@router.delete("/profile/photo", response_model=UserResponse)
async def remove_photo(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    delete_avatar_file(user.avatar_object_key)
    user.avatar_object_key = None
    await db.commit()
    await db.refresh(user)
    invalidate_user_cache(user.id)
    return user_to_response(user)


@router.get("/avatar/{user_id}")
async def get_avatar(user_id: str, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.avatar_object_key:
        raise HTTPException(status_code=404, detail="Avatar not found.")
    path = get_settings().storage_root_path / user.avatar_object_key
    if not path.exists():
        raise HTTPException(status_code=404, detail="Avatar file missing.")
    media_type = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "Cache-Control": "no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@router.delete("/data")
async def delete_my_data(
    include_profile: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await clear_user_data(db, user, include_profile=include_profile)


@router.delete("/account")
async def delete_account(
    payload: DeleteAccountRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect password.")
    delete_avatar_file(user.avatar_object_key)
    await db.delete(user)
    await db.commit()
    return {"message": "Account permanently deleted."}
