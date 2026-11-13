import logging
from pathlib import Path
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import BACKEND_DIR, get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _normalize_db_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("sqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    return url


def _build_sqlite_fallback_url() -> str:
    db_path = (BACKEND_DIR / "vidyora.db").resolve()
    return f"sqlite+aiosqlite:///{db_path.as_posix()}"


settings = get_settings()
_primary_url = _normalize_db_url(settings.DATABASE_URL)

engine: AsyncEngine = create_async_engine(_primary_url, pool_pre_ping=True, future=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
active_db_mode: str = "primary"


async def init_db_with_fallback() -> None:
    global engine, AsyncSessionLocal, active_db_mode
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
            await conn.run_sync(Base.metadata.create_all)
        active_db_mode = "sqlite" if _primary_url.startswith("sqlite") else "postgres"
    except Exception as exc:
        logger.warning("Primary database unreachable (%s); falling back to local vidyora.db", exc)
        fallback_url = _build_sqlite_fallback_url()
        await engine.dispose()
        engine = create_async_engine(fallback_url, pool_pre_ping=True, future=True)
        AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        active_db_mode = "sqlite-fallback"


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()

