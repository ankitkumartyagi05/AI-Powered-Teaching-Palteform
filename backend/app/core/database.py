import logging
from typing import AsyncGenerator

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for application tables in the Supabase public schema."""

    metadata = MetaData(schema="public")


def normalize_database_url(url: str) -> str:
    """Normalize database URLs for SQLAlchemy async drivers."""

    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)

    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)

    if url.startswith("sqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)

    return url


settings = get_settings()
DATABASE_URL = normalize_database_url(settings.DATABASE_URL)

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not configured")

if (
    settings.APP_ENV.lower() in ("production", "prod")
    and DATABASE_URL.startswith("sqlite")
):
    raise RuntimeError(
        "SQLite is not allowed in production. "
        "Configure Supabase PostgreSQL."
    )


engine_kwargs: dict = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
    "echo": False,
}
if DATABASE_URL.startswith("sqlite"):
    engine_kwargs["execution_options"] = {"schema_translate_map": {"public": None}}

engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    **engine_kwargs,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

active_db_mode = "not_initialized"


async def init_db_with_fallback() -> None:
    """Initialize application tables; never silently fall back to SQLite."""

    global active_db_mode

    try:
        # Import models so all mapped tables are registered on Base.metadata.
        import app.models  # noqa: F401

        logger.info("Checking configured database connection...")

        async with engine.begin() as connection:
            await connection.execute(text("SELECT 1"))
            logger.info("Database connected. Creating missing application tables...")

            # create_all creates missing tables; it does NOT migrate existing columns.
            await connection.run_sync(Base.metadata.create_all)

            if not DATABASE_URL.startswith("sqlite"):
                await connection.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS totp_secret VARCHAR(64);"))
                await connection.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS totp_enabled BOOLEAN NOT NULL DEFAULT FALSE;"))
                await connection.execute(text("ALTER TABLE public.users ADD COLUMN IF NOT EXISTS is_verified BOOLEAN NOT NULL DEFAULT TRUE;"))
                await connection.execute(text("ALTER TABLE public.refresh_tokens ADD COLUMN IF NOT EXISTS family_id VARCHAR(128);"))
                await connection.execute(text("ALTER TABLE public.refresh_tokens ALTER COLUMN family_id TYPE VARCHAR(128);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_videos_user_id ON public.videos(user_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_topics_video_id ON public.topics(video_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id ON public.refresh_tokens(user_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_study_assets_video_id ON public.study_assets(video_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_exam_attempts_user_id ON public.exam_attempts(user_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_questions_video_id ON public.questions(video_id);"))
                await connection.execute(text("CREATE INDEX IF NOT EXISTS idx_answer_options_question_id ON public.answer_options(question_id);"))

        active_db_mode = (
            "sqlite" if DATABASE_URL.startswith("sqlite") else "postgres"
        )

        logger.info(
            "Database initialization successful. Mode: %s",
            active_db_mode,
        )
        logger.info(
            "Registered SQLAlchemy tables: %s",
            ", ".join(sorted(Base.metadata.tables.keys())),
        )

    except Exception:
        active_db_mode = "failed"
        logger.exception(
            "DATABASE INITIALIZATION FAILED. "
            "No SQLite fallback will be attempted."
        )
        raise


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def close_database() -> None:
    await engine.dispose()
    logger.info("Database connections closed.")
