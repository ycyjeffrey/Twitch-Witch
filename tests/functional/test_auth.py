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
        assert cb_resp.headers["location"] == "http://localhost:5173/?auth=success&eventsub=skipped_non_https"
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


def test_default_oauth_scopes_include_eventsub_scopes(monkeypatch):
    monkeypatch.delenv("TWITCH_OAUTH_SCOPES", raising=False)
    get_settings.cache_clear()

    scopes = set(get_settings().twitch_oauth_scopes.split())
    assert {
        "user:read:chat",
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


def test_callback_https_subscribes_eventsub_and_handles_409(client, monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "railway_client")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "railway_secret")
    monkeypatch.delenv("TWITCH_REDIRECT_URI", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("FRONTEND_URL", raising=False)
    monkeypatch.delenv("EVENTSUB_CALLBACK_URL", raising=False)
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
        login_resp = client.get("/api/auth/twitch/login", headers=forwarded, follow_redirects=False)
        assert login_resp.status_code == 302
        state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]
        state_cookie = login_resp.cookies[auth_router.STATE_COOKIE]

        cb_resp = client.get(
            "/api/auth/twitch/callback",
            params={"code": "code-https", "state": state},
            headers=forwarded,
            cookies={auth_router.STATE_COOKIE: state_cookie},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert cb_resp.headers["location"] == "https://myapp.up.railway.app/?auth=success&eventsub=subscribed"
        assert len(posted_types) == 6
        assert "channel.follow" in posted_types

        # Direct call verifies 409 is classified under already_subscribed without errors
        direct = eventsub_service.subscribe_broadcaster_eventsub(
            "tw_es_1001",
            "https://myapp.up.railway.app/api/webhooks/eventsub",
            get_settings(),
        )
        assert direct["status"] == "subscribed"
        assert direct["already_subscribed"] == ["channel.follow"]
        assert len(direct["subscribed"]) == 5
        assert direct["errors"] == []
    finally:
        client.post("/api/auth/logout")
        if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
            from app.db import get_pg_pool
            with get_pg_pool().connection() as conn:
                conn.execute("DELETE FROM users WHERE user_id = %s", ("tw_es_1001",))
                conn.commit()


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
        session_cookie = cb_resp.cookies[auth_router.SESSION_COOKIE]

        sync_resp = client.post(
            "/api/auth/eventsub/sync",
            cookies={auth_router.SESSION_COOKIE: session_cookie},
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
        if os.getenv("DATA_BACKEND", "database").strip().lower() != "mock":
            from app.db import get_pg_pool
            with get_pg_pool().connection() as conn:
                conn.execute("DELETE FROM users WHERE user_id = %s", ("tw_sync_2002",))
                conn.commit()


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
