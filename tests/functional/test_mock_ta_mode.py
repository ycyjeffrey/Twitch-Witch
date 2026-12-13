"""Functional tests for Mock TA / Demo mode: one-click Mock Admin login, Event Simulator, and strict database-mode guards."""

import pytest

from app.config import get_settings
from app.deps import SESSION_COOKIE, get_mock_repo, is_admin_user


@pytest.fixture
def backend_mode(monkeypatch):
    def _set(
        mode: str,
        *,
        admin_user_ids: str | None = None,
        admin_twitch_logins: str | None = None,
        enable_dev_login: str | None = None,
    ):
        monkeypatch.setenv("DATA_BACKEND", mode)
        if enable_dev_login is None:
            monkeypatch.delenv("ENABLE_DEV_LOGIN", raising=False)
        else:
            monkeypatch.setenv("ENABLE_DEV_LOGIN", enable_dev_login)
        if admin_user_ids is not None:
            monkeypatch.setenv("ADMIN_USER_IDS", admin_user_ids)
        if admin_twitch_logins is not None:
            monkeypatch.setenv("ADMIN_TWITCH_LOGINS", admin_twitch_logins)
        get_settings.cache_clear()

    yield _set
    monkeypatch.undo()
    get_settings.cache_clear()


def test_auth_me_reports_mock_mode_flag(client, backend_mode):
    backend_mode("mock")
    mock_resp = client.get("/api/auth/me")
    assert mock_resp.status_code == 200
    assert mock_resp.json()["mock_mode"] is True

    backend_mode("database")
    db_resp = client.get("/api/auth/me")
    assert db_resp.status_code == 200
    assert db_resp.json()["mock_mode"] is False


def test_mock_login_sets_session_and_grants_admin_broadcaster_access(client, backend_mode):
    backend_mode("mock", admin_user_ids="", admin_twitch_logins="")

    login_resp = client.post("/api/auth/mock/login")
    assert login_resp.status_code == 200
    assert SESSION_COOKIE in login_resp.cookies

    body = login_resp.json()
    assert body["authenticated"] is True
    assert body["mock_mode"] is True
    assert body["is_admin"] is True
    assert body["user"]["user_id"] == "u_shroud"
    assert body["user"]["is_broadcaster"] is True

    me_resp = client.get("/api/auth/me")
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["authenticated"] is True
    assert me_body["mock_mode"] is True
    assert me_body["is_admin"] is True
    assert me_body["user"]["user_id"] == "u_shroud"
    assert me_body["user"]["is_broadcaster"] is True

    admin_resp = client.get("/api/admin/broadcasters")
    assert admin_resp.status_code == 200
    assert admin_resp.json()["total"] >= 2

    dash_resp = client.get("/api/dashboard")
    assert dash_resp.status_code == 200
    assert dash_resp.json()["broadcaster_id"] == "u_shroud"


def test_mock_login_restores_broadcaster_after_revoke(client, backend_mode):
    backend_mode("mock")
    assert client.post("/api/auth/mock/login").status_code == 200
    revoke_resp = client.post("/api/auth/broadcaster/revoke")
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["user"]["is_broadcaster"] is False

    relogin_resp = client.post("/api/auth/mock/login")
    assert relogin_resp.status_code == 200
    assert relogin_resp.json()["user"]["is_broadcaster"] is True

    emit_resp = client.post(
        "/api/simulator/emit",
        json={"broadcaster_id": "u_shroud", "subscription_type": "channel.follow", "user_id": "u_viewer1"},
    )
    assert emit_resp.status_code == 200


