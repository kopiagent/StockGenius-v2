"""
StockGenius — Database Layer
PostgreSQL via async SQLAlchemy + Redis async.
"""
import json
import logging
import asyncpg
import redis.asyncio as aioredis
from contextlib import asynccontextmanager
from .config import settings

logger = logging.getLogger(__name__)

# ─── PostgreSQL (async via asyncpg) ──────
_pool: asyncpg.Pool | None = None


async def init_db():
    """Initialize connection pool. Call at startup."""
    global _pool
    if _pool is None and settings.DATABASE_URL:
        try:
            _pool = await asyncpg.create_pool(settings.DATABASE_URL, min_size=2, max_size=10)
            logger.info("✅ PostgreSQL pool created")
        except Exception as e:
            logger.warning(f"⚠️ PostgreSQL unavailable: {e}")

async def close_db():
    """Close pool at shutdown."""
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def get_db():
    """Async DB connection context manager."""
    if _pool is None:
        raise RuntimeError("Database pool not initialized. Call init_db() first.")
    async with _pool.acquire() as conn:
        yield conn


async def get_db_dep():
    """FastAPI dependency: yields an async DB connection."""
    async with get_db() as conn:
        yield conn


# ─── SQLAlchemy async session (for ORM models) ──
from sqlalchemy.ext.asyncio import AsyncSession

@asynccontextmanager
async def get_session():
    """Async SQLAlchemy-like session wrapping asyncpg.
    Provides execute() + scalars() interface for routers that expect it.
    """
    async with get_db() as conn:
        yield _AsyncPgSession(conn)


class _AsyncPgSession:
    """Minimal async session wrapper — mimics SQLAlchemy AsyncSession interface."""
    def __init__(self, conn):
        self._conn = conn

    async def execute(self, query, params=None):
        if params is None:
            return await self._conn.execute(query)
        return await self._conn.execute(query, *params) if isinstance(params, (list, tuple)) else await self._conn.execute(query, params)

    async def fetch(self, query, *args):
        return await self._conn.fetch(query, *args)

    async def fetchrow(self, query, *args):
        return await self._conn.fetchrow(query, *args)

    async def fetchval(self, query, *args):
        return await self._conn.fetchval(query, *args)

    async def close(self):
        pass  # connection released by context manager

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


# Provide AsyncSessionLocal for backward compat with routers
class _SessionFactory:
    """Drop-in replacement for AsyncSessionLocal()."""
    def __call__(self):
        return get_session()

    # Also allow async-with AsyncSessionLocal() as session:
    async def __aenter__(self):
        self._ctx = get_session()
        self._session = await self._ctx.__aenter__()
        return self._session

    async def __aexit__(self, *args):
        await self._ctx.__aexit__(*args)


AsyncSessionLocal = _SessionFactory()


# ─── Redis (async) ──────────────────────
_redis: aioredis.Redis | None = None

async def init_redis():
    """Initialize Redis connection. Call at startup."""
    global _redis
    if _redis is None and settings.REDIS_URL:
        try:
            _redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            await _redis.ping()
            logger.info("✅ Redis connected")
        except Exception as e:
            logger.warning(f"⚠️ Redis unavailable: {e}")
            _redis = None

async def close_redis():
    global _redis
    if _redis:
        await _redis.close()
        _redis = None


async def cache_get(key: str):
    """Get cached value. Returns None if missing."""
    if _redis is None:
        return None
    try:
        val = await _redis.get(key)
        if val:
            return json.loads(val)
    except Exception as e:
        logger.debug(f"cache_get error: {e}")
    return None

async def cache_set(key: str, value, ttl: int = 300):
    """Set cache with TTL (default 5 min)."""
    if _redis is None:
        return
    try:
        await _redis.setex(key, ttl, json.dumps(value, default=str))
    except Exception as e:
        logger.debug(f"cache_set error: {e}")

async def cache_delete(key: str):
    if _redis:
        await _redis.delete(key)
