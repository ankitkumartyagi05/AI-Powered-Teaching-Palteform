from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(
            str(PROJECT_ROOT / ".env"),
            str(BACKEND_DIR / ".env"),
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_NAME: str = "PathZeo Learning"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    SECRET_KEY: str = "dev-secret-change-me-in-production-32chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 5
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    ALLOWED_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000"

    DATABASE_URL: str = f"sqlite+aiosqlite:///{(BACKEND_DIR / 'vidyora.db').as_posix()}"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_QUEUE: str = "vidyora"
    MAX_TASK_RETRIES: int = 3

    STORAGE_BACKEND: str = "local"
    STORAGE_ENDPOINT: str = ""
    STORAGE_BUCKET: str = "vidyora"
    STORAGE_ACCESS_KEY: str = ""
    STORAGE_SECRET_KEY: str = ""
    LOCAL_STORAGE_DIR: str = str(PROJECT_ROOT / "storage")

    AI_PROVIDER: str = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    TRANSCRIPTION_PROVIDER: str = "auto"

    MAX_UPLOAD_BYTES: int = 524288000
    MAX_VIDEO_DURATION_SECONDS: int = 18000
    ALLOWED_VIDEO_MIME_TYPES: str = "video/mp4,video/webm,video/quicktime,video/x-matroska"
    FFMPEG_PATH: str = "ffmpeg"

    # Security & HTTPS configuration
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    ENFORCE_HTTPS: bool = False
    SSL_KEYFILE: Optional[str] = None
    SSL_CERTFILE: Optional[str] = None

    # Email Delivery Configuration
    EMAIL_PROVIDER: str = "smtp"
    RESEND_API_KEY: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_FROM_NAME: str = "PathZeo Learning"
    SMTP_FROM_EMAIL: Optional[str] = None

    FRONTEND_URL: str = "http://localhost:8000"
    OTP_EXPIRE_MINUTES: int = 5
    OTP_COOLDOWN_SECONDS: int = 60
    MAX_OTP_ATTEMPTS: int = 5
    REQUIRE_EMAIL_VERIFICATION: bool = False

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        email_provider = self.EMAIL_PROVIDER.strip().lower()
        if email_provider not in {"smtp", "resend"}:
            raise ValueError("EMAIL_PROVIDER must be either 'smtp' or 'resend'.")

        # Enforce secure secrets in production
        if self.APP_ENV.lower() in ("production", "prod"):
            if "change-me" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError("Production SECRET_KEY must be a cryptographically random string of at least 32 characters.")
            if self.ALLOWED_ORIGINS.strip() == "*":
                raise ValueError("CORS wildcard '*' is prohibited in production. Explicit origins are required.")
            if email_provider == "smtp":
                if not self.SMTP_HOST.strip():
                    raise ValueError("SMTP_HOST must be configured in production.")
                if bool(self.SMTP_USER) != bool(self.SMTP_PASSWORD):
                    raise ValueError("Set both SMTP_USER and SMTP_PASSWORD, or leave both empty for an unauthenticated relay.")
                if not (self.SMTP_FROM_EMAIL or self.SMTP_USER):
                    raise ValueError("Set SMTP_FROM_EMAIL or SMTP_USER as the sender address in production.")
            else:
                if not self.RESEND_API_KEY.strip():
                    raise ValueError("RESEND_API_KEY must be configured when EMAIL_PROVIDER is 'resend'.")
                if not (self.SMTP_FROM_EMAIL or "").strip():
                    raise ValueError("SMTP_FROM_EMAIL must be a verified sender address when EMAIL_PROVIDER is 'resend'.")
            self.COOKIE_SECURE = True
            # Never bypass email verification in production
            self.REQUIRE_EMAIL_VERIFICATION = True
        return self

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() in ("production", "prod")

    @property
    def cors_origins_list(self) -> List[str]:
        raw = (self.ALLOWED_ORIGINS or "").strip()
        if not raw or raw == "*":
            return ["*"] if self.APP_ENV != "production" else []
        return [o.strip() for o in raw.split(",") if o.strip()]

    @property
    def storage_root_path(self) -> Path:
        p = Path(self.LOCAL_STORAGE_DIR)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
