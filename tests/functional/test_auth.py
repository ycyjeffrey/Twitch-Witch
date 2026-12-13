"""Functional tests for Twitch OAuth 2.0 login, EventSub sync, and webhook HMAC verification."""

import hashlib
import hmac
import json
import os
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.config import get_settings
from app.routers import auth as auth_router
from app.services import eventsub as eventsub_service


@pytest.fixture(autouse=True)
def reset_settings_cache():
    get_settings.cache_clear()
    eventsub_service._app_token_cache.clear()
    yield
    get_settings.cache_clear()
    eventsub_service._app_token_cache.clear()


def _configure_twitch(monkeypatch, client_id="test_client_id", client_secret="test_client_secret"):
    monkeypatch.setenv("TWITCH_CLIENT_ID", client_id)
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", client_secret)
    monkeypatch.setenv("TWITCH_REDIRECT_URI", "http://localhost:8000/api/auth/twitch/callback")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    monkeypatch.delenv("TWITCH_LOGIN_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_BROADCASTER_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_OAUTH_SCOPES", raising=False)
    get_settings.cache_clear()


def _cleanup_user(user_id: str) -> None:
    if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
        from app.db import get_pg_pool
        with get_pg_pool().connection() as conn:
            conn.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
            conn.commit()


def test_auth_me_unauthenticated(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "")
    get_settings.cache_clear()

    settings = get_settings()
    is_mock = settings.data_backend == "mock"
    dev_login = is_mock or settings.enable_dev_login
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {
        "authenticated": False,
        "user": None,
        "is_admin": False,
        "twitch_configured": False,
        "mock_mode": is_mock,
        "dev_login_enabled": dev_login,
    }

    _configure_twitch(monkeypatch)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json() == {
        "authenticated": False,
        "user": None,
        "is_admin": False,
        "twitch_configured": True,
        "mock_mode": is_mock,
        "dev_login_enabled": dev_login,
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
    assert "scope" not in query
    assert "state" in query and len(query["state"][0]) > 10
    assert "force_verify" not in query

    assert auth_router.STATE_COOKIE in response.cookies
    cookie_payload = auth_router.verify_token(
        response.cookies[auth_router.STATE_COOKIE],
        get_settings().auth_secret,
    )
    assert cookie_payload is not None
    assert cookie_payload["state"] == query["state"][0]
    assert cookie_payload["intent"] == "login"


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
        lambda code, settings, redirect_uri=None: f"access-token-for-{code}",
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
        assert "eventsub=" not in cb_resp.headers["location"]
        assert auth_router.SESSION_COOKIE in cb_resp.cookies

        settings = get_settings()
        is_mock = settings.data_backend == "mock"
        dev_login = is_mock or settings.enable_dev_login
        me_resp = client.get("/api/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json() == {
            "authenticated": True,
            "user": {
                "user_id": "tw_987654",
                "user_login": "witch_streamer",
                "user_name": "WitchStreamer",
                "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/witch.png",
                "is_broadcaster": False,
                "collection_status": "active",
            },
            "is_admin": False,
            "twitch_configured": True,
            "mock_mode": is_mock,
            "dev_login_enabled": dev_login,
        }

        users_resp = client.get("/api/users")
        assert users_resp.status_code == 200
        users_by_id = {u["user_id"]: u for u in users_resp.json()["users"]}
        assert "tw_987654" in users_by_id
        assert users_by_id["tw_987654"]["is_broadcaster"] is False
        assert users_by_id["tw_987654"]["profile_image_url"] == (
            "https://static-cdn.jtvnw.net/jtv_user_pictures/witch.png"
        )

        logout_resp = client.post("/api/auth/logout")
        assert logout_resp.status_code == 200
        assert logout_resp.json() == {
            "authenticated": False,
            "user": None,
            "is_admin": False,
            "twitch_configured": True,
        }

        me_after = client.get("/api/auth/me")
        assert me_after.status_code == 200
        assert me_after.json() == {
            "authenticated": False,
            "user": None,
            "is_admin": False,
            "twitch_configured": True,
            "mock_mode": is_mock,
            "dev_login_enabled": dev_login,
        }
    finally:
        _cleanup_user("tw_987654")


def test_default_oauth_scopes_include_eventsub_scopes(monkeypatch):
    monkeypatch.delenv("TWITCH_LOGIN_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_BROADCASTER_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_OAUTH_SCOPES", raising=False)
    get_settings.cache_clear()

    assert get_settings().twitch_login_scopes == ""
    scopes = set(get_settings().twitch_broadcaster_scopes.split())
    assert {
        "user:read:chat",
        "user:bot",
        "channel:bot",
        "moderator:read:followers",
        "channel:read:subscriptions",
        "bits:read",
    }.issubset(scopes)


def test_dynamic_redirect_uri_from_forwarded_headers(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "railway_client")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "railway_secret")
    monkeypatch.delenv("TWITCH_REDIRECT_URI", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    get_settings.cache_clear()

    response = client.get(
        "/api/auth/twitch/login",
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "myapp.up.railway.app",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["redirect_uri"] == ["https://myapp.up.railway.app/api/auth/twitch/callback"]
    assert "Secure" in response.headers.get("set-cookie", "")


def test_authorize_broadcaster_requires_login_and_requests_eventsub_scopes(client, monkeypatch):
    _configure_twitch(monkeypatch)

    unauth_resp = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
    assert unauth_resp.status_code == 302
    assert unauth_resp.headers["location"] == "http://localhost:5173/?auth_error=login_required"

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: f"tok-{code}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_auth_3001",
            "login": "viewer_to_caster",
            "display_name": "ViewerToCaster",
            "broadcaster_type": "",
        },
    )

    try:
        login_resp = client.get("/api/auth/twitch/login", follow_redirects=False)
        login_state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]
        cb_resp = client.get(
            "/api/auth/twitch/callback",
            params={"code": "basic-code", "state": login_state},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302

        auth_bc_resp = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
        assert auth_bc_resp.status_code == 302

        parsed = urlparse(auth_bc_resp.headers["location"])
        assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == auth_router.TWITCH_AUTHORIZE_URL
        query = parse_qs(parsed.query)
        assert query["force_verify"] == ["true"]
        scopes = set(query["scope"][0].split())
        assert {
            "user:read:chat",
            "user:bot",
            "channel:bot",
            "moderator:read:followers",
            "channel:read:subscriptions",
            "bits:read",
        }.issubset(scopes)

        cookie_payload = auth_router.verify_token(
            auth_bc_resp.cookies[auth_router.STATE_COOKIE],
            get_settings().auth_secret,
        )
        assert cookie_payload is not None
        assert cookie_payload["intent"] == "broadcaster_authorize"
        assert cookie_payload["user_id"] == "tw_auth_3001"
        assert cookie_payload["state"] == query["state"][0]
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_auth_3001")


def test_callback_https_subscribes_eventsub_and_handles_409(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "railway_client")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "railway_secret")
    monkeypatch.delenv("TWITCH_REDIRECT_URI", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    monkeypatch.delenv("EVENTSUB_CALLBACK_URL", raising=False)
    monkeypatch.delenv("TWITCH_LOGIN_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_BROADCASTER_SCOPES", raising=False)
    monkeypatch.delenv("TWITCH_OAUTH_SCOPES", raising=False)
    get_settings.cache_clear()

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: f"token-{code}-{redirect_uri}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_es_1001",
            "login": "railway_caster",
            "display_name": "RailwayCaster",
            "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/rc.png",
            "broadcaster_type": "affiliate",
        },
    )

    posted_types: list[str] = []

    def fake_httpx_post(url, headers=None, data=None, json=None, timeout=10.0):
        req = httpx.Request("POST", url)
        if url == eventsub_service.TWITCH_TOKEN_URL:
            return httpx.Response(200, json={"access_token": "app-token-xyz", "expires_in": 3600}, request=req)
        assert url == eventsub_service.TWITCH_EVENTSUB_URL
        sub_type = json["type"]
        posted_types.append(sub_type)
        # Simulate 409 conflict on channel.follow and 202 accepted on the rest
        if sub_type == "channel.follow":
            return httpx.Response(409, json={"error": "Conflict"}, request=req)
        return httpx.Response(202, json={"data": [{"id": f"sub-{sub_type}"}]}, request=req)

    monkeypatch.setattr(eventsub_service.httpx, "post", fake_httpx_post)

    forwarded = {
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "myapp.up.railway.app",
    }

    try:
        # Step 1: basic login creates User-tier session without EventSub subscriptions
        login_resp = client.get("/api/auth/twitch/login", headers=forwarded, follow_redirects=False)
        assert login_resp.status_code == 302
        login_state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]
        login_state_cookie = login_resp.cookies[auth_router.STATE_COOKIE]

        basic_cb = client.get(
            "/api/auth/twitch/callback",
            params={"code": "code-basic", "state": login_state},
            headers=forwarded,
            cookies={auth_router.STATE_COOKIE: login_state_cookie},
            follow_redirects=False,
        )
        assert basic_cb.status_code == 302
        assert basic_cb.headers["location"] == "https://myapp.up.railway.app/?auth=success"
        assert posted_types == []
        session_cookie = basic_cb.cookies[auth_router.SESSION_COOKIE]

        # Step 2: authorize broadcaster triggers EventSub subscriptions on HTTPS callback
        auth_bc_resp = client.get(
            "/api/auth/twitch/authorize-broadcaster",
            headers=forwarded,
            cookies={auth_router.SESSION_COOKIE: session_cookie},
            follow_redirects=False,
        )
        assert auth_bc_resp.status_code == 302
        bc_state = parse_qs(urlparse(auth_bc_resp.headers["location"]).query)["state"][0]
        bc_state_cookie = auth_bc_resp.cookies[auth_router.STATE_COOKIE]

        cb_resp = client.get(
            "/api/auth/twitch/callback",
            params={"code": "code-https", "state": bc_state},
            headers=forwarded,
            cookies={auth_router.STATE_COOKIE: bc_state_cookie},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert (
            cb_resp.headers["location"]
            == "https://myapp.up.railway.app/?auth=broadcaster_authorized&eventsub=subscribed"
        )
        assert len(posted_types) == 9
        assert {"channel.follow", "stream.online", "stream.offline", "channel.update"}.issubset(posted_types)

        me_resp = client.get(
            "/api/auth/me",
            cookies={auth_router.SESSION_COOKIE: cb_resp.cookies[auth_router.SESSION_COOKIE]},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["authenticated"] is True
        assert me_resp.json()["user"]["is_broadcaster"] is True

        # Direct call verifies 409 is classified under already_subscribed without errors
        direct = eventsub_service.subscribe_broadcaster_eventsub(
            "tw_es_1001",
            "https://myapp.up.railway.app/api/webhooks/eventsub",
            get_settings(),
        )
        assert direct["status"] == "subscribed"
        assert direct["already_subscribed"] == ["channel.follow"]
        assert len(direct["subscribed"]) == 8
        assert direct["errors"] == []
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_es_1001")


def test_returning_broadcaster_preserves_status_on_basic_login(client, monkeypatch):
    _configure_twitch(monkeypatch)

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: f"tok-{code}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_ret_4001",
            "login": "returning_caster",
            "display_name": "ReturningCaster",
            "broadcaster_type": "partner",
        },
    )

    try:
        # Basic login -> User tier
        r1 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s1 = parse_qs(urlparse(r1.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "c1", "state": s1}, follow_redirects=False)
        assert client.get("/api/auth/me").json()["user"]["is_broadcaster"] is False

        # Authorize broadcaster -> Broadcaster tier
        r2 = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
        s2 = parse_qs(urlparse(r2.headers["location"]).query)["state"][0]
        cb2 = client.get("/api/auth/twitch/callback", params={"code": "c2", "state": s2}, follow_redirects=False)
        assert cb2.status_code == 302
        assert cb2.headers["location"] == "http://localhost:5173/?auth=broadcaster_authorized&eventsub=skipped_non_https"
        assert client.get("/api/auth/me").json()["user"]["is_broadcaster"] is True

        # Logout
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").json()["authenticated"] is False

        # Log back in via basic /api/auth/twitch/login -> preserves is_broadcaster = True
        r3 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s3 = parse_qs(urlparse(r3.headers["location"]).query)["state"][0]
        cb3 = client.get("/api/auth/twitch/callback", params={"code": "c3", "state": s3}, follow_redirects=False)
        assert cb3.status_code == 302
        assert cb3.headers["location"] == "http://localhost:5173/?auth=success"

        me_after = client.get("/api/auth/me").json()
        assert me_after["authenticated"] is True
        assert me_after["user"]["is_broadcaster"] is True
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_ret_4001")


