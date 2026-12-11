"""Database session builder for the platform CLI tool.

Creates a direct async database session (bypassing RLS) for platform-wide operations.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

if TYPE_CHECKING:
    from finsight.core.config.models import Config


def build_platform_engine(config: Config) -> AsyncEngine:
    """Build an async engine for platform-wide database access.

    This engine does NOT set RLS context, allowing queries across all companies.
    """
    vector_store = config.vector_store
    password = vector_store.password
    if hasattr(password, 'get_secret_value'):
        password = password.get_secret_value()
    url = (
        f'postgresql+asyncpg://{vector_store.username}:{password}'
        f'@{vector_store.host}:{vector_store.port}/{vector_store.database}'
    )

    pool_size = vector_store.pool_size or 5
    max_overflow = vector_store.max_overflow or 0
    pool_timeout = vector_store.pool_timeout_seconds or 30
    pool_recycle = vector_store.pool_recycle_seconds or 3600

    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        pool_pre_ping=True,
    )


def build_platform_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Build an async session factory for platform-wide database access."""
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@asynccontextmanager
async def platform_session(config: Config) -> Any:
    """Async context manager yielding a platform database session.

    Usage:
        async with platform_session(config) as session:
            # Use session directly for cross-tenant queries
            result = await session.execute(...)

    The session does NOT have RLS context set, so it can query across all companies.
    """
    engine = build_platform_engine(config)
    factory = build_platform_session_factory(engine)
    async with factory() as session:
        try:
            yield session
        finally:
            await session.close()
    await engine.dispose()


class PlatformDatabase:
    """Simple wrapper for platform database operations."""

    def __init__(self, config: Config) -> None:
        self._config = config
        self._engine: AsyncEngine | None = None
        self._factory: async_sessionmaker[AsyncSession] | None = None

    async def __aenter__(self) -> PlatformDatabase:
        self._engine = build_platform_engine(self._config)
        self._factory = build_platform_session_factory(self._engine)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._factory = None

    @asynccontextmanager
    async def session(self) -> Any:
        """Get a new session for a unit of work."""
        if self._factory is None:
            raise RuntimeError('PlatformDatabase not initialized. Use async with.')
        async with self._factory() as session:
            try:
                yield session
            finally:
                await session.close()

    async def execute(self, query: str, params: dict[str, Any] | None = None) -> Any:
        """Execute a raw SQL query."""
        async with self.session() as session:
            return await session.execute(text(query), params or {})

    async def fetchall(self, query: str, params: dict[str, Any] | None = None) -> list[Any]:
        """Execute a query and return all rows."""
        result = await self.execute(query, params)
        rows = result.fetchall()
        return list(rows)

    async def fetchone(self, query: str, params: dict[str, Any] | None = None) -> Any:
        """Execute a query and return one row."""
        result = await self.execute(query, params)
        return result.fetchone()


__all__ = [
    'PlatformDatabase',
    'build_platform_engine',
    'build_platform_session_factory',
    'platform_session',
]
