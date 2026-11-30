import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest

from app.config import get_settings
from app.services import eventsub as eventsub_service


def _cleanup_streams_and_webhooks(stream_ids=(), message_ids=(), clear_xqc_test_streams=False):
    if os.getenv("DATA_BACKEND", "database").strip().lower() == "mock":
        return
    from app.db import get_pg_pool

    with get_pg_pool().connection() as conn:
        if clear_xqc_test_streams:
            conn.execute(
                """
                DELETE FROM stream
                WHERE broadcaster_id = 'u_xqc'
                  AND (
                      stream_id LIKE 'st_online_%'
                      OR stream_id LIKE 'st_default_%'
                      OR stream_id LIKE 'st_helix_%'
                      OR stream_id LIKE 'st_life_%'
                      OR stream_id LIKE 'st_lifecycle_%'
                  )
                """
            )
        if stream_ids:
            conn.execute("DELETE FROM stream WHERE stream_id = ANY(%s)", (list(stream_ids),))
        if message_ids:
            conn.execute(
                "DELETE FROM webhook_message WHERE twitch_message_id = ANY(%s)",
                (list(message_ids),),
            )
        conn.commit()


def test_analytics_overview_and_follower_changes(client, login_as):
    login_as("u_shroud")
    params = {"broadcaster_id": "u_shroud", "period": "15d"}
    overview = client.get("/api/analytics/overview", params=params)
    assert overview.status_code == 200
    body = overview.json()
    assert len(body["daily_messages"]) == 15
    assert len(body["event_distribution"]) == 5
    assert sum(day["count"] for day in body["daily_messages"]) == body["metrics"]["messages"]["value"]
    changes = client.get("/api/analytics/followers/changes", params=params).json()
    assert changes == body["follower_changes"]
    assert changes["net_change"] == len(changes["new_followers"]) - len(changes["lost_followers"])
    assert {"messages", "events", "bits", "subscriptions", "follows"} == body["today"].keys()


def test_search_logs_drive_trending_and_ignore_empty_queries(client, login_as, chat, token):
    chat(token)
    params = {"broadcaster_id": "u_shroud"}
    login_as("u_shroud")
    before = client.get("/api/analytics/interactions", params=params).json()
    client.get("/api/messages", params=params).raise_for_status()
    client.get("/api/messages", params={**params, "keyword": "  "}).raise_for_status()
    assert client.get("/api/analytics/interactions", params=params).json() == before
    searches = max((item["count"] for item in before["trending_searches"]), default=0) + 3
    login_as("u_viewer1")
    for index in range(searches):
        keyword = token.upper() if index % 2 else token
        client.get("/api/messages", params={**params, "keyword": keyword, "viewer_user_id": "u_viewer1"}).raise_for_status()
    login_as("u_shroud")
    data = client.get("/api/analytics/interactions", params=params).json()
    assert next(item["count"] for item in data["trending_searches"] if item["keyword"] == token) == searches
    assert client.get("/api/analytics/behavior-insights", params=params).json() == data
    login_as("u_pokimane")
    other = client.get("/api/analytics/interactions", params={"broadcaster_id": "u_pokimane"}).json()
    assert token not in {item["keyword"] for item in other["trending_searches"]}


def test_thread_views_aggregate_by_root(client, login_as, chat, token):
    root = chat(token)
    child = chat(f"reply {token}", parent_message_id=root["message_id"])
    login_as("u_shroud")
    before = client.get("/api/analytics/interactions", params={"broadcaster_id": "u_shroud"}).json()
    views = max((item["view_count"] for item in before["hot_threads"]), default=0) + 3
    login_as("u_viewer1")
    for index in range(views):
        event_id = child["event_id"] if index % 2 else root["event_id"]
        client.get(f"/api/messages/{event_id}/thread", params={"viewer_user_id": "u_viewer1"}).raise_for_status()
    login_as("u_shroud")
    data = client.get("/api/analytics/interactions", params={"broadcaster_id": "u_shroud"}).json()
    assert next(item["view_count"] for item in data["hot_threads"] if item["root_event_id"] == root["event_id"]) == views


