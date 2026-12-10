"""Unit, integration, and endpoint auth tests for daily broadcaster follower sync."""

from copy import deepcopy
from datetime import date, datetime, timezone
import os
from uuid import uuid4

import psycopg
from pymongo import MongoClient
import pytest

from app.config import Settings, get_settings
from app.services import follower_sync
from app.services.follower_sync import (
    FollowerSyncFetchError,
    fetch_all_broadcaster_followers,
    sync_broadcaster_followers,
)
from db.mongo_queries import init_mongo


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, headers: dict | None = None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _FakeCursor:
    def __init__(self, docs: list[dict]):
        self._docs = docs

    def sort(self, field: str, direction: int = 1):
        self._docs = sorted(
            self._docs,
            key=lambda doc: doc.get(field, 0),
            reverse=direction < 0,
        )
        return self

    def __iter__(self):
        return iter(self._docs)


def _matches_filter(doc: dict, filt: dict) -> bool:
    for key, expected in filt.items():
        actual = doc.get(key)
        if isinstance(expected, dict):
            for op, val in expected.items():
                if op == "$gte" and not (actual is not None and actual >= val):
                    return False
                if op == "$ne" and not (actual != val):
                    return False
        else:
            if actual != expected:
                return False
    return True


class _FakeCollection:
    def __init__(self):
        self.docs: list[dict] = []

    def find_one(self, filt: dict):
        for doc in self.docs:
            if _matches_filter(doc, filt):
                return deepcopy(doc)
        return None

    def find(self, filt: dict, projection: dict | None = None):
        matched = [deepcopy(doc) for doc in self.docs if _matches_filter(doc, filt)]
        if projection:
            include_keys = {k for k, v in projection.items() if v}
            projected = []
            for doc in matched:
                if include_keys:
                    projected.append({k: doc[k] for k in include_keys if k in doc})
                else:
                    projected.append(doc)
            matched = projected
        return _FakeCursor(matched)

    def delete_many(self, filt: dict):
        self.docs = [doc for doc in self.docs if not _matches_filter(doc, filt)]

    def insert_many(self, docs: list[dict], ordered: bool = True):
        for doc in docs:
            self.docs.append(deepcopy(doc))

    def update_one(self, filt: dict, update: dict, upsert: bool = False):
        for doc in self.docs:
            if _matches_filter(doc, filt):
                doc.update(deepcopy(update.get("$set", {})))
                return
        if upsert:
            new_doc = deepcopy(filt)
            new_doc.update(deepcopy(update.get("$set", {})))
            self.docs.append(new_doc)


class _FakeMongoDB:
    def __init__(self):
        self.follower_snapshot_meta = _FakeCollection()
        self.follower_snapshot_buckets = _FakeCollection()


