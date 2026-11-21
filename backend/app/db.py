"""Process-local, thread-safe database clients; no connections in mock mode."""

from threading import RLock

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .config import get_settings
from .repositories.base import RepositoryError

_lock = RLock()
_pool: ConnectionPool | None = None
_mongo: MongoClient | None = None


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


def get_mongo_db():
    return get_mongo_client()[get_settings().mongo_db]


def close_db_clients() -> None:
    global _pool, _mongo
    with _lock:
        try:
            if _pool is not None:
                _pool.close()
        finally:
            _pool = None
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
