from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import uuid

import psycopg
from psycopg.rows import dict_row
from pymongo import MongoClient
import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db.mongo_queries import init_mongo
from db.queries import load_queries


BASE = datetime(2026, 11, 5, 6, tzinfo=timezone.utc)


def pytest_addoption(parser):
    parser.addoption(
        "--pg-url",
        default=os.environ.get("TW_TEST_PG_URL")
        or os.environ.get("DATABASE_URL")
        or "postgresql://twitch:twitch_pw@localhost:5433/twitch_witch",
    )
    parser.addoption(
        "--mongo-url",
        default=os.environ.get("TW_TEST_MONGO_URL")
        or os.environ.get("MONGO_URL")
        or "mongodb://localhost:27017",
    )
    parser.addoption(
        "--mongo-db",
        default=os.environ.get("TW_TEST_MONGO_DB") or os.environ.get("MONGO_DB", "twitch_witch"),
    )


@pytest.fixture(scope="session")
def pg_url(request):
    value = request.config.getoption("--pg-url")
    if not value:
        pytest.fail("Set TW_TEST_PG_URL or --pg-url to the seeded verification database")
    return value


@pytest.fixture(scope="session")
def pg_connection(pg_url):
    with psycopg.connect(pg_url, autocommit=True, row_factory=dict_row) as conn:
        assert 160000 <= conn.info.server_version < 170000
        conn.execute("SET TIME ZONE 'UTC'")
        yield conn


@pytest.fixture
def pg(pg_connection):
    with pg_connection.transaction(force_rollback=True):
        yield pg_connection


@pytest.fixture(scope="session")
def queries():
    return load_queries()


@pytest.fixture(scope="session")
def mongo_client(request):
    with MongoClient(request.config.getoption("--mongo-url"), tz_aware=True,
                     serverSelectionTimeoutMS=5000) as client:
        assert client.server_info()["version"].startswith("7.")
        yield client


@pytest.fixture(scope="session")
def seeded_mongo(mongo_client, request):
    return mongo_client[request.config.getoption("--mongo-db")]


@pytest.fixture
def mongo(mongo_client):
    name = f"tw_test_{uuid.uuid4().hex}"
    database = mongo_client[name]
    init_mongo(database)
    try:
        yield database
    finally:
        mongo_client.drop_database(name)


def add_event(pg, event_id, kind, actor="t_alice", channel="t_channel",
              stream="t_stream", minute=0, **details):
    pg.execute(
        """INSERT INTO event (event_id, broadcaster_id, user_id, stream_id, event_type, occurred_at)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (event_id, channel, actor, stream, kind, BASE + timedelta(minutes=minute)),
    )
    fields = {"event_id": event_id, **details}
    statement = psycopg.sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        psycopg.sql.Identifier(f"{kind}_event"),
        psycopg.sql.SQL(",").join(map(psycopg.sql.Identifier, fields)),
        psycopg.sql.SQL(",").join(psycopg.sql.Placeholder() for _ in fields),
    )
    pg.execute(statement, tuple(fields.values()))


@pytest.fixture
def sample(pg):
    for user in ("t_channel", "t_other", "t_alice", "t_bob"):
        pg.execute("INSERT INTO users (user_id, login, display_name) VALUES (%s, %s, %s)",
                   (user, user, user))
    for stream_id, day in (("t_stream", 0), ("t_empty", 1)):
        pg.execute(
            """INSERT INTO stream (stream_id, broadcaster_id, title, started_at, ended_at)
               VALUES (%s, 't_channel', 'Test stream', %s, %s)""",
            (stream_id, BASE + timedelta(days=day), BASE + timedelta(days=day, hours=1)),
        )
    for tag_id in ("t_tag_a", "t_tag_b"):
        pg.execute("INSERT INTO tag (tag_id, broadcaster_id, tag_name) VALUES (%s, 't_channel', %s)",
                   (tag_id, tag_id))
        pg.execute("INSERT INTO stream_tag VALUES ('t_stream', %s, 't_channel', DEFAULT)", (tag_id,))
    add_event(pg, "t_root", "message", message="GG root")
    add_event(pg, "t_reply", "message", actor="t_bob", minute=5, message="gg reply", reply_to_event_id="t_root")
    add_event(pg, "t_branch", "message", minute=10, message="GG branch", reply_to_event_id="t_root")
    add_event(pg, "t_leaf", "message", actor="t_bob", minute=15, message="GG leaf", reply_to_event_id="t_reply")
    add_event(pg, "t_literal", "message", minute=20, message="100%_ready\\done")
    add_event(pg, "t_cheer", "cheer", minute=10, bits=200)
    add_event(pg, "t_anon", "cheer", actor=None, minute=11, bits=500, is_anonymous=True)
    add_event(pg, "t_sub", "sub", actor="t_bob", minute=12, tier="1000", cumulative_months=3)
    add_event(pg, "t_gift", "gifting_sub", minute=13, tier="1000", total=4)
    add_event(pg, "t_follow", "follow", actor="t_bob", minute=14, followed_at=BASE + timedelta(minutes=14))
    add_event(pg, "t_sub_end", "sub_end", actor="t_bob", minute=17, tier="1000",
              ended_at=BASE + timedelta(minutes=17))
    pg.execute(
        """INSERT INTO follower_daily_change
           (broadcaster_id, sync_date, follower_user_id, change_type, followed_at, detected_at)
           VALUES
           ('t_channel', %s, 't_bob', 'followed', %s, %s),
           ('t_channel', %s, 't_alice', 'unfollowed', NULL, %s)""",
        (
            BASE.date(), BASE + timedelta(minutes=14), BASE + timedelta(minutes=15),
            BASE.date(), BASE + timedelta(minutes=16),
        ),
    )
    add_event(pg, "t_boundary", "cheer", stream=None, minute=60, bits=1000)
    add_event(pg, "t_other_msg", "message", channel="t_other", stream=None, message="GG other")
    for user, event_id, status in (
        ("t_alice", "t_root", "in_collection"), ("t_alice", "t_cheer", "in_collection"),
        ("t_alice", "t_leaf", "removed"), ("t_bob", "t_reply", "in_collection"),
    ):
        pg.execute("INSERT INTO collects (user_id, event_id, status) VALUES (%s, %s, %s)",
                   (user, event_id, status))
    for key, channel, keyword, status in (
        ("t_kw1", "t_channel", "GG", "active"), ("t_kw2", "t_channel", "no-such-fixture-word", "paused"),
        ("t_kw3", None, "100%_ready\\done", "active"),
    ):
        pg.execute(
            """INSERT INTO tracked_keyword (keyword_id, user_id, broadcaster_id, keyword, status)
               VALUES (%s, 't_alice', %s, %s, %s)""", (key, channel, keyword, status),
        )
    pg.execute("SET CONSTRAINTS ALL IMMEDIATE")
    pg.execute("SET CONSTRAINTS ALL DEFERRED")
    return pg
