import time
from typing import Optional
from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)

_USER_CACHE: dict = {}
_USER_CACHE_TTL = 30.0  # Cache verified users for 30 seconds to eliminate redundant network roundtrips


def invalidate_user_cache(user_id: Optional[str] = None) -> None:
    """Invalidates the in-memory user cache on logout, role changes, or account updates."""
    if user_id:
        _USER_CACHE.pop(str(user_id), None)
    else:
        _USER_CACHE.clear()


async def get_current_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    access_token_cookie: Optional[str] = Cookie(None, alias="pz_access_token"),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Extracts and authenticates user from Authorization header or secure HttpOnly cookie.
    Validates token signature and checks database role, active status, and permissions.
    Uses short-lived in-memory caching to prevent massive database latency on parallel client requests.
    """
    token = None
    if creds and creds.credentials:
        token = creds.credentials
    elif access_token_cookie:
        token = access_token_cookie

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Access token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = str(payload["sub"])
    now = time.monotonic()
    cached = _USER_CACHE.get(user_id)
    if cached and (now - cached[1] < _USER_CACHE_TTL):
        user = await db.merge(cached[0], load=False)
    else:
        user = (await db.execute(select(User).where(User.id == payload["sub"]))).scalar_one_or_none()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")
        _USER_CACHE[user_id] = (user, now)

    if not user.is_active:
        _USER_CACHE.pop(user_id, None)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is deactivated.")
    settings = get_settings()
    if (settings.is_production or settings.REQUIRE_EMAIL_VERIFICATION) and not user.is_verified:
        _USER_CACHE.pop(user_id, None)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email verification is required.")

    # Database-driven role verification: token role must match active DB role
    if payload.get("role") and payload["role"] != user.role:
        _USER_CACHE.pop(user_id, None)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security privileges have changed. Please log in again.",
        )

    return user


async def get_optional_user(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    access_token_cookie: Optional[str] = Cookie(None, alias="pz_access_token"),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    token = None
    if creds and creds.credentials:
        token = creds.credentials
    elif access_token_cookie:
        token = access_token_cookie

    if not token:
        return None
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        return None
    user = (await db.execute(select(User).where(User.id == payload["sub"]))).scalar_one_or_none()
    if (
        not user
        or not user.is_active
        or (
            (get_settings().is_production or get_settings().REQUIRE_EMAIL_VERIFICATION)
            and not user.is_verified
        )
    ):
        return None
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """Enforces strict database-driven administrator role verification."""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: administrator privileges required.",
        )
    return user
