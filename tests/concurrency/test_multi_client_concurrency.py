"""Real, independent HTTP clients; database constraints are checked after each race."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from threading import Barrier
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from pymongo import MongoClient
from pymongo.errors import InvalidOperation
import pytest

from app.config import get_settings
from app.deps import SESSION_COOKIE, sign_token
from app.main import app
from app.db import get_mongo_client, get_pg_pool


def _set_session_cookie(client: TestClient, user_id: str) -> None:
    token = sign_token(
        {"user_id": user_id, "exp": int(time.time()) + 3600},
        get_settings().auth_secret,
    )
    client.cookies.set(SESSION_COOKIE, token)


pytestmark = pytest.mark.skipif(
    os.getenv("DATA_BACKEND", "database").strip().lower() == "mock",
    reason="Concurrency persistence checks require PostgreSQL 16 and MongoDB 7",
)


@pytest.fixture
def clients():
    with TestClient(app) as control, ExitStack() as stack:
        # Only the control client owns lifespan; worker clients share no cookies or HTTP sessions.
        workers = [TestClient(app) for _ in range(8)]
        for client in workers:
            stack.callback(client.close)
        health = control.get("/api/health").json()
        assert health == {"status": "ok", "mode": "database", "postgres": True, "mongodb": True}
        settings = get_settings()
        with psycopg.connect(settings.database_url, autocommit=True) as pg:
            assert 160000 <= pg.info.server_version < 170000
            with MongoClient(settings.mongo_url, serverSelectionTimeoutMS=5000) as mongo:
                assert mongo.server_info()["version"].startswith("7.")
            yield control, workers, pg


@pytest.fixture
def token():
    return uuid4().hex


def race(workers, count, action):
    barrier = Barrier(count, timeout=15)

    def run(index):
        barrier.wait()
        return action(workers[index], index)

    with ThreadPoolExecutor(max_workers=count) as executor:
        futures = [executor.submit(run, index) for index in range(count)]
        return [future.result(timeout=30) for future in futures]


def test_optimistic_row_lock_tag_update_exactly_one_winner(clients, token):
    control, workers, pg = clients
    _set_session_cookie(control, "u_shroud")
    for worker in workers[:2]:
        _set_session_cookie(worker, "u_shroud")
    tag = control.post("/api/tags", json={"broadcaster_id": "u_shroud", "tag_name": token}).json()
    path = f'/api/tags/{tag["tag_id"]}'
    try:
        versions = [next(row for row in client.get("/api/tags", params={
            "broadcaster_id": "u_shroud",
        }).json()["items"] if row["tag_id"] == tag["tag_id"]) for client in workers[:2]]
        assert versions[0]["updated_at"] == versions[1]["updated_at"]
        responses = race(workers, 2, lambda client, i: client.put(path, json={
            "broadcaster_id": "u_shroud", "tag_name": f"{token}-{i}",
            "description": f"tab-{i}", "expected_updated_at": versions[i]["updated_at"],
        }))
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner = next(response.json() for response in responses if response.status_code == 200)
        stored = pg.execute("SELECT tag_name, description FROM tag WHERE tag_id = %s",
                            (tag["tag_id"],)).fetchone()
        assert stored == (winner["tag_name"], winner["description"])
    finally:
        control.delete(path, params={"broadcaster_id": "u_shroud"}).raise_for_status()


def test_concurrent_stream_tag_attach_detach_serializes_without_deadlocks(clients, token):
    control, workers, pg = clients
    _set_session_cookie(control, "u_shroud")
    for worker in workers:
        _set_session_cookie(worker, "u_shroud")
    msg_id = f"msg_{token}"
    stream_resp = control.post(
        "/api/webhooks/eventsub",
        headers={
            "Twitch-Eventsub-Subscription-Type": "stream.online",
            "Twitch-Eventsub-Message-Type": "notification",
            "Twitch-Eventsub-Message-Id": msg_id,
        },
        json={
            "event": {
                "id": f"st_{token}",
                "broadcaster_user_id": "u_shroud",
                "title": token,
                "game_name": "Just Chatting",
            },
        },
    )
    assert stream_resp.status_code == 200
    stream_id = stream_resp.json()["stream_id"]
    tags = [control.post("/api/tags", json={
        "broadcaster_id": "u_shroud", "tag_name": f"{token}-{i}",
    }).json()["tag_id"] for i in range(2)]
    base = f"/api/streams/{stream_id}/tags"
    try:
        for _ in range(3):
            responses = race(workers, 8, lambda client, i: (
                client.post(base, json={"broadcaster_id": "u_shroud", "tag_id": tags[i % 2]})
                if i < 4 else client.delete(f"{base}/{tags[i % 2]}", params={"broadcaster_id": "u_shroud"})
            ))
            assert [response.status_code for response in responses] == [200] * 8
            assert all(len({tag["tag_id"] for tag in response.json()["tags"]}) ==
                       len(response.json()["tags"]) for response in responses)
        # A deterministic final phase makes the database outcome verifiable despite racing toggles.
        responses = race(workers, 8, lambda client, i: client.post(
            base, json={"broadcaster_id": "u_shroud", "tag_id": tags[i % 2]},
        ))
        assert all(response.status_code == 200 for response in responses)
        assert pg.execute("SELECT COUNT(*) FROM stream_tag WHERE stream_id = %s",
                          (stream_id,)).fetchone()[0] == 2
        responses = race(workers, 8, lambda client, i: client.delete(
            f"{base}/{tags[i % 2]}", params={"broadcaster_id": "u_shroud"},
        ))
        assert all(response.status_code == 200 for response in responses)
        assert pg.execute("SELECT COUNT(*) FROM stream_tag WHERE stream_id = %s",
                          (stream_id,)).fetchone()[0] == 0
    finally:
        for tag_id in tags:
            control.delete(f"/api/tags/{tag_id}").raise_for_status()
        pg.execute("DELETE FROM stream WHERE stream_id = %s", (stream_id,))
        pg.execute("DELETE FROM webhook_message WHERE twitch_message_id = %s", (msg_id,))


def test_eight_concurrent_collection_upserts_store_one_bookmark(clients):
    control, workers, pg = clients
    for worker in workers:
        _set_session_cookie(worker, "u_viewer1")
    event_id = control.post("/api/simulator/emit", json={
        "broadcaster_id": "u_shroud", "event_type": "message",
    }).json()["event"]["event_id"]
    try:
        responses = race(workers, 8, lambda client, _: client.post(
            "/api/collections", json={"user_id": "u_viewer1", "event_id": event_id},
        ))
        assert all(response.status_code == 200 and response.json()["status"] == "in_collection"
                   for response in responses)
        assert pg.execute("SELECT COUNT(*) FROM collects WHERE user_id = 'u_viewer1' AND event_id = %s",
                          (event_id,)).fetchone()[0] == 1
        toggles = race(workers, 8, lambda client, i: (
            client.post("/api/collections", json={"user_id": "u_viewer1", "event_id": event_id}) if i % 2
            else client.delete(f"/api/collections/{event_id}", params={"user_id": "u_viewer1"})
        ))
        assert all(response.status_code == 200 for response in toggles)
        assert pg.execute("SELECT COUNT(*) FROM collects WHERE user_id = 'u_viewer1' AND event_id = %s",
                          (event_id,)).fetchone()[0] == 1
    finally:
        pg.execute("DELETE FROM webhook_message WHERE twitch_message_id = "
                   "(SELECT twitch_message_id FROM event WHERE event_id = %s)", (event_id,))
        pg.execute("DELETE FROM event WHERE event_id = %s", (event_id,))


def test_six_duplicate_keyword_creates_one_winner(clients, token):
    _, workers, pg = clients
    for worker in workers[:6]:
        _set_session_cookie(worker, "u_viewer1")
    try:
        responses = race(workers, 6, lambda client, i: client.post("/api/keywords", json={
            "user_id": "u_viewer1", "broadcaster_id": None,
            "keyword": token.upper() if i % 2 else token,
        }))
        assert sorted(response.status_code for response in responses) == [201] + [409] * 5
        assert all(response.json()["detail"] == "Keyword already tracked in this scope"
                   for response in responses if response.status_code == 409)
        assert pg.execute("""
            SELECT COUNT(*) FROM tracked_keyword
            WHERE user_id = 'u_viewer1' AND broadcaster_id IS NULL AND lower(keyword) = %s
        """, (token,)).fetchone()[0] == 1
    finally:
        pg.execute("DELETE FROM tracked_keyword WHERE user_id = 'u_viewer1' AND lower(keyword) = %s", (token,))


def test_eight_duplicate_webhooks_commit_one_event_and_unknown_actor(clients, token):
    _, workers, pg = clients
    user_id = f"concurrent_{token}"
    payload = {"subscription": {"type": "channel.chat.message"}, "event": {
        "broadcaster_user_id": "u_shroud", "chatter_user_id": user_id,
        "chatter_user_login": user_id, "chatter_user_name": "Concurrent newcomer",
        "message_id": f"chat_{token}", "message": {"text": "Duplicate delivery test"},
    }}
    try:
        responses = race(workers, 8, lambda client, _: client.post(
            "/api/webhooks/eventsub", headers={"Twitch-Eventsub-Message-Id": token}, json=payload,
        ))
        assert all(response.status_code == 200 for response in responses)
        bodies = [response.json() for response in responses]
        assert sum(not body["duplicate"] for body in bodies) == 1
        assert len({body["event_id"] for body in bodies}) == 1
        rows = pg.execute("SELECT event_id FROM event WHERE twitch_message_id = %s", (token,)).fetchall()
        assert rows == [(bodies[0]["event_id"],)]
        assert pg.execute("SELECT COUNT(*) FROM webhook_message WHERE twitch_message_id = %s",
                          (token,)).fetchone()[0] == 1
        assert pg.execute("SELECT COUNT(*) FROM message_event WHERE twitch_chat_message_id = %s",
                          (f"chat_{token}",)).fetchone()[0] == 1
        assert pg.execute("SELECT COUNT(*) FROM users WHERE user_id = %s", (user_id,)).fetchone()[0] == 1
    finally:
        pg.execute("DELETE FROM event WHERE twitch_message_id = %s", (token,))
        pg.execute("DELETE FROM webhook_message WHERE twitch_message_id = %s", (token,))
        pg.execute("DELETE FROM users WHERE user_id = %s", (user_id,))


def test_invalid_subtype_rolls_back_notification_actor_and_event(clients, token):
    control, _, pg = clients
    user_id = f"rollback_{token}"
    headers = {"Twitch-Eventsub-Message-Id": token}
    payload = {"subscription": {"type": "channel.cheer"}, "event": {
        "broadcaster_user_id": "u_shroud", "user_id": user_id, "bits": -1,
    }}
    try:
        assert control.post("/api/webhooks/eventsub", headers=headers, json=payload).status_code == 400
        assert pg.execute("SELECT COUNT(*) FROM users WHERE user_id = %s", (user_id,)).fetchone()[0] == 0
        assert pg.execute("SELECT COUNT(*) FROM event WHERE twitch_message_id = %s", (token,)).fetchone()[0] == 0
        assert pg.execute("SELECT COUNT(*) FROM webhook_message WHERE twitch_message_id = %s",
                          (token,)).fetchone()[0] == 0
        payload["event"]["bits"] = 10
        response = control.post("/api/webhooks/eventsub", headers=headers, json=payload)
        assert response.status_code == 200 and response.json()["duplicate"] is False
        assert control.post("/api/webhooks/eventsub", headers=headers, json=payload).json()["duplicate"] is True
    finally:
        pg.execute("DELETE FROM event WHERE twitch_message_id = %s", (token,))
        pg.execute("DELETE FROM webhook_message WHERE twitch_message_id = %s", (token,))
        pg.execute("DELETE FROM users WHERE user_id = %s", (user_id,))


def test_singleton_clients_close_on_shutdown_and_reopen():
    with TestClient(app) as control:
        barrier = Barrier(8, timeout=15)

        def acquire(_):
            barrier.wait()
            return get_pg_pool(), get_mongo_client()

        with ThreadPoolExecutor(max_workers=8) as executor:
            pairs = list(executor.map(acquire, range(8)))
        pool, mongo = pairs[0]
        assert all(pair[0] is pool and pair[1] is mongo for pair in pairs)
        assert control.get("/api/health").json()["status"] == "ok"
    assert pool.closed
    with pytest.raises(InvalidOperation):
        mongo.admin.command("ping")
    with TestClient(app) as control:
        assert control.get("/api/health").json()["status"] == "ok"
        assert get_pg_pool() is not pool
        assert get_mongo_client() is not mongo


def test_health_checks_mongodb_even_when_postgres_is_unavailable(clients, monkeypatch):
    control, _, _ = clients

    def unavailable():
        raise psycopg.OperationalError("Deliberately unavailable for this health check")

    monkeypatch.setattr("app.db.get_pg_pool", unavailable)
    assert control.get("/api/health").json() == {
        "status": "degraded", "mode": "database", "postgres": False, "mongodb": True,
    }
