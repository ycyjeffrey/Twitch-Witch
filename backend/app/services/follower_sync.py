"""Crash-safe daily broadcaster follower sync via Twitch Helix, PostgreSQL, and MongoDB."""

from datetime import date, datetime, timezone
from pathlib import Path
import sys
import time
from typing import Any
from uuid import uuid4

import httpx

from ..config import Settings
from .twitch_tokens import get_valid_broadcaster_access_token

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from db.mongo_queries import (
    commit_follower_snapshot_meta,
    load_active_follower_snapshot,
    stage_follower_snapshot,
)

TWITCH_FOLLOWERS_URL = "https://api.twitch.tv/helix/channels/followers"
REQUIRED_FOLLOWER_SCOPE = "moderator:read:followers"
DEFAULT_PAGE_SIZE = 100
DEFAULT_HTTP_TIMEOUT_SECONDS = 15.0
MAX_RATE_LIMIT_BACKOFF_SECONDS = 5.0


class FollowerSyncFetchError(Exception):
    """Raised when fetching the complete follower list from Twitch Helix fails."""


def _get_header_ci(headers: Any, name: str) -> str | None:
    if not headers:
        return None
    target = name.lower()
    if hasattr(headers, "items"):
        for key, value in headers.items():
            if str(key).lower() == target:
                return str(value)
    return None


def _compute_rate_limit_delay(headers: Any, attempt: int) -> float:
    fallback = min(MAX_RATE_LIMIT_BACKOFF_SECONDS, 0.5 * (2**attempt))
    raw_reset = _get_header_ci(headers, "ratelimit-reset")
    if raw_reset is not None:
        try:
            delta = float(raw_reset) - time.time()
            if delta > 0:
                return min(MAX_RATE_LIMIT_BACKOFF_SECONDS, delta)
        except (TypeError, ValueError):
            pass
    return fallback