class _FakePgConn:
    """In-memory PostgreSQL connection double tracking staged vs. committed state."""

    def __init__(self):
        self.users: dict[str, dict] = {}
        self.upserted_user_ids: list[str] = []
        self.daily_changes: dict[tuple, dict] = {}
        self.sync_runs: list[dict] = []
        self._pending_users: dict[str, dict] = {}
        self._pending_upserts: list[str] = []
        self._pending_changes: dict[tuple, dict] = {}
        self._pending_runs: list[dict] = []

    def _begin_pending(self):
        if not self._pending_users and self.users:
            self._pending_users = deepcopy(self.users)
        if not self._pending_changes and self.daily_changes:
            self._pending_changes = deepcopy(self.daily_changes)

    def execute(self, sql: str, params=()):
        normalized = " ".join(sql.split()).upper()
        if "UPDATE USERS SET LOGIN =" in normalized:
            login, uid = params
            self._begin_pending()
            for existing_uid, row in self._pending_users.items():
                if row["login"] == login and existing_uid != uid:
                    row["login"] = f"stale_{existing_uid}"[:64]
        elif "INSERT INTO USERS" in normalized:
            uid, login, display_name = params
            self._begin_pending()
            self._pending_users[uid] = {"login": login, "display_name": display_name}
            self._pending_upserts.append(uid)
        elif "INSERT INTO FOLLOWER_DAILY_CHANGE" in normalized:
            broadcaster_id, sync_date, uid, followed_at = params
            change_type = "followed" if "'FOLLOWED'" in normalized else "unfollowed"
            key = (broadcaster_id, sync_date, uid, change_type)
            self._begin_pending()
            if key not in self._pending_changes:
                self._pending_changes[key] = {
                    "broadcaster_id": broadcaster_id,
                    "sync_date": sync_date,
                    "follower_user_id": uid,
                    "change_type": change_type,
                    "followed_at": followed_at,
                }
        elif "INSERT INTO FOLLOWER_SYNC_RUN" in normalized:
            if "'FAILED'" in normalized:
                run_id, broadcaster_id, sync_date, error_message = params
                self._pending_runs.append({
                    "run_id": run_id,
                    "broadcaster_id": broadcaster_id,
                    "sync_date": sync_date,
                    "is_baseline": False,
                    "status": "failed",
                    "follower_count": 0,
                    "gained_count": 0,
                    "lost_count": 0,
                    "error_message": error_message,
                })
            else:
                run_id, broadcaster_id, sync_date, is_baseline, f_cnt, g_cnt, l_cnt = params
                self._pending_runs.append({
                    "run_id": run_id,
                    "broadcaster_id": broadcaster_id,
                    "sync_date": sync_date,
                    "is_baseline": is_baseline,
                    "status": "completed",
                    "follower_count": f_cnt,
                    "gained_count": g_cnt,
                    "lost_count": l_cnt,
                    "error_message": None,
                })
        return None

    def commit(self):
        if self._pending_users:
            self.users = deepcopy(self._pending_users)
        if self._pending_upserts:
            self.upserted_user_ids.extend(self._pending_upserts)
        if self._pending_changes:
            self.daily_changes = deepcopy(self._pending_changes)
        if self._pending_runs:
            self.sync_runs.extend(self._pending_runs)
        self._clear_pending()

    def rollback(self):
        self._clear_pending()

    def _clear_pending(self):
        self._pending_users = {}
        self._pending_upserts = []
        self._pending_changes = {}
        self._pending_runs = []


# ---------------------------------------------------------------------------
# 1. fetch_all_broadcaster_followers tests
# ---------------------------------------------------------------------------


def test_fetch_all_broadcaster_followers_multi_page():
    seen_cursors = []

    def fake_get(url, params, headers, timeout):
        seen_cursors.append(params.get("after"))
        if params.get("after") is None:
            return _FakeResponse(
                200,
                {
                    "total": 3,
                    "data": [
                        {
                            "user_id": "u_1",
                            "user_login": "alice",
                            "user_name": "Alice",
                            "followed_at": "2026-11-01T00:00:00Z",
                        },
                        {
                            "user_id": "u_2",
                            "user_login": "bob",
                            "user_name": "Bob",
                            "followed_at": "2026-11-02T00:00:00Z",
                        },
                    ],
                    "pagination": {"cursor": "page_2"},
                },
            )
        return _FakeResponse(
            200,
            {
                "total": 3,
                "data": [
                    {
                        "user_id": "u_3",
                        "user_login": "carol",
                        "user_name": "Carol",
                        "followed_at": "2026-11-03T00:00:00Z",
                    },
                ],
                "pagination": {},
            },
        )

    followers, total = fetch_all_broadcaster_followers(
        "b_1", "tok", "cid", http_get=fake_get
    )
    assert seen_cursors == [None, "page_2"]
    assert total == 3
    assert set(followers) == {"u_1", "u_2", "u_3"}
    assert followers["u_1"]["login"] == "alice"
    assert followers["u_3"]["display_name"] == "Carol"


def test_fetch_all_broadcaster_followers_retries_on_429():
    attempts = {"count": 0}
    sleeps = []

    def fake_get(url, params, headers, timeout):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            return _FakeResponse(429, {"error": "Too Many Requests"})
        return _FakeResponse(
            200,
            {
                "total": 1,
                "data": [
                    {
                        "user_id": "u_1",
                        "user_login": "alice",
                        "user_name": "Alice",
                        "followed_at": "2026-11-01T00:00:00Z",
                    }
                ],
                "pagination": {},
            },
        )

    followers, total = fetch_all_broadcaster_followers(
        "b_1",
        "tok",
        "cid",
        http_get=fake_get,
        max_retries=3,
        sleep_fn=sleeps.append,
    )
    assert attempts["count"] == 3
    assert len(sleeps) == 2
    assert total == 1
    assert "u_1" in followers

    # Exceeding max_retries raises FollowerSyncFetchError
    with pytest.raises(FollowerSyncFetchError, match="429"):
        fetch_all_broadcaster_followers(
            "b_1",
            "tok",
            "cid",
            http_get=lambda *a, **kw: _FakeResponse(429),
            max_retries=1,
            sleep_fn=lambda _: None,
        )