def test_timeline_alias_and_stream_aggregates(client, login_as):
    login_as("u_shroud")
    response = client.get("/api/analytics/stream-timeline/st_101", params={"bucket_minutes": 5})
    assert response.status_code == 200
    timeline = response.json()
    assert timeline == client.get("/api/analytics/streams/st_101/timeline", params={"bucket_minutes": 5}).json()
    assert timeline["stream_id"] == "st_101"
    buckets = timeline["buckets"]
    assert buckets and timeline["highlights"]
    stream = next(item for item in client.get("/api/streams", params={"broadcaster_id": "u_shroud"}).json()["items"] if item["stream_id"] == "st_101")
    for field in ("message_count", "cheer_bits", "new_follows", "new_subs"):
        assert sum(bucket[field] for bucket in buckets) == stream[field]
    assert all(bucket["reply_count"] <= bucket["message_count"] for bucket in buckets)
    assert timeline["highlights"] == [bucket for bucket in buckets if bucket["is_highlight"]]


def test_tag_performance_and_top_interactors(client, login_as, emit):
    login_as("u_shroud")
    before = client.get("/api/analytics/top-interactors", params={"broadcaster_id": "u_shroud"}).json()
    old_bits = next(item["bits"] for item in before["items"] if item["user_id"] == "u_viewer1")
    emit("cheer")
    ranking = client.get("/api/analytics/top-interactors", params={"broadcaster_id": "u_shroud"}).json()
    assert next(item["bits"] for item in ranking["items"] if item["user_id"] == "u_viewer1") == old_bits + 100
    assert [item["score"] for item in ranking["items"]] == sorted((item["score"] for item in ranking["items"]), reverse=True)
    assert all(item["user_id"] is not None for item in ranking["items"])
    performance = client.get("/api/analytics/tag-performance", params={"broadcaster_id": "u_shroud"})
    assert performance.status_code == 200
    assert performance.json()["tags"] and performance.json()["categories"]
    assert all(0 <= item["reply_rate"] <= 1 for item in performance.json()["tags"])


def test_analytics_validation_and_missing_entities(client, login_as):
    login_as("u_shroud")
    assert client.get("/api/analytics/overview", params={"broadcaster_id": "missing"}).status_code == 403
    assert client.get("/api/analytics/stream-timeline/missing").status_code == 404
    assert client.get("/api/analytics/stream-timeline/st_101", params={"bucket_minutes": 0}).status_code == 422
    assert client.get("/api/analytics/overview", params={"broadcaster_id": "u_shroud", "period": "90d"}).status_code == 422


def test_webhook_verification_returns_plain_challenge(client):
    response = client.post("/api/webhooks/eventsub", headers={
        "Twitch-Eventsub-Message-Type": "webhook_callback_verification",
    }, json={"challenge": "verification-code", "subscription": {"type": "channel.follow"}})
    assert response.status_code == 200
    assert response.text == "verification-code"
    assert response.headers["content-type"].startswith("text/plain")
    assert client.post("/api/webhooks/eventsub", headers={
        "Twitch-Eventsub-Message-Type": "webhook_callback_verification",
    }, json={}).status_code == 400


@pytest.mark.parametrize("subscription,event_type,extra", [
    ("channel.follow", "follow", {"followed_at": "2026-11-21T06:00:00Z"}),
    ("channel.subscribe", "sub", {"tier": "2000"}),
    ("channel.subscription.gift", "gifting_sub", {"total": 7, "tier": "1000"}),
    ("channel.cheer", "cheer", {"bits": 123, "message": "Test cheer"}),
])
def test_webhook_ingestion_deduplicates_and_is_searchable(client, login_as, token, subscription, event_type, extra):
    payload = {"subscription": {"type": subscription}, "event": {
        "broadcaster_user_id": "u_shroud", "user_id": "u_gamer99",
        "user_name": "Gamer99", "user_login": "gamer99", **extra,
    }}
    headers = {"Twitch-Eventsub-Message-Id": token, "Twitch-Eventsub-Message-Type": "notification"}
    first = client.post("/api/webhooks/eventsub", headers=headers, json=payload)
    assert first.status_code == 200
    event_id = first.json()["event_id"]
    assert first.json() == {"status": "accepted", "duplicate": False, "event_id": event_id, "stream_id": None}
    second = client.post("/api/webhooks/eventsub", headers=headers, json=payload)
    assert second.json() == {"status": "accepted", "duplicate": True, "event_id": event_id, "stream_id": None}
    login_as("u_shroud")
    items = client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud",
                                            "event_type": event_type, "limit": 500}).json()["items"]
    assert sum(item["event_id"] == event_id for item in items) == 1
    stored = next(item for item in items if item["event_id"] == event_id)
    if "bits" in extra:
        assert stored["bits"] == extra["bits"] and extra["message"] in stored["summary"]
    if "total" in extra:
        assert stored["gift_total"] == extra["total"]
    if "tier" in extra:
        assert stored["tier"] == extra["tier"]


