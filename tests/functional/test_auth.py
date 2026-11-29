"""Functional tests for Twitch OAuth 2.0 login and cookie session endpoints."""

import os
from urllib.parse import parse_qs, urlparse

import pytest

from app.config import get_settings
from app.routers import auth as auth_router


@pytest.fixture(autouse=True)
def reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _configure_twitch(monkeypatch, client_id="test_client_id", client_secret="test_client_secret"):
    monkeypatch.setenv("TWITCH_CLIENT_ID", client_id)
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", client_secret)
    monkeypatch.setenv("TWITCH_REDIRECT_URI", "http://localhost:8000/api/auth/twitch/callback")
    monkeypatch.setenv("TWITCH_OAUTH_SCOPES", "user:read:email")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    get_settings.cache_clear()


def test_auth_me_unauthenticated(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "")
    get_settings.cache_clear()

    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {
        "authenticated": False,
        "user": None,
        "twitch_configured": False,
    }

    _configure_twitch(monkeypatch)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {
        "authenticated": False,
        "user": None,
        "twitch_configured": True,
    }


def test_twitch_login_unconfigured_redirects_with_error(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    get_settings.cache_clear()

    response = client.get("/api/auth/twitch/login", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:5173/?auth_error=twitch_not_configured"


def test_twitch_login_configured_redirects_to_twitch_and_sets_state_cookie(client, monkeypatch):
    _configure_twitch(monkeypatch)

    response = client.get("/api/auth/twitch/login", follow_redirects=False)
    assert response.status_code == 302

    location = response.headers["location"]
    parsed = urlparse(location)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == auth_router.TWITCH_AUTHORIZE_URL

    query = parse_qs(parsed.query)
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["test_client_id"]
    assert query["redirect_uri"] == ["http://localhost:8000/api/auth/twitch/callback"]
    assert query["scope"] == ["user:read:email"]
    assert "state" in query and len(query["state"][0]) > 10
    assert "force_verify" not in query

    assert auth_router.STATE_COOKIE in response.cookies
    cookie_payload = auth_router.verify_token(
        response.cookies[auth_router.STATE_COOKIE],
        get_settings().auth_secret,
    )
    assert cookie_payload is not None
    assert cookie_payload["state"] == query["state"][0]


def test_twitch_callback_rejects_missing_or_mismatched_state(client, monkeypatch):
    _configure_twitch(monkeypatch)

    # Missing state cookie and query params
    resp_missing = client.get("/api/auth/twitch/callback", follow_redirects=False)
    assert resp_missing.status_code == 302
    assert resp_missing.headers["location"] == "http://localhost:5173/?auth_error=invalid_state"

    # Valid login sets state cookie, then callback with wrong state
    login_resp = client.get("/api/auth/twitch/login", follow_redirects=False)
    assert login_resp.status_code == 302

    resp_mismatch = client.get(
        "/api/auth/twitch/callback",
        params={"code": "fake-code", "state": "wrong-state"},
        follow_redirects=False,
    )
    assert resp_mismatch.status_code == 302
    assert resp_mismatch.headers["location"] == "http://localhost:5173/?auth_error=invalid_state"


def test_twitch_callback_handles_access_denied_error(client, monkeypatch):
    _configure_twitch(monkeypatch)

    response = client.get(
        "/api/auth/twitch/callback",
        params={"error": "access_denied", "error_description": "The user denied you access"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == (
        "http://localhost:5173/?auth_error=The%20user%20denied%20you%20access"
    )


def test_full_oauth_callback_flow_and_logout(client, monkeypatch):
    _configure_twitch(monkeypatch)

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings: f"access-token-for-{code}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_987654",
            "login": "witch_streamer",
            "display_name": "WitchStreamer",
            "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/witch.png",
            "broadcaster_type": "partner",
        },
    )

    try:
        login_resp = client.get("/api/auth/twitch/login", follow_redirects=False)
        assert login_resp.status_code == 302
        state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

        cb_resp = client.get(
            "/api/auth/twitch/callback",
            params={"code": "oauth-code-123", "state": state},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "http://localhost:5173/?auth=success"
        assert auth_router.SESSION_COOKIE in cb_resp.cookies

        me_resp = client.get("/api/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json() == {
            "authenticated": True,
            "user": {
                "user_id": "tw_987654",
                "user_login": "witch_streamer",
                "user_name": "WitchStreamer",
                "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/witch.png",
                "is_broadcaster": True,
                "collection_status": "active",
            },
            "twitch_configured": True,
        }

        users_resp = client.get("/api/users")
        assert users_resp.status_code == 200
        users_by_id = {u["user_id"]: u for u in users_resp.json()["users"]}
        assert "tw_987654" in users_by_id
        assert users_by_id["tw_987654"]["is_broadcaster"] is True
        assert users_by_id["tw_987654"]["profile_image_url"] == (
            "https://static-cdn.jtvnw.net/jtv_user_pictures/witch.png"
        )

        logout_resp = client.post("/api/auth/logout")
        assert logout_resp.status_code == 200
        assert logout_resp.json() == {
            "authenticated": False,
            "user": None,
            "twitch_configured": True,
        }

        me_after = client.get("/api/auth/me")
        assert me_after.status_code == 200
        assert me_after.json() == {
            "authenticated": False,
            "user": None,
            "twitch_configured": True,
        }
    finally:
        if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
            from app.db import get_pg_pool
            with get_pg_pool().connection() as conn:
                conn.execute("DELETE FROM users WHERE user_id = %s", ("tw_987654",))
                conn.commit()