def test_eventsub_sync_endpoint_requires_auth_and_returns_summary(client, monkeypatch):
    _configure_twitch(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://myapp.up.railway.app")
    get_settings.cache_clear()

    unauth = client.post("/api/auth/eventsub/sync")
    assert unauth.status_code == 401

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: "tok",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_sync_2002",
            "login": "sync_caster",
            "display_name": "SyncCaster",
            "broadcaster_type": "partner",
        },
    )
    monkeypatch.setattr(
        auth_router,
        "subscribe_broadcaster_eventsub",
        lambda broadcaster_id, callback_url, settings: {
            "status": "subscribed",
            "callback_url": callback_url,
            "subscribed": ["channel.chat.message", "channel.cheer"],
            "already_subscribed": ["channel.follow"],
            "errors": [],
        },
    )

    try:
        # Basic login -> User tier (is_broadcaster=False) -> 403 on EventSub sync
        login_resp = client.get("/api/auth/twitch/login", follow_redirects=False)
        state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]
        state_cookie = login_resp.cookies[auth_router.STATE_COOKIE]
        cb_resp = client.get(
            "/api/auth/twitch/callback",
            params={"code": "sync-code", "state": state},
            cookies={auth_router.STATE_COOKIE: state_cookie},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        user_session_cookie = cb_resp.cookies[auth_router.SESSION_COOKIE]

        forbidden_resp = client.post(
            "/api/auth/eventsub/sync",
            cookies={auth_router.SESSION_COOKIE: user_session_cookie},
        )
        assert forbidden_resp.status_code == 403

        # Upgrade to Broadcaster tier -> 200 on EventSub sync
        bc_resp = client.get(
            "/api/auth/twitch/authorize-broadcaster",
            cookies={auth_router.SESSION_COOKIE: user_session_cookie},
            follow_redirects=False,
        )
        bc_state = parse_qs(urlparse(bc_resp.headers["location"]).query)["state"][0]
        bc_state_cookie = bc_resp.cookies[auth_router.STATE_COOKIE]
        bc_cb = client.get(
            "/api/auth/twitch/callback",
            params={"code": "sync-bc-code", "state": bc_state},
            cookies={auth_router.STATE_COOKIE: bc_state_cookie},
            follow_redirects=False,
        )
        assert bc_cb.status_code == 302
        bc_session_cookie = bc_cb.cookies[auth_router.SESSION_COOKIE]

        sync_resp = client.post(
            "/api/auth/eventsub/sync",
            cookies={auth_router.SESSION_COOKIE: bc_session_cookie},
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json() == {
            "status": "subscribed",
            "callback_url": "https://myapp.up.railway.app/api/webhooks/eventsub",
            "subscribed": ["channel.chat.message", "channel.cheer"],
            "already_subscribed": ["channel.follow"],
            "errors": [],
        }
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_sync_2002")


def test_broadcaster_revoke_endpoint(client, monkeypatch):
    _configure_twitch(monkeypatch)

    assert client.post("/api/auth/broadcaster/revoke").status_code == 401

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: f"tok-{code}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_rev_5001",
            "login": "revoke_caster",
            "display_name": "RevokeCaster",
            "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/rev.png",
            "broadcaster_type": "affiliate",
        },
    )

    unsubscribed_ids: list[str] = []
    revoked_calls: list[tuple[str, dict[str, str]]] = []

    def fake_unsubscribe(broadcaster_id, settings):
        unsubscribed_ids.append(broadcaster_id)
        return {"status": "revoked", "removed": ["sub-1"], "errors": []}

    def fake_httpx_post(url, data=None, **kwargs):
        revoked_calls.append((url, dict(data or {})))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(auth_router, "unsubscribe_broadcaster_eventsub", fake_unsubscribe)
    monkeypatch.setattr(eventsub_service.httpx, "post", fake_httpx_post)

    try:
        # Login and authorize broadcaster
        r1 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s1 = parse_qs(urlparse(r1.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "c1", "state": s1}, follow_redirects=False)

        r2 = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
        s2 = parse_qs(urlparse(r2.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "c2", "state": s2}, follow_redirects=False)
        assert client.get("/api/auth/me").json()["user"]["is_broadcaster"] is True

        # Revoke broadcaster authorization
        revoke_resp = client.post("/api/auth/broadcaster/revoke")
        assert revoke_resp.status_code == 200
        assert unsubscribed_ids == ["tw_rev_5001"]
        assert revoked_calls == [
            (
                "https://id.twitch.tv/oauth2/revoke",
                {"client_id": "test_client_id", "token": "tok-c2"},
            )
        ]
        assert revoke_resp.json() == {
            "authenticated": True,
            "user": {
                "user_id": "tw_rev_5001",
                "user_login": "revoke_caster",
                "user_name": "RevokeCaster",
                "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/rev.png",
                "is_broadcaster": False,
                "collection_status": "active",
            },
            "is_admin": False,
            "twitch_configured": True,
            "twitch_connections_url": "https://www.twitch.tv/settings/connections",
        }

        me_after = client.get("/api/auth/me").json()
        assert me_after["authenticated"] is True
        assert me_after["user"]["is_broadcaster"] is False
        assert client.post("/api/auth/eventsub/sync").status_code == 403
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_rev_5001")


