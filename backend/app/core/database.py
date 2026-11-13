
import logging
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    metadata = MetaData(schema="public")
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Normalize database URLs for SQLAlchemy async drivers."""

    if url.startswith("postgres://"):
        return url.replace(
            "postgres://",
            "postgresql+asyncpg://",
            1,
        )

    if url.startswith("postgresql://"):
        return url.replace(
            "postgresql://",
            "postgresql+asyncpg://",
            1,
        )

    if url.startswith("sqlite:///"):
        return url.replace(
            "sqlite:///",
            "sqlite+aiosqlite:///",
            1,
        )

    return url


settings = get_settings()

DATABASE_URL = normalize_database_url(settings.DATABASE_URL)

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not configured")

if (
    settings.APP_ENV.lower() == "production"
    and DATABASE_URL.startswith("sqlite")
):
    raise RuntimeError(
        "SQLite is not allowed in production. "
        "Configure Supabase PostgreSQL."
    )


engine: AsyncEngine = create_async_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    echo=False,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


active_db_mode = "not_initialized"


async def init_db_with_fallback() -> None:
    """
    Initialize the configured database.

    Production never silently falls back to SQLite.
    Database initialization errors are logged and re-raised.
    """

    global active_db_mode

    try:
        # Import all models before creating tables.
        import app.models  # noqa: F401

        logger.info("Checking configured database connection...")

        async with engine.begin() as connection:
            await connection.execute(text("SELECT 1"))

            logger.info(
                "Database connection successful. "
                "Creating/checking application tables..."
            )

            await connection.run_sync(Base.metadata.create_all)

        active_db_mode = (
            "sqlite"
            if DATABASE_URL.startswith("sqlite")
            else "postgres"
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