def test_simulator_emit_all_8_subscription_types(client, backend_mode, token):
    backend_mode("mock")
    assert client.post("/api/auth/mock/login").status_code == 200

    # 1. channel.chat.message (normal + reply using reply_to_event_id)
    parent_text = f"Mock parent message {token}"
    parent_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.chat.message",
            "user_id": "u_viewer1",
            "message": parent_text,
            "color": "#9146FF",
        },
    )
    assert parent_emit.status_code == 200
    parent_event_id = parent_emit.json()["event_id"]
    assert parent_event_id is not None

    reply_text = f"Mock reply message {token}"
    reply_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.chat.message",
            "user_id": "u_gamer99",
            "message": reply_text,
            "reply_to_event_id": parent_event_id,
        },
    )
    assert reply_emit.status_code == 200
    reply_event_id = reply_emit.json()["event_id"]

    msg_resp = client.get("/api/messages", params={"broadcaster_id": "u_shroud", "keyword": token})
    assert msg_resp.status_code == 200
    msgs_by_id = {m["event_id"]: m for m in msg_resp.json()["items"]}
    assert parent_event_id in msgs_by_id
    assert reply_event_id in msgs_by_id
    assert msgs_by_id[parent_event_id]["message"] == parent_text
    assert msgs_by_id[reply_event_id]["message"] == reply_text
    assert msgs_by_id[reply_event_id]["reply_to_event_id"] == parent_event_id

    # 2. channel.follow
    follow_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.follow",
            "user_id": "u_viewer1",
        },
    )
    assert follow_emit.status_code == 200
    follow_id = follow_emit.json()["event_id"]

    # 3. channel.subscribe (tier 2000)
    sub_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.subscribe",
            "user_id": "u_viewer1",
            "tier": "2000",
        },
    )
    assert sub_emit.status_code == 200
    sub_id = sub_emit.json()["event_id"]

    # 4. channel.subscription.end (tier 1000)
    sub_end_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.subscription.end",
            "user_id": "u_viewer1",
            "tier": "1000",
        },
    )
    assert sub_end_emit.status_code == 200
    sub_end_id = sub_end_emit.json()["event_id"]

    # 5. channel.subscription.gift (anonymous, total 5)
    gift_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.subscription.gift",
            "is_anonymous": True,
            "tier": "1000",
            "total": 5,
        },
    )
    assert gift_emit.status_code == 200
    gift_id = gift_emit.json()["event_id"]

    # 6. channel.cheer (500 bits)
    cheer_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.cheer",
            "user_id": "u_viewer1",
            "bits": 500,
            "message": f"Cheer500 {token}",
        },
    )
    assert cheer_emit.status_code == 200
    cheer_id = cheer_emit.json()["event_id"]

    events_resp = client.get(
        "/api/events",
        params={"role": "broadcaster", "broadcaster_id": "u_shroud", "limit": 100},
    )
    assert events_resp.status_code == 200
    events_by_id = {e["event_id"]: e for e in events_resp.json()["items"]}

    assert follow_id in events_by_id and events_by_id[follow_id]["event_type"] == "follow"
    assert sub_id in events_by_id and events_by_id[sub_id]["event_type"] == "sub"
    assert events_by_id[sub_id]["tier"] == "2000"
    assert sub_end_id in events_by_id and events_by_id[sub_end_id]["event_type"] == "sub_end"
    assert events_by_id[sub_end_id]["tier"] == "1000"
    assert gift_id in events_by_id and events_by_id[gift_id]["event_type"] == "gifting_sub"
    assert events_by_id[gift_id]["gift_total"] == 5
    assert events_by_id[gift_id]["is_anonymous"] is True
    assert cheer_id in events_by_id and events_by_id[cheer_id]["event_type"] == "cheer"
    assert events_by_id[cheer_id]["bits"] == 500

    # 7 & 8. stream.online & stream.offline
    stream_title = f"Mock TA Demo Stream {token[:8]}"
    online_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "stream.online",
            "title": stream_title,
            "game_name": "Valorant",
        },
    )
    assert online_emit.status_code == 200
    stream_id = online_emit.json()["stream_id"]
    assert stream_id is not None

    streams_online = client.get("/api/streams", params={"broadcaster_id": "u_shroud"}).json()["items"]
    live_stream = next(s for s in streams_online if s["stream_id"] == stream_id)
    assert live_stream["title"] == stream_title
    assert live_stream["stream_category"] == "Valorant"
    assert live_stream["ended_at"] is None

    offline_emit = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "stream.offline",
        },
    )
    assert offline_emit.status_code == 200

    streams_offline = client.get("/api/streams", params={"broadcaster_id": "u_shroud"}).json()["items"]
    ended_stream = next(s for s in streams_offline if s["stream_id"] == stream_id)
    assert ended_stream["ended_at"] is not None


def test_strict_mock_only_security_guards_in_database_mode(client, backend_mode):
    backend_mode("database", admin_user_ids="", admin_twitch_logins="")

    me_resp = client.get("/api/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["mock_mode"] is False
    assert me_resp.json()["dev_login_enabled"] is False

    login_resp = client.post("/api/auth/mock/login")
    assert login_resp.status_code == 404

    emit_resp = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.chat.message",
            "message": "should be blocked",
        },
    )
    assert emit_resp.status_code == 404

    shroud_user = {"user_id": "u_shroud", "user_login": "shroud"}
    assert is_admin_user(shroud_user) is False

    # Explicit allowlist still works in database mode
    backend_mode("database", admin_user_ids="u_shroud", admin_twitch_logins="")
    assert is_admin_user(shroud_user) is True

    backend_mode("database", admin_user_ids="", admin_twitch_logins="shroud")
    assert is_admin_user(shroud_user) is True


def test_database_mode_opt_in_dev_login_allows_demo_admin_but_blocks_simulator(
    client, backend_mode, monkeypatch
):
    backend_mode("database", admin_user_ids="", admin_twitch_logins="", enable_dev_login="true")
    monkeypatch.setattr("app.deps.get_database_repo", get_mock_repo)

    me_before = client.get("/api/auth/me")
    assert me_before.status_code == 200
    me_before_body = me_before.json()
    assert me_before_body["mock_mode"] is False
    assert me_before_body["dev_login_enabled"] is True

    login_resp = client.post("/api/auth/mock/login")
    assert login_resp.status_code == 200
    assert SESSION_COOKIE in login_resp.cookies
    body = login_resp.json()
    assert body["authenticated"] is True
    assert body["mock_mode"] is False
    assert body["dev_login_enabled"] is True
    assert body["is_admin"] is True
    assert body["user"]["user_id"] == "u_shroud"
    assert body["user"]["is_broadcaster"] is True

    me_after = client.get("/api/auth/me")
    assert me_after.status_code == 200
    me_after_body = me_after.json()
    assert me_after_body["authenticated"] is True
    assert me_after_body["mock_mode"] is False
    assert me_after_body["dev_login_enabled"] is True
    assert me_after_body["is_admin"] is True

    # Event Simulator remains strictly mock-only even with ENABLE_DEV_LOGIN=true
    emit_resp = client.post(
        "/api/simulator/emit",
        json={
            "broadcaster_id": "u_shroud",
            "subscription_type": "channel.chat.message",
            "message": "should still be blocked in database mode",
        },
    )
    assert emit_resp.status_code == 404