@pytest.mark.parametrize("subscription,extra", [
    ("channel.cheer", {"bits": 75}),
    ("channel.subscription.gift", {"total": 2, "tier": "1000"}),
])
def test_anonymous_webhook_discards_user_identity(client, login_as, token, subscription, extra):
    response = client.post("/api/webhooks/eventsub", headers={
        "Twitch-Eventsub-Message-Id": token, "Twitch-Eventsub-Subscription-Type": subscription,
    }, json={"event": {"broadcaster_user_id": "u_shroud", "user_id": "u_viewer1",
                      "user_name": "Should not appear", "is_anonymous": True, **extra}})
    assert response.status_code == 200
    login_as("u_shroud")
    items = client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud", "limit": 500}).json()["items"]
    event = next(item for item in items if item["event_id"] == response.json()["event_id"])
    assert event["is_anonymous"] is True and event["user_id"] is None and event["user_name"] == "Anonymous"
    login_as("u_viewer1")
    viewer = client.get("/api/events", params={"viewer_user_id": "u_viewer1", "limit": 500}).json()["items"]
    assert event["event_id"] not in {item["event_id"] for item in viewer}


def test_webhook_chat_with_new_user_and_body_notification_id(client, token):
    payload = {
        "notification_id": token, "subscription": {"type": "channel.chat.message"},
        "event": {"broadcaster_user_id": "u_shroud", "chatter_user_id": f"user-{token}",
                  "chatter_user_name": "New Chatter", "chatter_user_login": f"new_{token}",
                  "message_id": f"message-{token}", "message": {"text": token}},
    }
    first = client.post("/api/webhooks/eventsub", json=payload)
    assert first.status_code == 200
    assert client.post("/api/webhooks/eventsub", json=payload).json()["duplicate"] is True
    messages = client.get("/api/messages", params={"keyword": token}).json()
    assert messages["total"] == 1
    assert messages["items"][0]["user_name"] == "New Chatter"


@pytest.mark.parametrize("event_type", ["message", "cheer", "sub", "follow", "gifting_sub"])
def test_simulator_returns_persisted_event(client, login_as, emit, event_type):
    event = emit(event_type)
    assert event["event_type"] == event_type and event["broadcaster_id"] == "u_shroud"
    if event_type == "message":
        result = client.get(f'/api/messages/{event["event_id"]}/thread')
        assert result.status_code == 200
        assert result.json()["nodes"][0]["message"] == event["message"]
    else:
        login_as("u_shroud")
        result = client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud",
                                                  "event_type": event_type, "limit": 500})
        assert event["event_id"] in {item["event_id"] for item in result.json()["items"]}


def test_malformed_webhook_does_not_consume_dedup_id(client, token):
    headers = {"Twitch-Eventsub-Message-Id": token, "Twitch-Eventsub-Subscription-Type": "channel.cheer"}
    event = {"broadcaster_user_id": "u_shroud", "user_id": "u_viewer1", "bits": -1}
    assert client.post("/api/webhooks/eventsub", headers=headers, json={"event": event}).status_code == 400
    response = client.post("/api/webhooks/eventsub", headers=headers, json={"event": {**event, "bits": 10}})
    assert response.status_code == 200 and response.json()["duplicate"] is False
    assert client.post("/api/webhooks/eventsub", json={"subscription": {"type": "unsupported"}}).status_code == 400
    assert client.post("/api/webhooks/eventsub", json={"event": {}}).status_code == 400


def test_missing_broadcaster_and_invalid_simulator_type(client):
    assert client.post("/api/simulator/emit", json={"broadcaster_id": "missing", "event_type": "message"}).status_code == 404
    assert client.post("/api/simulator/emit", json={"broadcaster_id": "u_shroud", "event_type": "unfollow"}).status_code == 422
    assert client.post("/api/webhooks/eventsub", json={
        "subscription": {"type": "channel.follow"}, "event": {"broadcaster_user_id": "missing", "user_id": "u_viewer1"},
    }).status_code == 404