def test_fetch_all_broadcaster_followers_detects_repeated_cursor_loop():
    def fake_get(url, params, headers, timeout):
        return _FakeResponse(
            200,
            {
                "total": 5,
                "data": [
                    {"user_id": "u_1", "user_login": "alice", "user_name": "Alice"},
                ],
                "pagination": {"cursor": "stuck_cursor"},
            },
        )

    with pytest.raises(FollowerSyncFetchError, match="repeated cursor"):
        fetch_all_broadcaster_followers("b_1", "tok", "cid", http_get=fake_get)


def test_fetch_all_broadcaster_followers_aborts_on_partial_fetch():
    def fake_get(url, params, headers, timeout):
        return _FakeResponse(
            200,
            {
                "total": 100,
                "data": [
                    {"user_id": f"u_{i}", "user_login": f"user_{i}", "user_name": f"User {i}"}
                    for i in range(80)
                ],
                "pagination": {},
            },
        )

    with pytest.raises(FollowerSyncFetchError, match="Incomplete follower fetch"):
        fetch_all_broadcaster_followers("b_1", "tok", "cid", http_get=fake_get)


# ---------------------------------------------------------------------------
# 2. Two-phase sync tests (in-memory doubles + optional live DB integration)
# ---------------------------------------------------------------------------


def _test_settings() -> Settings:
    return Settings(twitch_client_id="cid_test", twitch_client_secret="csec_test")


def test_two_phase_sync_day1_baseline_and_day2_diff():
    pg = _FakePgConn()
    mongo = _FakeMongoDB()
    settings = _test_settings()

    day1_followers = {
        "u_keep": {"login": "keep", "display_name": "Keep", "followed_at": "2026-11-01T00:00:00Z"},
        "u_leave": {"login": "leave", "display_name": "Leave", "followed_at": "2026-11-01T01:00:00Z"},
    }
    res1 = sync_broadcaster_followers(
        pg,
        mongo,
        "b_test",
        settings,
        sync_date=date(2026, 11, 1),
        token_fn=lambda *a: "acc",
        fetch_fn=lambda *a: (day1_followers, len(day1_followers)),
    )
    assert res1["status"] == "completed"
    assert res1["is_baseline"] is True
    assert res1["follower_count"] == 2
    assert res1["gained_count"] == 0
    assert res1["lost_count"] == 0
    assert len(pg.daily_changes) == 0
    assert len(pg.upserted_user_ids) == 0
    meta1 = mongo.follower_snapshot_meta.find_one({"_id": "b_test"})
    assert meta1["active_gen"] == 1
    assert {doc["gen"] for doc in mongo.follower_snapshot_buckets.docs} == {1}

    # Day 2: u_leave unfollowed, u_new followed, u_keep unchanged
    day2_followers = {
        "u_keep": {"login": "keep", "display_name": "Keep", "followed_at": "2026-11-01T00:00:00Z"},
        "u_new": {"login": "newbie", "display_name": "Newbie", "followed_at": "2026-11-02T05:00:00Z"},
    }
    res2 = sync_broadcaster_followers(
        pg,
        mongo,
        "b_test",
        settings,
        sync_date=date(2026, 11, 2),
        token_fn=lambda *a: "acc",
        fetch_fn=lambda *a: (day2_followers, len(day2_followers)),
    )
    assert res2["status"] == "completed"
    assert res2["is_baseline"] is False
    assert res2["follower_count"] == 2
    assert res2["gained_count"] == 1
    assert res2["lost_count"] == 1

    # Only changed users (u_new, u_leave) were upserted; unchanged u_keep was NOT upserted
    assert set(pg.upserted_user_ids) == {"u_new", "u_leave"}
    assert "u_keep" not in pg.upserted_user_ids

    assert ("b_test", date(2026, 11, 2), "u_new", "followed") in pg.daily_changes
    assert ("b_test", date(2026, 11, 2), "u_leave", "unfollowed") in pg.daily_changes
    assert len(pg.daily_changes) == 2

    meta2 = mongo.follower_snapshot_meta.find_one({"_id": "b_test"})
    assert meta2["active_gen"] == 2
    assert {doc["gen"] for doc in mongo.follower_snapshot_buckets.docs} == {2}


