from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse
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
    GEMINI_MODEL: str = "gemini-2.5-flash"
    TRANSCRIPTION_PROVIDER: str = "auto"
    WEBSHARE_USER: str = ""
    WEBSHARE_PASS: str = ""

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

    # Brevo Transactional Email API
    BREVO_API_KEY: str = ""
    BREVO_SENDER_EMAIL: str = ""
    BREVO_SENDER_NAME: str = "AI Teaching Platform"
    BREVO_API_URL: str = "https://api.brevo.com/v3/smtp/email"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_TLS: bool = True
    OPENAI_API_KEY: str = ""
    OTP_HASH_SECRET: str = ""

    FRONTEND_URL: str = "http://localhost:8000"
    OTP_EXPIRE_MINUTES: int = 5
    OTP_COOLDOWN_SECONDS: int = 60
    MAX_OTP_ATTEMPTS: int = 5
    REQUIRE_EMAIL_VERIFICATION: bool = True

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if not self.BREVO_SENDER_EMAIL.strip():
            self.BREVO_SENDER_EMAIL = self.SMTP_FROM_EMAIL.strip() or self.SMTP_USER.strip()
        if self.OTP_EXPIRE_MINUTES != 5:
            raise ValueError("OTP_EXPIRE_MINUTES must be 5.")
        if self.OTP_COOLDOWN_SECONDS != 60:
            raise ValueError("OTP_COOLDOWN_SECONDS must be 60.")
        if self.MAX_OTP_ATTEMPTS != 5:
            raise ValueError("MAX_OTP_ATTEMPTS must be 5.")

        api_url = urlparse(self.BREVO_API_URL)
        if (
            api_url.scheme != "https"
            or api_url.hostname != "api.brevo.com"
            or api_url.path != "/v3/smtp/email"
            or api_url.port not in (None, 443)
        ):
            raise ValueError("BREVO_API_URL must use the official HTTPS Transactional Email endpoint.")

        # Enforce secure secrets in production
        if self.APP_ENV.lower() in ("production", "prod"):
            if "change-me" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError("Production SECRET_KEY must be a cryptographically random string of at least 32 characters.")
            if self.ALLOWED_ORIGINS.strip() == "*":
                raise ValueError("CORS wildcard '*' is prohibited in production. Explicit origins are required.")
            has_brevo = bool(self.BREVO_API_KEY.strip() and self.BREVO_SENDER_EMAIL.strip())
            has_smtp = bool(
                self.SMTP_HOST.strip()
                and self.SMTP_USER.strip()
                and self.SMTP_PASSWORD.strip()
                and self.BREVO_SENDER_EMAIL.strip()
            )
            if not (has_brevo or has_smtp):
                raise ValueError(
                    "Configure Brevo (BREVO_API_KEY and BREVO_SENDER_EMAIL) or SMTP "
                    "(SMTP_HOST, SMTP_USER, SMTP_PASSWORD, and SMTP_FROM_EMAIL or SMTP_USER) in production."
                )
            if len(self.OTP_HASH_SECRET) < 32:
                raise ValueError("OTP_HASH_SECRET must be at least 32 characters in production.")
            if self.OTP_HASH_SECRET == self.SECRET_KEY:
                raise ValueError("OTP_HASH_SECRET must be different from SECRET_KEY.")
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