def test_concurrent_webhook_delivery_is_ingested_once(client, token):
    payload = {"subscription": {"type": "channel.cheer"}, "event": {
        "broadcaster_user_id": "u_shroud", "user_id": "u_viewer1", "bits": 42,
    }}
    def deliver(_):
        response = client.post("/api/webhooks/eventsub", headers={"Twitch-Eventsub-Message-Id": token}, json=payload)
        assert response.status_code == 200
        return response.json()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(deliver, range(4)))
    assert sum(not result["duplicate"] for result in results) == 1
    assert len({result["event_id"] for result in results}) == 1


def test_cross_channel_reply_rejected(client, chat, token):
    parent = chat(token, broadcaster_id="u_pokimane")
    response = client.post("/api/webhooks/eventsub", headers={"Twitch-Eventsub-Message-Id": uuid4().hex}, json={
        "subscription": {"type": "channel.chat.message"},
        "event": {"broadcaster_user_id": "u_shroud", "chatter_user_id": "u_viewer1",
                  "message_id": f"reply-{token}", "message": {"text": "invalid cross-channel reply"},
                  "reply": {"parent_message_id": parent["message_id"]}},
    })
    assert response.status_code == 400


@pytest.mark.parametrize("reply,expected", [({}, 400), ({"parent_message_id": "missing"}, 404)])
def test_invalid_reply_cannot_reference_nonmessage_event(client, token, reply, expected):
    response = client.post("/api/webhooks/eventsub", headers={"Twitch-Eventsub-Message-Id": token}, json={
        "subscription": {"type": "channel.chat.message"},
        "event": {"broadcaster_user_id": "u_shroud", "chatter_user_id": "u_viewer1",
                  "message_id": f"reply-{token}", "message": {"text": "invalid reply"}, "reply": reply},
    })
    assert response.status_code == expected


def test_global_search_logs_all_matching_channels_before_pagination(client, login_as, chat, token):
    channels = ("u_shroud", "u_pokimane")
    for channel in channels:
        chat(token, broadcaster_id=channel)
    before = []
    for channel in channels:
        login_as(channel)
        before.append(client.get("/api/analytics/interactions", params={"broadcaster_id": channel}).json())
    searches = max((item["count"] for result in before for item in result["trending_searches"]), default=0) + 1
    login_as(None)
    for _ in range(searches):
        response = client.get("/api/messages", params={"keyword": token, "limit": 1, "offset": 500})
        assert response.json() == {"total": 2, "items": []}
    for channel in channels:
        login_as(channel)
        analytics = client.get("/api/analytics/interactions", params={"broadcaster_id": channel}).json()
        assert next(row["count"] for row in analytics["trending_searches"] if row["keyword"] == token) == searches
    login_as("u_xqc")
    unrelated = client.get("/api/analytics/interactions", params={"broadcaster_id": "u_xqc"}).json()
    assert token not in {row["keyword"] for row in unrelated["trending_searches"]}


