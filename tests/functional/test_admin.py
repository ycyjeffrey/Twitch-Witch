"""Functional tests for Admin allowlist, overview endpoint, and read-only cross-channel inspection."""

from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.deps import get_repo
from app.services.twitch_tokens import encrypt_token


@pytest.fixture
def admin_env(monkeypatch):
    def _configure(*, logins: str = "", user_ids: str = ""):
        monkeypatch.setenv("ADMIN_TWITCH_LOGINS", logins)
        monkeypatch.setenv("ADMIN_USER_IDS", user_ids)
        get_settings.cache_clear()

    yield _configure
    get_settings.cache_clear()


def test_auth_me_reports_is_admin_from_allowlist(client, login_as, admin_env):
    admin_env(logins="", user_ids="")
    assert client.get("/api/auth/me").json()["is_admin"] is False

    login_as("u_viewer1")
    assert client.get("/api/auth/me").json()["is_admin"] is False

    # Case-insensitive login match
    admin_env(logins="  VIEWER1 , other_admin ")
    assert client.get("/api/auth/me").json()["is_admin"] is True

    # User ID match
    admin_env(logins="", user_ids="u_shroud")
    assert client.get("/api/auth/me").json()["is_admin"] is False
    login_as("u_shroud")
    assert client.get("/api/auth/me").json()["is_admin"] is True


def test_admin_broadcasters_requires_admin(client, login_as, admin_env):
    admin_env(logins="viewer1")

    assert client.get("/api/admin/broadcasters").status_code == 401

    login_as("u_shroud")
    assert client.get("/api/admin/broadcasters").status_code == 403

    login_as("u_viewer1")
    resp = client.get("/api/admin/broadcasters")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == len(body["items"])
    assert body["total"] >= 2
    by_id = {item["user_id"]: item for item in body["items"]}
    assert "u_shroud" in by_id
    assert "u_pokimane" in by_id
    assert "u_viewer1" not in by_id


def test_admin_broadcasters_reports_token_health(client, login_as, admin_env):
    admin_env(user_ids="u_viewer1")
    repo = get_repo()
    settings = get_settings()

    had_token = repo.get_broadcaster_token("u_shroud")
    try:
        repo.upsert_broadcaster_token(
            broadcaster_id="u_shroud",
            access_token_enc=encrypt_token("acc-test", settings),
            refresh_token_enc=encrypt_token("ref-test", settings),
            granted_scopes=["user:read:chat", "bits:read"],
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
            status="active",
        )
        login_as("u_viewer1")
        resp = client.get("/api/admin/broadcasters")
        assert resp.status_code == 200
        by_id = {item["user_id"]: item for item in resp.json()["items"]}
        shroud = by_id["u_shroud"]
        assert shroud["token_status"] == "active"
        assert set(shroud["granted_scopes"]) == {"user:read:chat", "bits:read"}
        assert "moderator:read:followers" in shroud["missing_scopes"]
        assert "bits:read" not in shroud["missing_scopes"]
        assert shroud["total_events"] >= 0
        assert shroud["total_streams"] >= 0
    finally:
        if had_token:
            repo.upsert_broadcaster_token(
                broadcaster_id="u_shroud",
                access_token_enc=had_token["access_token_enc"],
                refresh_token_enc=had_token["refresh_token_enc"],
                granted_scopes=had_token["granted_scopes"],
                expires_at=had_token["expires_at"],
                status=had_token["status"],
            )
        else:
            repo.delete_broadcaster_token("u_shroud")


def test_admin_broadcasters_separates_events_and_messages(client, login_as, admin_env, emit):
    admin_env(logins="viewer1")

    def get_shroud_counts():
        login_as("u_viewer1")
        items = client.get("/api/admin/broadcasters").json()["items"]
        return next(item for item in items if item["user_id"] == "u_shroud")

    before = get_shroud_counts()
    emit("message", broadcaster_id="u_shroud")
    after_msg = get_shroud_counts()
    assert after_msg["total_messages"] == before["total_messages"] + 1
    assert after_msg["total_events"] == before["total_events"]

    emit("follow", broadcaster_id="u_shroud")
    after_ev = get_shroud_counts()
    assert after_ev["total_messages"] == after_msg["total_messages"]
    assert after_ev["total_events"] == after_msg["total_events"] + 1


