"""
StockGenius — Database connections (PostgreSQL + Redis)
"""
import psycopg2
import psycopg2.extras
import redis
import json
from contextlib import contextmanager
from .config import DATABASE_URL, REDIS_URL

# ─── PostgreSQL ─────────────────────────
@contextmanager
def get_db():
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    try:
        yield conn
    finally:
        conn.close()

def get_db_cursor(dict_cursor=True):
    """Get a DB connection + cursor for FastAPI Depends()."""
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    cur_class = psycopg2.extras.RealDictCursor if dict_cursor else psycopg2.cursors
    cur = conn.cursor(cursor_factory=cur_class) if dict_cursor else conn.cursor()
    return conn, cur

# ─── Redis Cache ────────────────────────
_redis = redis.from_url(REDIS_URL, decode_responses=True)

def cache_get(key: str):
    """Get cached value. Returns None if missing."""
    val = _redis.get(key)
    if val:
        try:
            return json.loads(val)
        except (json.JSONDecodeError, TypeError):
            return val
    return None

def cache_set(key: str, value, ttl: int = 300):
    """Set cache with TTL (default 5 min)."""
    _redis.setex(key, ttl, json.dumps(value, default=str))

def cache_delete(key: str):
    _redis.delete(key)


# ─── FastAPI dependency for DB sessions ─
import asyncio

async def get_db_dep():
    """Async DB dependency for FastAPI Depends()."""
    conn = psycopg2.connect(DATABASE_URL)
    conn.autocommit = False
    try:
        yield conn
    finally:
        conn.close()

# Alias
AsyncSessionLocal = None  # Placeholder — routers use get_db_dep as fallback