def test_webhook_stream_online_creates_stream_with_fields_defaults_and_dedup(client, login_as, token):
    started_at = "2026-11-29T10:00:00Z"
    stream_id = f"st_online_{token}"
    default_id = f"st_default_{token}"
    msg_online = f"msg_online_{token}"
    msg_default = f"msg_default_{token}"
    headers = {
        "Twitch-Eventsub-Message-Id": msg_online,
        "Twitch-Eventsub-Message-Type": "notification",
        "Twitch-Eventsub-Subscription-Type": "stream.online",
    }
    payload = {
        "event": {
            "id": stream_id,
            "broadcaster_user_id": "u_xqc",
            "started_at": started_at,
            "title": "Variety Marathon",
            "game_name": "Elden Ring",
        },
    }
    try:
        first = client.post("/api/webhooks/eventsub", headers=headers, json=payload)
        assert first.status_code == 200
        assert first.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": stream_id,
        }

        # Duplicate Twitch-Eventsub-Message-Id returns duplicate=True cleanly (200, no 409)
        duplicate = client.post("/api/webhooks/eventsub", headers=headers, json=payload)
        assert duplicate.status_code == 200
        assert duplicate.json() == {
            "status": "accepted",
            "duplicate": True,
            "event_id": None,
            "stream_id": stream_id,
        }

        # Fallback defaults when title and game_name are omitted
        default_resp = client.post(
            "/api/webhooks/eventsub",
            headers={
                "Twitch-Eventsub-Message-Id": msg_default,
                "Twitch-Eventsub-Message-Type": "notification",
                "Twitch-Eventsub-Subscription-Type": "stream.online",
            },
            json={"event": {"id": default_id, "broadcaster_user_id": "u_xqc"}},
        )
        assert default_resp.status_code == 200
        assert default_resp.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": default_id,
        }

        login_as("u_xqc")
        items = client.get("/api/streams", params={"broadcaster_id": "u_xqc"}).json()["items"]
        assert sum(item["stream_id"] == stream_id for item in items) == 1
        created = next(item for item in items if item["stream_id"] == stream_id)
        assert created["title"] == "Variety Marathon"
        assert created["stream_category"] == "Elden Ring"
        assert datetime.fromisoformat(created["started_at"].replace("Z", "+00:00")) == datetime(
            2026, 11, 29, 10, 0, 0, tzinfo=timezone.utc
        )
        assert created["ended_at"] is None

        fallback = next(item for item in items if item["stream_id"] == default_id)
        assert fallback["title"].lower() == "xqc's live stream"
        assert fallback["stream_category"] == "Just Chatting"
        assert fallback["ended_at"] is None
    finally:
        _cleanup_streams_and_webhooks(
            stream_ids=(stream_id, default_id),
            message_ids=(msg_online, msg_default),
        )


def test_webhook_stream_online_enriches_from_helix_when_configured(client, login_as, monkeypatch, token):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "helix_client_id")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "helix_client_secret")
    get_settings.cache_clear()
    eventsub_service._app_token_cache.clear()

    def fake_httpx_post(url, data=None, headers=None, json=None, timeout=10.0):
        req = httpx.Request("POST", url)
        assert url == eventsub_service.TWITCH_TOKEN_URL
        return httpx.Response(200, json={"access_token": "helix-app-token", "expires_in": 3600}, request=req)

    def fake_httpx_get(url, params=None, headers=None, timeout=10.0):
        req = httpx.Request("GET", url)
        assert url == eventsub_service.TWITCH_CHANNELS_URL
        assert params == {"broadcaster_id": "u_xqc"}
        assert headers["Authorization"] == "Bearer helix-app-token"
        return httpx.Response(
            200,
            json={"data": [{"broadcaster_id": "u_xqc", "title": "Helix Enriched Title", "game_name": "Counter-Strike 2"}]},
            request=req,
        )

    monkeypatch.setattr(eventsub_service.httpx, "post", fake_httpx_post)
    monkeypatch.setattr(eventsub_service.httpx, "get", fake_httpx_get)

    stream_id = f"st_helix_{token}"
    msg_helix = f"msg_helix_{token}"
    try:
        response = client.post(
            "/api/webhooks/eventsub",
            headers={
                "Twitch-Eventsub-Message-Id": msg_helix,
                "Twitch-Eventsub-Message-Type": "notification",
                "Twitch-Eventsub-Subscription-Type": "stream.online",
            },
            json={"event": {"id": stream_id, "broadcaster_user_id": "u_xqc"}},
        )
        assert response.status_code == 200
        assert response.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": stream_id,
        }
        login_as("u_xqc")
        items = client.get("/api/streams", params={"broadcaster_id": "u_xqc"}).json()["items"]
        created = next(item for item in items if item["stream_id"] == stream_id)
        assert created["title"] == "Helix Enriched Title"
        assert created["stream_category"] == "Counter-Strike 2"
        assert created["ended_at"] is None
    finally:
        _cleanup_streams_and_webhooks(stream_ids=(stream_id,), message_ids=(msg_helix,))
        eventsub_service._app_token_cache.clear()
        monkeypatch.delenv("TWITCH_CLIENT_ID", raising=False)
        monkeypatch.delenv("TWITCH_CLIENT_SECRET", raising=False)
        get_settings.cache_clear()