def test_two_phase_sync_crash_recovery_is_idempotent(monkeypatch):
    pg = _FakePgConn()
    mongo = _FakeMongoDB()
    settings = _test_settings()

    day1 = {"u_1": {"login": "u1", "display_name": "U1", "followed_at": "2026-11-01T00:00:00Z"}}
    sync_broadcaster_followers(
        pg,
        mongo,
        "b_crash",
        settings,
        sync_date=date(2026, 11, 1),
        token_fn=lambda *a: "acc",
        fetch_fn=lambda *a: (day1, 1),
    )

    day2 = {"u_2": {"login": "u2", "display_name": "U2", "followed_at": "2026-11-02T00:00:00Z"}}
    real_commit_meta = follower_sync.commit_follower_snapshot_meta

    def boom(*args, **kwargs):
        raise RuntimeError("Simulated Mongo pointer swap crash")

    monkeypatch.setattr(follower_sync, "commit_follower_snapshot_meta", boom)
    with pytest.raises(RuntimeError, match="Simulated Mongo pointer swap crash"):
        sync_broadcaster_followers(
            pg,
            mongo,
            "b_crash",
            settings,
            sync_date=date(2026, 11, 2),
            token_fn=lambda *a: "acc",
            fetch_fn=lambda *a: (day2, 1),
        )

    # PG already committed Day-2 deltas, while MongoDB still points at gen=1
    assert len(pg.daily_changes) == 2
    assert mongo.follower_snapshot_meta.find_one({"_id": "b_crash"})["active_gen"] == 1

    # Restore pointer swap and re-run Day-2 sync: zero duplicate rows, swap completes
    monkeypatch.setattr(follower_sync, "commit_follower_snapshot_meta", real_commit_meta)
    res_retry = sync_broadcaster_followers(
        pg,
        mongo,
        "b_crash",
        settings,
        sync_date=date(2026, 11, 2),
        token_fn=lambda *a: "acc",
        fetch_fn=lambda *a: (day2, 1),
    )
    assert res_retry["status"] == "completed"
    assert len(pg.daily_changes) == 2
    assert mongo.follower_snapshot_meta.find_one({"_id": "b_crash"})["active_gen"] == 2
    assert {doc["gen"] for doc in mongo.follower_snapshot_buckets.docs} == {2}


def test_two_phase_sync_fetch_failure_records_failed_run_and_leaves_mongo_untouched():
    pg = _FakePgConn()
    mongo = _FakeMongoDB()
    settings = _test_settings()

    day1 = {"u_1": {"login": "u1", "display_name": "U1", "followed_at": "2026-11-01T00:00:00Z"}}
    sync_broadcaster_followers(
        pg,
        mongo,
        "b_fail",
        settings,
        sync_date=date(2026, 11, 1),
        token_fn=lambda *a: "acc",
        fetch_fn=lambda *a: (day1, 1),
    )
    meta_before = deepcopy(mongo.follower_snapshot_meta.docs)
    buckets_before = deepcopy(mongo.follower_snapshot_buckets.docs)

    def failing_fetch(*args):
        raise FollowerSyncFetchError("Incomplete follower fetch: received 10 of reported 100")

    res = sync_broadcaster_followers(
        pg,
        mongo,
        "b_fail",
        settings,
        sync_date=date(2026, 11, 2),
        token_fn=lambda *a: "acc",
        fetch_fn=failing_fetch,
    )
    assert res["status"] == "failed"
    assert "Incomplete follower fetch" in res["error"]
    assert pg.sync_runs[-1]["status"] == "failed"
    assert "Incomplete follower fetch" in pg.sync_runs[-1]["error_message"]
    assert mongo.follower_snapshot_meta.docs == meta_before
    assert mongo.follower_snapshot_buckets.docs == buckets_before


