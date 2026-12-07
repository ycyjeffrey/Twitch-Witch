"""Process-local, thread-safe database clients; no connections in mock mode."""

from pathlib import Path
import sys
from threading import RLock

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .config import get_settings
from .repositories.base import RepositoryError

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from db.mongo_queries import init_mongo

_lock = RLock()
_pool: ConnectionPool | None = None
_mongo: MongoClient | None = None
_mongo_indexes_ready: bool = False
_pg_migrations_ready: bool = False


_BROADCASTER_OAUTH_TOKEN_MIGRATION_SQL = """
CREATE TABLE IF NOT EXISTS broadcaster_oauth_token (
    broadcaster_id VARCHAR(64) PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    access_token_enc TEXT NOT NULL,
    refresh_token_enc TEXT NOT NULL,
    granted_scopes TEXT[] NOT NULL DEFAULT '{}',
    expires_at TIMESTAMPTZ NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked', 'refresh_failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgname = 'touch_broadcaster_oauth_token'
          AND tgrelid = 'broadcaster_oauth_token'::regclass
    ) AND EXISTS (
        SELECT 1 FROM pg_proc WHERE proname = 'touch_updated_at'
    ) THEN
        CREATE TRIGGER touch_broadcaster_oauth_token BEFORE UPDATE ON broadcaster_oauth_token
            FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
    END IF;
END;
$$;
"""


def get_pg_pool() -> ConnectionPool:
    global _pool
    with _lock:
        if _pool is None:
            url = get_settings().database_url
            if not url:
                raise RepositoryError(503, "DATABASE_URL is not configured")
            _pool = ConnectionPool(
                url, open=True, min_size=1, max_size=16, timeout=5,
                kwargs={"row_factory": dict_row, "connect_timeout": 5},
                check=ConnectionPool.check_connection,
            )
        return _pool


def get_mongo_client() -> MongoClient:
    global _mongo
    with _lock:
        if _mongo is None:
            url = get_settings().mongo_url
            if not url:
                raise RepositoryError(503, "MONGO_URL is not configured")
            _mongo = MongoClient(
                url, tz_aware=True, serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000, socketTimeoutMS=5000,
            )
        return _mongo


def ensure_mongo_indexes() -> bool:
    global _mongo_indexes_ready
    with _lock:
        if _mongo_indexes_ready:
            return True
        try:
            init_mongo(get_mongo_client()[get_settings().mongo_db])
        except (PyMongoError, RepositoryError):
            return False
        _mongo_indexes_ready = True
        return True


def get_mongo_db():
    ensure_mongo_indexes()
    return get_mongo_client()[get_settings().mongo_db]


def ensure_pg_migrations() -> bool:
    global _pg_migrations_ready
    with _lock:
        if _pg_migrations_ready:
            return True
        try:
            with get_pg_pool().connection() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(774202601)")
                conn.execute(_BROADCASTER_OAUTH_TOKEN_MIGRATION_SQL)
                conn.commit()
        except (psycopg.Error, PoolTimeout, RepositoryError):
            return False
        _pg_migrations_ready = True
        return True


def close_db_clients() -> None:
    global _pool, _mongo, _mongo_indexes_ready, _pg_migrations_ready
    with _lock:
        try:
            if _pool is not None:
                _pool.close()
        finally:
            _pool = None
            _mongo_indexes_ready = False
            _pg_migrations_ready = False
            if _mongo is not None:
                _mongo.close()
                _mongo = None


def ping_databases() -> tuple[bool, bool]:
    postgres = mongodb = False
    try:
        with get_pg_pool().connection() as conn:
            postgres = conn.execute("SELECT 1 AS ok").fetchone()["ok"] == 1
    except (psycopg.Error, PoolTimeout, RepositoryError):
        pass
    try:
        mongodb = bool(get_mongo_client().admin.command("ping")["ok"])
    except (PyMongoError, RepositoryError):
        pass
    return postgres, mongodb
