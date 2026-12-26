"""
Database session factory and engine setup using SQLAlchemy 2.x + psycopg 3.
"""

from __future__ import annotations

from contextlib import asynccontextmanager, contextmanager
from typing import AsyncGenerator, Generator

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from clvforge.core.config import settings
from clvforge.utils.logger import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Sync engine (used by pipeline / CLI / scripts)
# ---------------------------------------------------------------------------

_sync_engine = create_engine(
    settings.database_url_sync,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    connect_args={"options": "-csearch_path=clv,public"},
    hide_parameters=True,
    echo=settings.db_echo,
)

SyncSessionLocal = sessionmaker(
    bind=_sync_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


@contextmanager
def get_sync_session() -> Generator[Session, None, None]:
    """Context manager for a sync database session."""
    session: Session = SyncSessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Async engine (used by FastAPI)
# ---------------------------------------------------------------------------

_async_engine = create_async_engine(
    settings.database_url_async,
    pool_pre_ping=True,
    isolation_level="REPEATABLE READ",
    pool_size=10,
    max_overflow=20,
    connect_args={"options": "-csearch_path=clv,public -cdefault_transaction_read_only=on"},
    hide_parameters=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=_async_engine,
    class_=AsyncSession,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


@asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager for a database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

async def ping_db() -> bool:
    """Return True if the database is reachable."""
    try:
        async with _async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning(f"Database ping failed ({type(exc).__name__})")
        return False
