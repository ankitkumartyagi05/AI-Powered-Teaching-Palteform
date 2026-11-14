import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import PROJECT_ROOT, get_settings
from app.core.database import engine, init_db_with_fallback
from app.core.rate_limit import limiter
import app.models  # noqa: F401 - register all SQLAlchemy models

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting %s in %s mode...", settings.APP_NAME, settings.APP_ENV)
    await init_db_with_fallback()
    yield
    await engine.dispose()
    logger.info("Shutting down %s...", settings.APP_NAME)


app = FastAPI(
    title="PathZeo Learning API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.APP_ENV != "production" else None,
    redoc_url="/redoc" if settings.APP_ENV != "production" else None,
)


@app.get("/health", tags=["health"])
async def health_check():
    return {"status": "healthy", "service": settings.APP_NAME}


@app.get("/ready", tags=["health"])
async def readiness_check():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Database readiness check failed.")
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        ) from exc

    return {"status": "ready", "database": "available"}


# Production Security Headers Middleware (OWASP Secure Headers, Clickjacking, MIME sniffing, XSS protection)
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    # Enforce basic API rate limiting across general endpoints
    client_ip = request.client.host if request.client else "unknown"
    if request.url.path.startswith(settings.API_V1_PREFIX):
        limiter.check_rate_limit(f"global:{client_ip}", max_requests=300, window_seconds=60)

    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://www.youtube.com https://s.ytimg.com; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob: http://localhost:* http://127.0.0.1:* https://*.ytimg.com https://i.ytimg.com https://images.unsplash.com; "
        "font-src 'self' data:; "
        "connect-src 'self' https://vidyora.pages.dev http://localhost:* http://127.0.0.1:*; "
        "media-src 'self' blob: data:; "
        "frame-src 'self' https://www.youtube.com https://www.youtube-nocookie.com; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self';"
    )
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
        or settings.COOKIE_SECURE
        or settings.ENFORCE_HTTPS
    )
    if is_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    return response


# Enforce HTTPS redirect if explicitly enabled in environment
if settings.ENFORCE_HTTPS:
    from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware

    app.add_middleware(HTTPSRedirectMiddleware)


# Strict CORS Middleware configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)

FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.exists():
    for sub in ("css", "js", "assets", "pages"):
        sub_dir = FRONTEND_DIR / sub
        if sub_dir.exists():
            app.mount(f"/{sub}", StaticFiles(directory=str(sub_dir)), name=sub)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_index(request: Request):
        index_path = FRONTEND_DIR / "index.html"
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type="text/html",
                headers={"Content-Length": str(index_path.stat().st_size)},
            )
        return FileResponse(index_path)

    @app.get("/favicon.ico", include_in_schema=False)
    async def serve_favicon():
        fav = FRONTEND_DIR / "assets" / "favicon.svg"
        if fav.exists():
            return FileResponse(fav, media_type="image/svg+xml")
        return Response(status_code=204)