def test_two_phase_sync_live_postgres_and_mongo(monkeypatch):
    """End-to-end two-phase sync against live PostgreSQL + MongoDB when running locally."""
    pg_url = os.getenv("TW_TEST_PG_URL") or os.getenv("DATABASE_URL") or get_settings().database_url
    mongo_url = os.getenv("TW_TEST_MONGO_URL") or os.getenv("MONGO_URL") or get_settings().mongo_url

    try:
        pg_conn = psycopg.connect(pg_url, connect_timeout=2)
    except Exception:
        pytest.skip("Local PostgreSQL is not reachable")

    try:
        mongo_client = MongoClient(mongo_url, tz_aware=True, serverSelectionTimeoutMS=2000)
        mongo_client.admin.command("ping")
    except Exception:
        pg_conn.close()
        pytest.skip("Local MongoDB is not reachable")

    suffix = uuid4().hex[:10]
    bid = f"t_fsync_b_{suffix}"
    u_keep = f"t_fsync_keep_{suffix}"
    u_leave = f"t_fsync_leave_{suffix}"
    u_new = f"t_fsync_new_{suffix}"
    mongo_db_name = f"tw_fsync_test_{suffix}"
    mongo_db = mongo_client[mongo_db_name]
    init_mongo(mongo_db)
    settings = _test_settings()

    try:
        pg_conn.execute(
            "INSERT INTO users (user_id, login, display_name, is_broadcaster) VALUES (%s, %s, %s, TRUE)",
            (bid, bid, "Sync Broadcaster"),
        )
        pg_conn.commit()

        # Day 1 baseline
        day1 = {
            u_keep: {"login": u_keep, "display_name": "Keep", "followed_at": "2026-11-01T00:00:00Z"},
            u_leave: {"login": u_leave, "display_name": "Leave", "followed_at": "2026-11-01T01:00:00Z"},
        }
        r1 = sync_broadcaster_followers(
            pg_conn,
            mongo_db,
            bid,
            settings,
            sync_date=date(2026, 11, 1),
            token_fn=lambda *a: "acc",
            fetch_fn=lambda *a: (day1, 2),
        )
        assert r1["is_baseline"] is True and r1["status"] == "completed"
        assert (
            pg_conn.execute(
                "SELECT COUNT(*) FROM follower_daily_change WHERE broadcaster_id = %s",
                (bid,),
            ).fetchone()[0]
            == 0
        )
        assert mongo_db.follower_snapshot_meta.find_one({"_id": bid})["active_gen"] == 1

        # Day 2 diff with simulated crash before Mongo pointer swap, then idempotent retry
        day2 = {
            u_keep: {"login": u_keep, "display_name": "Keep", "followed_at": "2026-11-01T00:00:00Z"},
            u_new: {"login": u_new, "display_name": "New", "followed_at": "2026-11-02T03:00:00Z"},
        }
        real_commit = follower_sync.commit_follower_snapshot_meta
        monkeypatch.setattr(
            follower_sync,
            "commit_follower_snapshot_meta",
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("crash")),
        )
        with pytest.raises(RuntimeError, match="crash"):
            sync_broadcaster_followers(
                pg_conn,
                mongo_db,
                bid,
                settings,
                sync_date=date(2026, 11, 2),
                token_fn=lambda *a: "acc",
                fetch_fn=lambda *a: (day2, 2),
            )
        monkeypatch.setattr(follower_sync, "commit_follower_snapshot_meta", real_commit)

        r2 = sync_broadcaster_followers(
            pg_conn,
            mongo_db,
            bid,
            settings,
            sync_date=date(2026, 11, 2),
            token_fn=lambda *a: "acc",
            fetch_fn=lambda *a: (day2, 2),
        )
        assert r2["status"] == "completed" and r2["gained_count"] == 1 and r2["lost_count"] == 1
        changes = pg_conn.execute(
            "SELECT follower_user_id, change_type FROM follower_daily_change WHERE broadcaster_id = %s",
            (bid,),
        ).fetchall()
        assert set(changes) == {(u_new, "followed"), (u_leave, "unfollowed")}
        assert mongo_db.follower_snapshot_meta.find_one({"_id": bid})["active_gen"] == 2
        assert list(
            mongo_db.follower_snapshot_buckets.find({"broadcaster_id": bid, "gen": 1})
        ) == []
    finally:
        pg_conn.rollback()
        pg_conn.execute(
            "DELETE FROM users WHERE user_id = ANY(%s)",
            ([bid, u_keep, u_leave, u_new],),
        )
        pg_conn.commit()
        pg_conn.close()
        mongo_client.drop_database(mongo_db_name)
        mongo_client.close()