def test_webhook_hmac_verification_and_revocation(client, monkeypatch):
    monkeypatch.setenv("TWITCH_WEBHOOK_SECRET", "super-secret-hmac-key")
    get_settings.cache_clear()
    secret = get_settings().effective_webhook_secret

    def _sign(msg_id: str, ts: str, raw: bytes) -> str:
        digest = hmac.new(
            secret.encode("utf-8"),
            (msg_id + ts).encode("utf-8") + raw,
            hashlib.sha256,
        ).hexdigest()
        return f"sha256={digest}"

    verify_payload = json.dumps({"challenge": "challenge-abc-123"}).encode("utf-8")
    msg_id = "msg-verify-1"
    ts = "2026-11-29T12:00:00Z"

    # Valid signature passes
    ok_resp = client.post(
        "/api/webhooks/eventsub",
        content=verify_payload,
        headers={
            "Content-Type": "application/json",
            "Twitch-Eventsub-Message-Id": msg_id,
            "Twitch-Eventsub-Message-Timestamp": ts,
            "Twitch-Eventsub-Message-Signature": _sign(msg_id, ts, verify_payload),
            "Twitch-Eventsub-Message-Type": "webhook_callback_verification",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.text == "challenge-abc-123"

    # Tampered signature rejected with 403
    bad_resp = client.post(
        "/api/webhooks/eventsub",
        content=verify_payload,
        headers={
            "Content-Type": "application/json",
            "Twitch-Eventsub-Message-Id": msg_id,
            "Twitch-Eventsub-Message-Timestamp": ts,
            "Twitch-Eventsub-Message-Signature": "sha256=0000000000000000000000000000000000000000000000000000000000000000",
            "Twitch-Eventsub-Message-Type": "webhook_callback_verification",
        },
    )
    assert bad_resp.status_code == 403

    # Revocation message with valid signature accepted with 200
    rev_payload = json.dumps({"subscription": {"type": "channel.follow", "status": "authorization_revoked"}}).encode("utf-8")
    rev_id = "msg-revoke-1"
    rev_resp = client.post(
        "/api/webhooks/eventsub",
        content=rev_payload,
        headers={
            "Content-Type": "application/json",
            "Twitch-Eventsub-Message-Id": rev_id,
            "Twitch-Eventsub-Message-Timestamp": ts,
            "Twitch-Eventsub-Message-Signature": _sign(rev_id, ts, rev_payload),
            "Twitch-Eventsub-Message-Type": "revocation",
        },
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json() == {"status": "revoked"}


def test_unauthenticated_requests_rejected_with_401(client):
    assert client.get("/api/events").status_code == 401
    assert client.get("/api/collections").status_code == 401
    assert client.post("/api/collections", json={"event_id": "ev_msg_1"}).status_code == 401
    assert client.get("/api/keywords").status_code == 401
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/analytics/overview").status_code == 401
    assert client.get("/api/analytics/stream-timeline/st_101").status_code == 401
    assert client.get("/api/streams").status_code == 401
    assert client.get("/api/tags").status_code == 401
    assert client.post("/api/auth/revoke").status_code == 401


def test_guest_messages_public_read_only_and_rejects_viewer_spoofing(client):
    public_msgs = client.get("/api/messages")
    assert public_msgs.status_code == 200

    spoofed_msgs = client.get("/api/messages", params={"viewer_user_id": "u_viewer1"})
    assert spoofed_msgs.status_code == 403

    public_thread = client.get("/api/messages/ev_msg_1/thread")
    assert public_thread.status_code == 200

    spoofed_thread = client.get("/api/messages/ev_msg_1/thread", params={"viewer_user_id": "u_viewer1"})
    assert spoofed_thread.status_code == 403


def test_cross_user_isolation_for_viewer(client, login_as):
    login_as("u_viewer1")
    assert client.get("/api/events", params={"role": "viewer", "viewer_user_id": "u_viewer2"}).status_code == 403
    assert client.get("/api/events", params={"role": "viewer", "user_id": "u_viewer2"}).status_code == 403
    assert client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_pokimane"}).status_code == 403
    assert client.get("/api/collections", params={"user_id": "u_viewer2"}).status_code == 403
    assert client.get("/api/keywords", params={"user_id": "u_viewer2"}).status_code == 403
    assert client.get("/api/dashboard", params={"broadcaster_id": "u_pokimane"}).status_code == 403


def test_cross_broadcaster_isolation(client, login_as):
    login_as("u_shroud")
    shroud_streams = client.get("/api/streams", params={"broadcaster_id": "u_shroud"}).json()["items"]
    assert shroud_streams
    shroud_stream_id = shroud_streams[0]["stream_id"]

    login_as("u_pokimane")
    assert client.get("/api/dashboard", params={"broadcaster_id": "u_shroud"}).status_code == 403
    assert client.get("/api/analytics/overview", params={"broadcaster_id": "u_shroud"}).status_code == 403
    assert client.get("/api/streams", params={"broadcaster_id": "u_shroud"}).status_code == 403
    assert client.get("/api/events", params={"role": "broadcaster", "broadcaster_id": "u_shroud"}).status_code == 403
    assert client.get(f"/api/analytics/stream-timeline/{shroud_stream_id}").status_code == 403


def test_full_auth_revoke_revokes_both_tokens_unsubscribes_and_clears_session(client, monkeypatch):
    _configure_twitch(monkeypatch)

    monkeypatch.setattr(
        auth_router,
        "exchange_twitch_code",
        lambda code, settings, redirect_uri=None: f"oauth-tok-{code}",
    )
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_rev_all_6001",
            "login": "full_revoke_caster",
            "display_name": "FullRevokeCaster",
            "profile_image_url": "https://static-cdn.jtvnw.net/jtv_user_pictures/fullrev.png",
            "broadcaster_type": "partner",
        },
    )

    unsubscribed_ids: list[str] = []
    revoked_calls: list[tuple[str, dict[str, str]]] = []

    def fake_unsubscribe(broadcaster_id, settings):
        unsubscribed_ids.append(broadcaster_id)
        return {"status": "revoked", "removed": ["sub-1"], "errors": []}

    def fake_httpx_post(url, data=None, **kwargs):
        revoked_calls.append((url, dict(data or {})))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(auth_router, "unsubscribe_broadcaster_eventsub", fake_unsubscribe)
    monkeypatch.setattr(eventsub_service.httpx, "post", fake_httpx_post)

    try:
        # 1. Basic login stores login_token
        r1 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s1 = parse_qs(urlparse(r1.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "login1", "state": s1}, follow_redirects=False)

        # 2. Authorize broadcaster stores broadcaster_token and forces verification prompt
        r2 = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
        q2 = parse_qs(urlparse(r2.headers["location"]).query)
        assert q2["force_verify"] == ["true"]
        s2 = q2["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "bc2", "state": s2}, follow_redirects=False)
        assert client.get("/api/auth/me").json()["user"]["is_broadcaster"] is True

        # 3. Full revoke revokes BOTH tokens, unsubscribes EventSub, resets is_broadcaster, deletes cookie
        revoke_resp = client.post("/api/auth/revoke")
        assert revoke_resp.status_code == 200
        assert revoke_resp.json() == {
            "authenticated": False,
            "user": None,
            "is_admin": False,
            "twitch_configured": True,
            "twitch_connections_url": "https://www.twitch.tv/settings/connections",
        }
        assert unsubscribed_ids == ["tw_rev_all_6001"]
        revoked_urls = [url for url, _ in revoked_calls]
        revoked_tokens = {data["token"] for _, data in revoked_calls}
        assert revoked_urls == [
            "https://id.twitch.tv/oauth2/revoke",
            "https://id.twitch.tv/oauth2/revoke",
        ]
        assert revoked_tokens == {"oauth-tok-login1", "oauth-tok-bc2"}
        assert all(data["client_id"] == "test_client_id" for _, data in revoked_calls)

        # 4. Session is cleared and user's is_broadcaster is now False
        me_after = client.get("/api/auth/me")
        assert me_after.status_code == 200
        assert me_after.json()["authenticated"] is False
        assert me_after.json()["user"] is None

        users_by_id = {u["user_id"]: u for u in client.get("/api/users").json()["users"]}
        assert users_by_id["tw_rev_all_6001"]["is_broadcaster"] is False
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_rev_all_6001")


def test_broadcaster_authorize_persists_encrypted_tokens_and_reports_missing_scopes(client, monkeypatch):
    from app.deps import get_repo
    from app.services.twitch_tokens import decrypt_token

    _configure_twitch(monkeypatch)
    default_scopes = get_settings().twitch_broadcaster_scopes.split()

    def _fake_exchange(code, settings, redirect_uri=None):
        if code == "bc-code":
            return {
                "access_token": "bc-access-secret",
                "refresh_token": "bc-refresh-secret",
                "expires_in": 14400,
                "scope": default_scopes,
            }
        return {
            "access_token": f"login-access-{code}",
            "refresh_token": f"login-refresh-{code}",
            "expires_in": 14400,
            "scope": [],
        }

    monkeypatch.setattr(auth_router, "exchange_twitch_code", _fake_exchange)
    monkeypatch.setattr(
        auth_router,
        "fetch_twitch_user",
        lambda access_token, settings: {
            "id": "tw_tok_7001",
            "login": "token_caster",
            "display_name": "TokenCaster",
            "broadcaster_type": "partner",
        },
    )

    revoked_tokens: list[str] = []
    monkeypatch.setattr(
        auth_router,
        "unsubscribe_broadcaster_eventsub",
        lambda broadcaster_id, settings: {"status": "revoked", "removed": [], "errors": []},
    )
    monkeypatch.setattr(
        auth_router,
        "revoke_twitch_token",
        lambda token, settings: revoked_tokens.append(token) or True,
    )

    try:
        # 1. Basic login does NOT persist a broadcaster_oauth_token row
        r1 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s1 = parse_qs(urlparse(r1.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "login-1", "state": s1}, follow_redirects=False)
        assert get_repo().get_broadcaster_token("tw_tok_7001") is None
        assert "missing_broadcaster_scopes" not in client.get("/api/auth/me").json()

        # 2. Broadcaster authorize persists encrypted access + refresh tokens and granted scopes
        r2 = client.get("/api/auth/twitch/authorize-broadcaster", follow_redirects=False)
        s2 = parse_qs(urlparse(r2.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "bc-code", "state": s2}, follow_redirects=False)

        stored = get_repo().get_broadcaster_token("tw_tok_7001")
        assert stored is not None
        assert stored["status"] == "active"
        assert stored["access_token_enc"] != "bc-access-secret"
        assert stored["refresh_token_enc"] != "bc-refresh-secret"
        assert decrypt_token(stored["access_token_enc"], get_settings()) == "bc-access-secret"
        assert decrypt_token(stored["refresh_token_enc"], get_settings()) == "bc-refresh-secret"
        assert set(stored["granted_scopes"]) == set(default_scopes)

        # 3. /api/auth/me reports empty missing_broadcaster_scopes when all scopes match
        me_ok = client.get("/api/auth/me").json()
        assert me_ok["missing_broadcaster_scopes"] == []

        # 4. Adding a future scope surfaces it in missing_broadcaster_scopes
        monkeypatch.setenv(
            "TWITCH_BROADCASTER_SCOPES",
            " ".join(default_scopes + ["channel:read:redemptions"]),
        )
        get_settings.cache_clear()
        me_missing = client.get("/api/auth/me").json()
        assert me_missing["missing_broadcaster_scopes"] == ["channel:read:redemptions"]

        # 5. Logout & basic re-login (cookie has no broadcaster_token), then broadcaster/revoke
        #    falls back to revoking the decrypted DB token and deletes the DB row
        client.post("/api/auth/logout")
        r3 = client.get("/api/auth/twitch/login", follow_redirects=False)
        s3 = parse_qs(urlparse(r3.headers["location"]).query)["state"][0]
        client.get("/api/auth/twitch/callback", params={"code": "login-2", "state": s3}, follow_redirects=False)

        rev = client.post("/api/auth/broadcaster/revoke")
        assert rev.status_code == 200
        assert "bc-access-secret" in revoked_tokens
        assert get_repo().get_broadcaster_token("tw_tok_7001") is None
    finally:
        client.post("/api/auth/logout")
        _cleanup_user("tw_tok_7001")