def test_admin_can_read_any_broadcaster_channel_including_non_broadcaster_admin(
    client, login_as, admin_env
):
    admin_env(logins="viewer1")
    login_as("u_viewer1")

    # Without broadcaster_id, a non-broadcaster admin gets 400
    assert client.get("/api/dashboard").status_code == 400

    # Inspect u_pokimane across all broadcaster read endpoints
    assert client.get("/api/dashboard", params={"broadcaster_id": "u_pokimane"}).status_code == 200
    assert (
        client.get(
            "/api/events",
            params={"role": "broadcaster", "broadcaster_id": "u_pokimane"},
        ).status_code
        == 200
    )
    assert (
        client.get("/api/events/initiators", params={"broadcaster_id": "u_pokimane"}).status_code
        == 200
    )
    assert (
        client.get(
            "/api/users/search",
            params={"q": "a", "scope": "initiator", "broadcaster_id": "u_pokimane"},
        ).status_code
        == 200
    )
    assert (
        client.get("/api/analytics/overview", params={"broadcaster_id": "u_pokimane"}).status_code
        == 200
    )
    assert (
        client.get(
            "/api/analytics/followers/changes", params={"broadcaster_id": "u_pokimane"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/analytics/behavior-insights", params={"broadcaster_id": "u_pokimane"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/analytics/tag-performance", params={"broadcaster_id": "u_pokimane"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/analytics/top-interactors", params={"broadcaster_id": "u_pokimane"}
        ).status_code
        == 200
    )

    streams_resp = client.get("/api/streams", params={"broadcaster_id": "u_pokimane"})
    assert streams_resp.status_code == 200
    assert client.get("/api/tags", params={"broadcaster_id": "u_pokimane"}).status_code == 200

    streams = streams_resp.json()["items"]
    if streams:
        stream_id = streams[0]["stream_id"]
        assert client.get(f"/api/analytics/stream-timeline/{stream_id}").status_code == 200


def test_admin_cannot_write_to_other_broadcasters_channel(client, login_as, admin_env, token):
    # Admin who IS a broadcaster (u_shroud) inspecting u_pokimane
    admin_env(user_ids="u_shroud")
    login_as("u_shroud")

    # Reading u_pokimane succeeds
    poki_tags = client.get("/api/tags", params={"broadcaster_id": "u_pokimane"})
    assert poki_tags.status_code == 200
    poki_streams = client.get("/api/streams", params={"broadcaster_id": "u_pokimane"})
    assert poki_streams.status_code == 200

    # Writing to u_pokimane is strictly forbidden
    assert (
        client.post(
            "/api/tags",
            json={
                "broadcaster_id": "u_pokimane",
                "tag_name": f"blocked-{token[:6]}",
                "description": "should fail",
            },
        ).status_code
        == 403
    )

    if poki_tags.json()["items"]:
        poki_tag = poki_tags.json()["items"][0]
        assert (
            client.put(
                f"/api/tags/{poki_tag['tag_id']}",
                json={
                    "broadcaster_id": "u_pokimane",
                    "tag_name": "hijack",
                    "description": "nope",
                    "expected_updated_at": poki_tag["updated_at"],
                },
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/tags/{poki_tag['tag_id']}",
                params={"broadcaster_id": "u_pokimane"},
            ).status_code
            == 403
        )

    if poki_streams.json()["items"] and poki_tags.json()["items"]:
        stream_id = poki_streams.json()["items"][0]["stream_id"]
        tag_id = poki_tags.json()["items"][0]["tag_id"]
        assert (
            client.post(
                f"/api/streams/{stream_id}/tags",
                json={"broadcaster_id": "u_pokimane", "tag_id": tag_id},
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/streams/{stream_id}/tags/{tag_id}",
                params={"broadcaster_id": "u_pokimane"},
            ).status_code
            == 403
        )

    # Admin can still write to their OWN broadcaster channel
    created = client.post(
        "/api/tags",
        json={
            "broadcaster_id": "u_shroud",
            "tag_name": f"self-{token[:6]}",
            "description": "allowed on self",
        },
    )
    assert created.status_code == 201
    tag_id = created.json()["tag_id"]
    assert client.delete(f"/api/tags/{tag_id}", params={"broadcaster_id": "u_shroud"}).status_code == 200


def test_non_admin_broadcaster_remains_isolated(client, login_as, admin_env):
    admin_env(logins="someone_else")
    login_as("u_shroud")

    assert client.get("/api/dashboard", params={"broadcaster_id": "u_pokimane"}).status_code == 403
    assert client.get("/api/streams", params={"broadcaster_id": "u_pokimane"}).status_code == 403
    assert client.get("/api/tags", params={"broadcaster_id": "u_pokimane"}).status_code == 403
    assert (
        client.get("/api/analytics/overview", params={"broadcaster_id": "u_pokimane"}).status_code
        == 403
    )
    assert (
        client.get(
            "/api/events",
            params={"role": "broadcaster", "broadcaster_id": "u_pokimane"},
        ).status_code
        == 403
    )