def fetch_all_broadcaster_followers(
    broadcaster_id: str,
    access_token: str,
    client_id: str,
    *,
    http_get=None,
    max_retries: int = 3,
    sleep_fn=None,
) -> tuple[dict[str, dict], int]:
    """Fetch all followers for a broadcaster from Twitch Helix with pagination and 429 retry."""
    if not broadcaster_id or not access_token or not client_id:
        raise FollowerSyncFetchError("broadcaster_id, access_token, and client_id are required")

    getter = http_get or httpx.get
    sleeper = sleep_fn or time.sleep
    headers = {
        "Client-Id": client_id,
        "Authorization": f"Bearer {access_token}",
    }

    followers_map: dict[str, dict] = {}
    reported_total: int | None = None
    cursor: str | None = None
    seen_cursors: set[str] = set()

    while True:
        params: dict[str, Any] = {
            "broadcaster_id": broadcaster_id,
            "moderator_id": broadcaster_id,
            "first": DEFAULT_PAGE_SIZE,
        }
        if cursor:
            params["after"] = cursor

        response = None
        for attempt in range(max_retries + 1):
            try:
                response = getter(
                    TWITCH_FOLLOWERS_URL,
                    params=params,
                    headers=headers,
                    timeout=DEFAULT_HTTP_TIMEOUT_SECONDS,
                )
            except (httpx.HTTPError, TimeoutError, OSError) as exc:
                raise FollowerSyncFetchError(
                    f"Network or timeout error fetching followers for broadcaster {broadcaster_id}: {exc}"
                ) from exc

            status_code = getattr(response, "status_code", None)
            if status_code == 429:
                if attempt >= max_retries:
                    raise FollowerSyncFetchError(
                        f"Twitch followers API rate-limited (HTTP 429) after {max_retries} retries "
                        f"for broadcaster {broadcaster_id}"
                    )
                delay = _compute_rate_limit_delay(getattr(response, "headers", None), attempt)
                sleeper(delay)
                continue

            if not isinstance(status_code, int) or status_code < 200 or status_code >= 300:
                raise FollowerSyncFetchError(
                    f"Twitch followers API returned HTTP {status_code} for broadcaster {broadcaster_id}"
                )
            break

        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise FollowerSyncFetchError(
                f"Malformed JSON from Twitch followers API for broadcaster {broadcaster_id}"
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise FollowerSyncFetchError(
                f"Unexpected Twitch followers payload structure for broadcaster {broadcaster_id}"
            )

        if "total" in payload and payload["total"] is not None:
            raw_total = payload["total"]
            if isinstance(raw_total, bool) or not isinstance(raw_total, int) or raw_total < 0:
                raise FollowerSyncFetchError(
                    f"Invalid total count in Twitch followers payload for broadcaster {broadcaster_id}"
                )
            if reported_total is None:
                reported_total = raw_total

        for entry in payload["data"]:
            if not isinstance(entry, dict):
                raise FollowerSyncFetchError(
                    f"Invalid follower entry in Twitch payload for broadcaster {broadcaster_id}"
                )
            user_id = entry.get("user_id")
            if not isinstance(user_id, str) or not user_id.strip():
                raise FollowerSyncFetchError(
                    f"Missing user_id in Twitch followers payload for broadcaster {broadcaster_id}"
                )
            user_id = user_id.strip()
            user_login = entry.get("user_login")
            login = user_login.strip() if isinstance(user_login, str) and user_login.strip() else user_id
            user_name = entry.get("user_name")
            display_name = user_name.strip() if isinstance(user_name, str) and user_name.strip() else login
            followers_map[user_id] = {
                "login": login,
                "display_name": display_name,
                "followed_at": entry.get("followed_at"),
            }

        pagination = payload.get("pagination")
        next_cursor = pagination.get("cursor") if isinstance(pagination, dict) else None
        if not next_cursor:
            break
        if not isinstance(next_cursor, str):
            raise FollowerSyncFetchError(
                f"Invalid pagination cursor type for broadcaster {broadcaster_id}"
            )
        if next_cursor in seen_cursors:
            raise FollowerSyncFetchError(
                f"Infinite pagination loop detected (repeated cursor) for broadcaster {broadcaster_id}"
            )
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    final_total = reported_total if reported_total is not None else len(followers_map)
    if final_total > 50 and len(followers_map) < int(final_total * 0.9):
        raise FollowerSyncFetchError(
            f"Incomplete follower fetch for broadcaster {broadcaster_id}: "
            f"received {len(followers_map)} of reported {final_total}"
        )

    return followers_map, final_total


class _PgConnTokenRepo:
    """Minimal broadcaster token repository adapter backed by an open psycopg connection."""

    def __init__(self, conn):
        self._conn = conn

    def get_broadcaster_token(self, broadcaster_id: str):
        return self._conn.execute(
            """
            SELECT broadcaster_id, access_token_enc, refresh_token_enc,
                   granted_scopes, expires_at, status, created_at, updated_at
            FROM broadcaster_oauth_token
            WHERE broadcaster_id = %s
            """,
            (broadcaster_id,),
        ).fetchone()

    def upsert_broadcaster_token(
        self,
        broadcaster_id: str,
        access_token_enc: str,
        refresh_token_enc: str,
        granted_scopes: list[str],
        expires_at,
        status: str = "active",
    ):
        row = self._conn.execute(
            """
            INSERT INTO broadcaster_oauth_token (
                broadcaster_id, access_token_enc, refresh_token_enc,
                granted_scopes, expires_at, status
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (broadcaster_id) DO UPDATE SET
                access_token_enc = EXCLUDED.access_token_enc,
                refresh_token_enc = EXCLUDED.refresh_token_enc,
                granted_scopes = EXCLUDED.granted_scopes,
                expires_at = EXCLUDED.expires_at,
                status = EXCLUDED.status,
                updated_at = NOW()
            RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                      granted_scopes, expires_at, status, created_at, updated_at
            """,
            (
                broadcaster_id,
                access_token_enc,
                refresh_token_enc,
                granted_scopes,
                expires_at,
                status,
            ),
        ).fetchone()
        self._conn.commit()
        return row

    def mark_broadcaster_token_status(
        self,
        broadcaster_id: str,
        status: str,
        expected_refresh_token_enc: str | None = None,
    ):
        if expected_refresh_token_enc is not None:
            row = self._conn.execute(
                """
                UPDATE broadcaster_oauth_token
                SET status = %s,
                    updated_at = NOW()
                WHERE broadcaster_id = %s AND refresh_token_enc = %s
                RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                          granted_scopes, expires_at, status, created_at, updated_at
                """,
                (status, broadcaster_id, expected_refresh_token_enc),
            ).fetchone()
        else:
            row = self._conn.execute(
                """
                UPDATE broadcaster_oauth_token
                SET status = %s,
                    updated_at = NOW()
                WHERE broadcaster_id = %s
                RETURNING broadcaster_id, access_token_enc, refresh_token_enc,
                          granted_scopes, expires_at, status, created_at, updated_at
                """,
                (status, broadcaster_id),
            ).fetchone()
        self._conn.commit()
        return row


def _record_failed_sync_run(
    pg_conn,
    broadcaster_id: str,
    sync_date: date,
    error_message: str,
) -> dict[str, Any]:
    run_id = f"fsync_{uuid4().hex[:16]}"
    pg_conn.rollback()
    pg_conn.execute(
        """
        INSERT INTO follower_sync_run (
            run_id, broadcaster_id, sync_date, is_baseline, status,
            follower_count, gained_count, lost_count, completed_at, error_message
        )
        VALUES (%s, %s, %s, FALSE, 'failed', 0, 0, 0, NOW(), %s)
        """,
        (run_id, broadcaster_id, sync_date, error_message[:500]),
    )
    pg_conn.commit()
    return {
        "broadcaster_id": broadcaster_id,
        "status": "failed",
        "is_baseline": False,
        "follower_count": 0,
        "gained_count": 0,
        "lost_count": 0,
        "error": error_message,
    }


def _upsert_changed_users(pg_conn, changed_users: dict[str, dict]) -> None:
    for user_id, info in changed_users.items():
        raw_login = info.get("login") if isinstance(info, dict) else None
        raw_name = info.get("display_name") if isinstance(info, dict) else None
        login = (str(raw_login).strip() if raw_login else user_id)[:64] or user_id[:64]
        display_name = (str(raw_name).strip() if raw_name else login)[:100] or login[:100]

        # Reclaim stale login owned by a different user_id so UNIQUE(login) never aborts the sync.
        pg_conn.execute(
            """
            UPDATE users
            SET login = LEFT('stale_' || user_id, 64),
                updated_at = NOW()
            WHERE login = %s AND user_id <> %s
            """,
            (login, user_id),
        )
        pg_conn.execute(
            """
            INSERT INTO users (user_id, login, display_name)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                login = EXCLUDED.login,
                display_name = EXCLUDED.display_name,
                updated_at = NOW()
            """,
            (user_id, login, display_name),
        )


def _try_acquire_sync_lock(pg_conn, broadcaster_id: str) -> bool | None:
    """Acquire a per-broadcaster session advisory lock on real PostgreSQL connections.

    Returns True if acquired, False if already held by another concurrent sync, or
    None when running against an in-memory test double that does not implement PG locks.
    """
    if not hasattr(pg_conn, "info"):
        return None
    row = pg_conn.execute(
        "SELECT pg_try_advisory_lock(hashtext('follower_sync:' || %s)) AS acquired",
        (broadcaster_id,),
    ).fetchone()
    pg_conn.commit()
    return bool(row["acquired"]) if isinstance(row, dict) else bool(row[0])


def _release_sync_lock(pg_conn, broadcaster_id: str) -> None:
    try:
        pg_conn.rollback()
    except Exception:
        pass
    try:
        pg_conn.execute(
            "SELECT pg_advisory_unlock(hashtext('follower_sync:' || %s))",
            (broadcaster_id,),
        )
        pg_conn.commit()
    except Exception:
        pass


def sync_broadcaster_followers(
    pg_conn,
    mongo_db,
    broadcaster_id: str,
    settings: Settings,
    *,
    sync_date: date | None = None,
    fetch_fn=None,
    token_fn=None,
) -> dict[str, Any]:
    """Run crash-safe two-phase follower sync for one broadcaster."""
    resolved_date = sync_date or datetime.now(timezone.utc).date()

    lock_acquired = _try_acquire_sync_lock(pg_conn, broadcaster_id)
    if lock_acquired is False:
        return {
            "broadcaster_id": broadcaster_id,
            "status": "failed",
            "is_baseline": False,
            "follower_count": 0,
            "gained_count": 0,
            "lost_count": 0,
            "error": "Follower sync already in progress for this broadcaster",
        }

    try:
        return _run_broadcaster_follower_sync(
            pg_conn,
            mongo_db,
            broadcaster_id,
            settings,
            resolved_date=resolved_date,
            fetch_fn=fetch_fn,
            token_fn=token_fn,
        )
    finally:
        if lock_acquired is True:
            _release_sync_lock(pg_conn, broadcaster_id)


def _run_broadcaster_follower_sync(
    pg_conn,
    mongo_db,
    broadcaster_id: str,
    settings: Settings,
    *,
    resolved_date: date,
    fetch_fn=None,
    token_fn=None,
) -> dict[str, Any]:
    try:
        if token_fn is not None:
            access_token = token_fn(pg_conn, broadcaster_id, settings)
        else:
            access_token = get_valid_broadcaster_access_token(
                _PgConnTokenRepo(pg_conn),
                broadcaster_id,
                settings,
            )
    except Exception as exc:
        return _record_failed_sync_run(pg_conn, broadcaster_id, resolved_date, str(exc))

    try:
        if fetch_fn is not None:
            new_followers, _reported_total = fetch_fn(
                broadcaster_id,
                access_token,
                settings.twitch_client_id,
            )
        else:
            new_followers, _reported_total = fetch_all_broadcaster_followers(
                broadcaster_id,
                access_token,
                settings.twitch_client_id,
            )
    except Exception as exc:
        return _record_failed_sync_run(pg_conn, broadcaster_id, resolved_date, str(exc))

    # Phase 1: Load active snapshot and stage next generation in MongoDB without swapping pointer.
    meta, old_followers = load_active_follower_snapshot(mongo_db, broadcaster_id)
    is_baseline = meta is None
    next_gen = 1 if meta is None else int(meta["active_gen"]) + 1
    stage_follower_snapshot(mongo_db, broadcaster_id, next_gen, new_followers)

    if is_baseline:
        gained: dict[str, dict] = {}
        lost: dict[str, dict] = {}
    else:
        gained = {uid: info for uid, info in new_followers.items() if uid not in old_followers}
        lost = {uid: info for uid, info in old_followers.items() if uid not in new_followers}

    # Commit PostgreSQL first in a single ACID transaction.
    changed_users = {**lost, **gained}
    run_id = f"fsync_{uuid4().hex[:16]}"
    try:
        _upsert_changed_users(pg_conn, changed_users)
        for uid, info in gained.items():
            pg_conn.execute(
                """
                INSERT INTO follower_daily_change (
                    broadcaster_id, sync_date, follower_user_id, change_type, followed_at
                )
                VALUES (%s, %s, %s, 'followed', %s)
                ON CONFLICT (broadcaster_id, sync_date, follower_user_id, change_type) DO NOTHING
                """,
                (broadcaster_id, resolved_date, uid, info.get("followed_at")),
            )
        for uid, info in lost.items():
            pg_conn.execute(
                """
                INSERT INTO follower_daily_change (
                    broadcaster_id, sync_date, follower_user_id, change_type, followed_at
                )
                VALUES (%s, %s, %s, 'unfollowed', %s)
                ON CONFLICT (broadcaster_id, sync_date, follower_user_id, change_type) DO NOTHING
                """,
                (broadcaster_id, resolved_date, uid, info.get("followed_at")),
            )
        pg_conn.execute(
            """
            INSERT INTO follower_sync_run (
                run_id, broadcaster_id, sync_date, is_baseline, status,
                follower_count, gained_count, lost_count, completed_at
            )
            VALUES (%s, %s, %s, %s, 'completed', %s, %s, %s, NOW())
            """,
            (
                run_id,
                broadcaster_id,
                resolved_date,
                is_baseline,
                len(new_followers),
                len(gained),
                len(lost),
            ),
        )
        pg_conn.commit()
    except Exception:
        pg_conn.rollback()
        raise

    # Phase 2: Atomically swap active generation pointer in MongoDB and prune old buckets.
    commit_follower_snapshot_meta(
        mongo_db,
        broadcaster_id,
        next_gen,
        resolved_date.isoformat(),
        len(new_followers),
        datetime.now(timezone.utc),
    )

    return {
        "broadcaster_id": broadcaster_id,
        "status": "completed",
        "is_baseline": is_baseline,
        "follower_count": len(new_followers),
        "gained_count": len(gained),
        "lost_count": len(lost),
        "error": None,
    }


def _extract_broadcaster_id(row: Any) -> str:
    if isinstance(row, dict):
        return str(row["broadcaster_id"])
    return str(row[0])


def sync_all_authorized_broadcasters(
    pg_pool,
    mongo_db,
    settings: Settings,
    *,
    broadcaster_id: str | None = None,
    sync_date: date | None = None,
    fetch_fn=None,
    token_fn=None,
) -> dict[str, Any]:
    """Run daily follower sync across all active broadcasters with moderator:read:followers."""
    resolved_date = sync_date or datetime.now(timezone.utc).date()

    with pg_pool.connection() as conn:
        if broadcaster_id is not None:
            rows = conn.execute(
                """
                SELECT broadcaster_id
                FROM broadcaster_oauth_token
                WHERE status = 'active'
                  AND %s = ANY(granted_scopes)
                  AND broadcaster_id = %s
                ORDER BY broadcaster_id
                """,
                (REQUIRED_FOLLOWER_SCOPE, broadcaster_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT broadcaster_id
                FROM broadcaster_oauth_token
                WHERE status = 'active'
                  AND %s = ANY(granted_scopes)
                ORDER BY broadcaster_id
                """,
                (REQUIRED_FOLLOWER_SCOPE,),
            ).fetchall()

    broadcaster_ids = [_extract_broadcaster_id(row) for row in rows]
    results: list[dict[str, Any]] = []

    for bid in broadcaster_ids:
        with pg_pool.connection() as conn:
            try:
                result = sync_broadcaster_followers(
                    conn,
                    mongo_db,
                    bid,
                    settings,
                    sync_date=resolved_date,
                    fetch_fn=fetch_fn,
                    token_fn=token_fn,
                )
            except Exception as exc:
                conn.rollback()
                result = {
                    "broadcaster_id": bid,
                    "status": "failed",
                    "is_baseline": False,
                    "follower_count": 0,
                    "gained_count": 0,
                    "lost_count": 0,
                    "error": str(exc),
                }
            results.append(result)

    return {
        "sync_date": resolved_date.isoformat(),
        "total_broadcasters": len(results),
        "succeeded": sum(1 for r in results if r["status"] == "completed"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "results": results,
    }