def test_webhook_channel_update_and_stream_offline_lifecycle(client, login_as, token):
    stream_id = f"st_life_{token}"
    msg_offline_none = f"msg_offline_none_{token}"
    msg_life_on = f"msg_life_on_{token}"
    msg_life_upd = f"msg_life_upd_{token}"
    msg_life_off = f"msg_life_off_{token}"
    _cleanup_streams_and_webhooks(clear_xqc_test_streams=True)
    try:
        # stream.offline when no open stream exists still returns 200 accepted with stream_id=None
        no_open = client.post(
            "/api/webhooks/eventsub",
            headers={
                "Twitch-Eventsub-Message-Id": msg_offline_none,
                "Twitch-Eventsub-Message-Type": "notification",
                "Twitch-Eventsub-Subscription-Type": "stream.offline",
            },
            json={"event": {"broadcaster_user_id": "u_xqc"}},
        )
        assert no_open.status_code == 200
        assert no_open.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": None,
        }

        # Open a stream via stream.online
        started_at = "2026-11-29T12:00:00Z"
        online = client.post(
            "/api/webhooks/eventsub",
            headers={
                "Twitch-Eventsub-Message-Id": msg_life_on,
                "Twitch-Eventsub-Message-Type": "notification",
                "Twitch-Eventsub-Subscription-Type": "stream.online",
            },
            json={
                "event": {
                    "id": stream_id,
                    "broadcaster_user_id": "u_xqc",
                    "started_at": started_at,
                    "title": "Initial Title",
                    "game_name": "Just Chatting",
                },
            },
        )
        assert online.status_code == 200

        # channel.update updates open stream's title and category_name
        update = client.post(
            "/api/webhooks/eventsub",
            headers={
                "Twitch-Eventsub-Message-Id": msg_life_upd,
                "Twitch-Eventsub-Message-Type": "notification",
                "Twitch-Eventsub-Subscription-Type": "channel.update",
            },
            json={
                "event": {
                    "broadcaster_user_id": "u_xqc",
                    "title": "Updated Ranked Grind",
                    "category_name": "VALORANT",
                },
            },
        )
        assert update.status_code == 200
        assert update.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": stream_id,
        }

        login_as("u_xqc")
        updated_stream = next(
            item for item in client.get("/api/streams", params={"broadcaster_id": "u_xqc"}).json()["items"]
            if item["stream_id"] == stream_id
        )
        assert updated_stream["title"] == "Updated Ranked Grind"
        assert updated_stream["stream_category"] == "VALORANT"
        assert updated_stream["ended_at"] is None

        # stream.offline with an earlier timestamp clamps ended_at >= started_at
        offline_headers = {
            "Twitch-Eventsub-Message-Id": msg_life_off,
            "Twitch-Eventsub-Message-Type": "notification",
            "Twitch-Eventsub-Subscription-Type": "stream.offline",
        }
        offline_payload = {
            "event": {
                "broadcaster_user_id": "u_xqc",
                "ended_at": "2026-11-29T11:30:00Z",
            },
        }
        offline = client.post("/api/webhooks/eventsub", headers=offline_headers, json=offline_payload)
        assert offline.status_code == 200
        assert offline.json() == {
            "status": "accepted",
            "duplicate": False,
            "event_id": None,
            "stream_id": stream_id,
        }

        # Duplicate stream.offline returns duplicate=True cleanly
        offline_dup = client.post("/api/webhooks/eventsub", headers=offline_headers, json=offline_payload)
        assert offline_dup.status_code == 200
        assert offline_dup.json() == {
            "status": "accepted",
            "duplicate": True,
            "event_id": None,
            "stream_id": None,
        }

        ended_stream = next(
            item for item in client.get("/api/streams", params={"broadcaster_id": "u_xqc"}).json()["items"]
            if item["stream_id"] == stream_id
        )
        assert ended_stream["ended_at"] is not None
        assert datetime.fromisoformat(ended_stream["ended_at"].replace("Z", "+00:00")) == datetime(
            2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc
        )
    finally:
        _cleanup_streams_and_webhooks(
            stream_ids=(stream_id,),
            message_ids=(msg_offline_none, msg_life_on, msg_life_upd, msg_life_off),
        )


def test_manual_stream_create_and_update_endpoints_not_allowed(client, login_as):
    login_as("u_shroud")
    create_resp = client.post("/api/streams", json={"broadcaster_id": "u_shroud", "title": "Manual"})
    assert create_resp.status_code == 405
    patch_resp = client.patch("/api/streams/st_101", json={"ended_at": "2026-11-29T12:00:00Z"})
    assert patch_resp.status_code in (404, 405)