# ---------------------------------------------------------------------------
# 3. Endpoint auth tests via FastAPI TestClient
# ---------------------------------------------------------------------------


@pytest.fixture
def sync_env(monkeypatch):
    def _configure(*, logins: str = "", user_ids: str = "", cron_secret: str = ""):
        monkeypatch.setenv("ADMIN_TWITCH_LOGINS", logins)
        monkeypatch.setenv("ADMIN_USER_IDS", user_ids)
        monkeypatch.setenv("CRON_SECRET", cron_secret)
        get_settings.cache_clear()

    # In database mode, stub sync_all_authorized_broadcasters so endpoint auth tests
    # never call external Twitch APIs.
    if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
        from app.routers import admin as admin_router

        def _fake_sync_all(pg_pool, mongo_db, settings, *, broadcaster_id=None, **kwargs):
            bids = [broadcaster_id] if broadcaster_id else ["u_shroud", "u_pokimane"]
            return {
                "sync_date": datetime.now(timezone.utc).date().isoformat(),
                "total_broadcasters": len(bids),
                "succeeded": len(bids),
                "failed": 0,
                "results": [
                    {
                        "broadcaster_id": bid,
                        "status": "completed",
                        "is_baseline": False,
                        "follower_count": 10,
                        "gained_count": 1,
                        "lost_count": 0,
                        "error": None,
                    }
                    for bid in bids
                ],
            }

        monkeypatch.setattr(admin_router, "sync_all_authorized_broadcasters", _fake_sync_all)

    yield _configure
    get_settings.cache_clear()


def test_admin_sync_followers_auth_and_scoping(client, login_as, sync_env):
    sync_env(logins="viewer1")

    # 401 unauthenticated
    assert client.post("/api/admin/sync-followers").status_code == 401

    # 403 non-admin broadcaster
    login_as("u_pokimane")
    assert client.post("/api/admin/sync-followers").status_code == 403

    # 200 admin without broadcaster_id
    login_as("u_viewer1")
    resp_all = client.post("/api/admin/sync-followers")
    assert resp_all.status_code == 200
    body_all = resp_all.json()
    assert body_all["total_broadcasters"] >= 2
    assert body_all["succeeded"] == body_all["total_broadcasters"]
    assert body_all["failed"] == 0

    # 200 admin with broadcaster_id
    resp_one = client.post("/api/admin/sync-followers", params={"broadcaster_id": "u_shroud"})
    assert resp_one.status_code == 200
    body_one = resp_one.json()
    assert body_one["total_broadcasters"] == 1
    assert [r["broadcaster_id"] for r in body_one["results"]] == ["u_shroud"]


def test_cron_sync_followers_secret_validation(client, sync_env):
    # 503 when CRON_SECRET is empty
    sync_env(cron_secret="")
    assert client.post("/api/cron/sync-followers").status_code == 503

    # Configure CRON_SECRET
    sync_env(cron_secret="super-secret-cron-token")

    # 401 when header missing or wrong
    assert client.post("/api/cron/sync-followers").status_code == 401
    assert (
        client.post(
            "/api/cron/sync-followers",
            headers={"X-Cron-Secret": "wrong-secret"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/cron/sync-followers",
            headers={"Authorization": "Bearer wrong-secret"},
        ).status_code
        == 401
    )

    # 200 with valid X-Cron-Secret
    res_header = client.post(
        "/api/cron/sync-followers",
        headers={"X-Cron-Secret": "super-secret-cron-token"},
    )
    assert res_header.status_code == 200
    assert res_header.json()["total_broadcasters"] >= 1

    # 200 with valid Authorization: Bearer <secret>
    res_bearer = client.post(
        "/api/cron/sync-followers",
        headers={"Authorization": "Bearer super-secret-cron-token"},
    )
    assert res_bearer.status_code == 200
    assert res_bearer.json()["total_broadcasters"] >= 1
