"""Twitch OAuth 2.0 login and signed HttpOnly cookie session endpoints."""

import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from ..config import DEFAULT_FRONTEND_URL, DEFAULT_TWITCH_REDIRECT_URI, Settings, get_settings
from ..deps import (
    SESSION_COOKIE,
    CurrentBroadcaster,
    CurrentUser,
    OptionalUser,
    Repo,
    is_admin_user,
    sign_token,
    verify_token,
)
from ..repositories.base import RepositoryError
from ..schemas import AuthStatus, EventSubSyncResult
from ..services.eventsub import (
    revoke_twitch_token,
    subscribe_broadcaster_eventsub,
    unsubscribe_broadcaster_eventsub,
)
from ..services.twitch_tokens import (
    TokenDecryptionError,
    compute_missing_scopes,
    decrypt_token,
    encrypt_token,
    normalize_scopes,
)

TWITCH_AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize"
TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_USERS_URL = "https://api.twitch.tv/helix/users"
TWITCH_CONNECTIONS_URL = "https://www.twitch.tv/settings/connections"

STATE_COOKIE = "tw_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600
STATE_TTL_SECONDS = 600

router = APIRouter(prefix="/auth", tags=["auth"])


def resolve_public_base_url(request: Request, settings: Settings) -> str:
    if settings.public_base_url:
        return settings.public_base_url.rstrip("/")

    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    forwarded_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    if forwarded_host:
        proto = forwarded_proto or request.url.scheme or "https"
        return f"{proto}://{forwarded_host}".rstrip("/")

    host = request.headers.get("host", "").strip()
    if host:
        proto = forwarded_proto or request.url.scheme or "http"
        return f"{proto}://{host}".rstrip("/")

    return str(request.base_url).rstrip("/")


def resolve_redirect_uri(request: Request, settings: Settings) -> str:
    if settings.twitch_redirect_uri:
        return settings.twitch_redirect_uri
    base_url = resolve_public_base_url(request, settings)
    if base_url:
        return f"{base_url}/api/auth/twitch/callback"
    return DEFAULT_TWITCH_REDIRECT_URI


def resolve_frontend_url(request: Request, settings: Settings) -> str:
    if settings.frontend_url:
        return settings.frontend_url.rstrip("/")
    if (
        settings.public_base_url
        or request.headers.get("x-forwarded-host")
        or request.url.scheme == "https"
    ):
        return resolve_public_base_url(request, settings)
    return DEFAULT_FRONTEND_URL


def cookie_options(request: Request, settings: Settings, frontend_url: str) -> dict[str, Any]:
    public_base = resolve_public_base_url(request, settings)
    is_https = public_base.startswith("https://") or frontend_url.startswith("https://")
    pub_parsed = urlparse(public_base)
    fe_parsed = urlparse(frontend_url)
    cross_origin = (pub_parsed.scheme.lower(), pub_parsed.netloc.lower()) != (
        fe_parsed.scheme.lower(),
        fe_parsed.netloc.lower(),
    )
    if is_https and cross_origin:
        return {"secure": True, "samesite": "none"}
    if is_https:
        return {"secure": True, "samesite": "lax"}
    return {"secure": False, "samesite": "lax"}


def exchange_twitch_code(
    code: str, settings: Settings, redirect_uri: str | None = None
) -> dict[str, Any]:
    effective_redirect_uri = redirect_uri or settings.twitch_redirect_uri or DEFAULT_TWITCH_REDIRECT_URI
    response = httpx.post(
        TWITCH_TOKEN_URL,
        data={
            "client_id": settings.twitch_client_id,
            "client_secret": settings.twitch_client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": effective_redirect_uri,
        },
        timeout=10.0,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise RepositoryError(502, "Failed to exchange Twitch OAuth authorization code")
    try:
        data = response.json()
    except ValueError as exc:
        raise RepositoryError(502, "Invalid token response from Twitch") from exc
    access_token = data.get("access_token") if isinstance(data, dict) else None
    if not access_token:
        raise RepositoryError(502, "Missing access_token in Twitch response")
    refresh_token = data.get("refresh_token")
    try:
        expires_in = max(60, int(data.get("expires_in", 14400)))
    except (TypeError, ValueError):
        expires_in = 14400
    return {
        "access_token": str(access_token),
        "refresh_token": str(refresh_token) if isinstance(refresh_token, str) and refresh_token else "",
        "expires_in": expires_in,
        "scope": normalize_scopes(data.get("scope")),
    }


def fetch_twitch_user(access_token: str, settings: Settings) -> dict[str, Any]:
    response = httpx.get(
        TWITCH_USERS_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Client-Id": settings.twitch_client_id,
        },
        timeout=10.0,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise RepositoryError(502, "Failed to fetch Twitch user profile")
    try:
        payload = response.json()
    except ValueError as exc:
        raise RepositoryError(502, "Invalid user response from Twitch") from exc
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        raise RepositoryError(502, "Empty user profile returned from Twitch")
    return items[0]


@router.get("/me", response_model=AuthStatus, response_model_exclude_unset=True)
def auth_me(user: OptionalUser, repo: Repo):
    settings = get_settings()
    mock_mode = settings.data_backend == "mock"
    dev_login_enabled = mock_mode or settings.enable_dev_login
    if user:
        payload: dict[str, Any] = {
            "authenticated": True,
            "user": user,
            "is_admin": is_admin_user(user, settings),
            "twitch_configured": settings.twitch_configured,
            "mock_mode": mock_mode,
            "dev_login_enabled": dev_login_enabled,
        }
        if user.get("is_broadcaster"):
            token_record = repo.get_broadcaster_token(user["user_id"])
            if token_record and token_record.get("status") == "active":
                payload["missing_broadcaster_scopes"] = compute_missing_scopes(
                    token_record.get("granted_scopes"),
                    settings.twitch_broadcaster_scopes,
                )
            else:
                payload["missing_broadcaster_scopes"] = normalize_scopes(
                    settings.twitch_broadcaster_scopes
                )
        return payload
    return {
        "authenticated": False,
        "user": None,
        "is_admin": False,
        "twitch_configured": settings.twitch_configured,
        "mock_mode": mock_mode,
        "dev_login_enabled": dev_login_enabled,
    }


@router.post("/mock/login", response_model=AuthStatus, response_model_exclude_unset=True)
def mock_login(request: Request, response: Response, repo: Repo):
    settings = get_settings()
    mock_mode = settings.data_backend == "mock"
    dev_login_enabled = mock_mode or settings.enable_dev_login
    if not dev_login_enabled:
        raise RepositoryError(404, "Not Found")
    user = repo.get_user("u_shroud")
    if user is None:
        raise RepositoryError(404, "Seeded demo user u_shroud not found; run db/seed.py first")
    if not user.get("is_broadcaster"):
        user = repo.set_broadcaster_status("u_shroud", True)
    session_payload: dict[str, Any] = {
        "user_id": user["user_id"],
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    frontend_url = resolve_frontend_url(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    response.set_cookie(
        SESSION_COOKIE,
        sign_token(session_payload, settings.auth_secret),
        httponly=True,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        **c_opts,
    )
    return {
        "authenticated": True,
        "user": user,
        "is_admin": True,
        "twitch_configured": settings.twitch_configured,
        "mock_mode": mock_mode,
        "dev_login_enabled": True,
        "missing_broadcaster_scopes": [],
    }


@router.get("/twitch/login")
def twitch_login(request: Request, force_verify: bool = False):
    settings = get_settings()
    frontend_url = resolve_frontend_url(request, settings)
    if not settings.twitch_configured:
        return RedirectResponse(f"{frontend_url}/?auth_error=twitch_not_configured", status_code=302)

    redirect_uri = resolve_redirect_uri(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    state_nonce = secrets.token_urlsafe(24)
    state_cookie_val = sign_token(
        {"state": state_nonce, "intent": "login", "exp": int(time.time()) + STATE_TTL_SECONDS},
        settings.auth_secret,
    )
    params = {
        "response_type": "code",
        "client_id": settings.twitch_client_id,
        "redirect_uri": redirect_uri,
        "state": state_nonce,
    }
    if settings.twitch_login_scopes.strip():
        params["scope"] = settings.twitch_login_scopes.strip()
    if force_verify:
        params["force_verify"] = "true"

    response = RedirectResponse(f"{TWITCH_AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(
        STATE_COOKIE,
        state_cookie_val,
        httponly=True,
        max_age=STATE_TTL_SECONDS,
        path="/",
        **c_opts,
    )
    return response


@router.get("/twitch/authorize-broadcaster")
def twitch_authorize_broadcaster(request: Request, user: OptionalUser):
    settings = get_settings()
    frontend_url = resolve_frontend_url(request, settings)

    if not user:
        return RedirectResponse(f"{frontend_url}/?auth_error=login_required", status_code=302)

    if not settings.twitch_configured:
        return RedirectResponse(f"{frontend_url}/?auth_error=twitch_not_configured", status_code=302)

    redirect_uri = resolve_redirect_uri(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    state_nonce = secrets.token_urlsafe(24)
    state_cookie_val = sign_token(
        {
            "state": state_nonce,
            "intent": "broadcaster_authorize",
            "user_id": user["user_id"],
            "exp": int(time.time()) + STATE_TTL_SECONDS,
        },
        settings.auth_secret,
    )
    params = {
        "response_type": "code",
        "client_id": settings.twitch_client_id,
        "redirect_uri": redirect_uri,
        "state": state_nonce,
        "force_verify": "true",
    }
    if settings.twitch_broadcaster_scopes.strip():
        params["scope"] = settings.twitch_broadcaster_scopes.strip()

    response = RedirectResponse(f"{TWITCH_AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(
        STATE_COOKIE,
        state_cookie_val,
        httponly=True,
        max_age=STATE_TTL_SECONDS,
        path="/",
        **c_opts,
    )
    return response


@router.get("/twitch/callback")
def twitch_callback(
    request: Request,
    repo: Repo,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
):
    settings = get_settings()
    frontend_url = resolve_frontend_url(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)

    def _error_redirect(reason: str) -> RedirectResponse:
        resp = RedirectResponse(f"{frontend_url}/?auth_error={quote(reason, safe='')}", status_code=302)
        resp.delete_cookie(STATE_COOKIE, path="/", **c_opts)
        return resp

    if error:
        return _error_redirect(error_description or error)
    if not settings.twitch_configured:
        return _error_redirect("twitch_not_configured")

    cookie_data = verify_token(request.cookies.get(STATE_COOKIE), settings.auth_secret)
    expected_state = cookie_data.get("state") if cookie_data else None
    if not code or not state or not isinstance(expected_state, str) or not hmac.compare_digest(expected_state, state):
        return _error_redirect("invalid_state")

    intent = cookie_data.get("intent") or "login"
    existing_session = verify_token(request.cookies.get(SESSION_COOKIE), settings.auth_secret)

    redirect_uri = resolve_redirect_uri(request, settings)
    try:
        raw_token = exchange_twitch_code(code, settings, redirect_uri)
        if isinstance(raw_token, str):
            token_payload = {
                "access_token": raw_token,
                "refresh_token": "",
                "expires_in": 14400,
                "scope": [],
            }
        else:
            token_payload = raw_token
        access_token = token_payload["access_token"]
        tw = fetch_twitch_user(access_token, settings)
    except (RepositoryError, httpx.HTTPError):
        return _error_redirect("twitch_oauth_failed")

    if intent == "broadcaster_authorize":
        user = repo.upsert_twitch_user(
            user_id=str(tw["id"]),
            login=tw["login"],
            display_name=tw.get("display_name") or tw["login"],
            profile_image_url=tw.get("profile_image_url") or None,
            broadcaster_type=tw.get("broadcaster_type") or "",
            is_broadcaster=True,
        )

        refresh_token = token_payload.get("refresh_token") or ""
        if refresh_token:
            expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=int(token_payload.get("expires_in", 14400))
            )
            granted_scopes = normalize_scopes(token_payload.get("scope")) or normalize_scopes(
                settings.twitch_broadcaster_scopes
            )
            repo.upsert_broadcaster_token(
                broadcaster_id=user["user_id"],
                access_token_enc=encrypt_token(access_token, settings),
                refresh_token_enc=encrypt_token(refresh_token, settings),
                granted_scopes=granted_scopes,
                expires_at=expires_at,
                status="active",
            )

        eventsub_callback_url = (
            settings.eventsub_callback_url
            or f"{resolve_public_base_url(request, settings)}/api/webhooks/eventsub"
        )
        try:
            es_result = subscribe_broadcaster_eventsub(user["user_id"], eventsub_callback_url, settings)
        except Exception:
            es_result = {
                "status": "failed",
                "callback_url": eventsub_callback_url,
                "subscribed": [],
                "already_subscribed": [],
                "errors": ["unexpected_error"],
            }

        redirect_target = (
            f"{frontend_url}/?auth=broadcaster_authorized&eventsub={quote(es_result['status'], safe='')}"
        )
    else:
        user = repo.upsert_twitch_user(
            user_id=str(tw["id"]),
            login=tw["login"],
            display_name=tw.get("display_name") or tw["login"],
            profile_image_url=tw.get("profile_image_url") or None,
            broadcaster_type=tw.get("broadcaster_type") or "",
            is_broadcaster=None,
        )
        redirect_target = f"{frontend_url}/?auth=success"

    session_payload: dict[str, Any] = {
        "user_id": user["user_id"],
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    if existing_session and str(existing_session.get("user_id")) == user["user_id"]:
        for key in ("login_token", "broadcaster_token"):
            val = existing_session.get(key)
            if isinstance(val, str) and val:
                session_payload[key] = val

    if intent == "broadcaster_authorize":
        session_payload["broadcaster_token"] = access_token
    else:
        session_payload["login_token"] = access_token

    session_val = sign_token(session_payload, settings.auth_secret)
    response = RedirectResponse(redirect_target, status_code=302)
    response.set_cookie(
        SESSION_COOKIE,
        session_val,
        httponly=True,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        **c_opts,
    )
    response.delete_cookie(STATE_COOKIE, path="/", **c_opts)
    return response


@router.post("/broadcaster/revoke", response_model=AuthStatus, response_model_exclude_unset=True)
def broadcaster_revoke(request: Request, response: Response, repo: Repo, user: CurrentUser):
    settings = get_settings()
    token_data = verify_token(request.cookies.get(SESSION_COOKIE), settings.auth_secret) or {}
    seen_tokens: set[str] = set()
    broadcaster_token = token_data.get("broadcaster_token")
    if isinstance(broadcaster_token, str) and broadcaster_token:
        seen_tokens.add(broadcaster_token)
        try:
            revoke_twitch_token(broadcaster_token, settings)
        except Exception:
            pass

    stored_token = repo.get_broadcaster_token(user["user_id"])
    if stored_token:
        try:
            db_access = decrypt_token(stored_token["access_token_enc"], settings)
        except TokenDecryptionError:
            db_access = None
        if db_access and db_access not in seen_tokens:
            seen_tokens.add(db_access)
            try:
                revoke_twitch_token(db_access, settings)
            except Exception:
                pass
        repo.delete_broadcaster_token(user["user_id"])

    try:
        unsubscribe_broadcaster_eventsub(user["user_id"], settings)
    except Exception:
        pass

    updated = repo.set_broadcaster_status(user["user_id"], False)

    new_payload: dict[str, Any] = {
        "user_id": user["user_id"],
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    login_token = token_data.get("login_token")
    if isinstance(login_token, str) and login_token:
        new_payload["login_token"] = login_token

    frontend_url = resolve_frontend_url(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    response.set_cookie(
        SESSION_COOKIE,
        sign_token(new_payload, settings.auth_secret),
        httponly=True,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        **c_opts,
    )
    return {
        "authenticated": True,
        "user": updated,
        "is_admin": is_admin_user(updated, settings),
        "twitch_configured": settings.twitch_configured,
        "twitch_connections_url": TWITCH_CONNECTIONS_URL,
    }


@router.post("/revoke", response_model=AuthStatus, response_model_exclude_unset=True)
def auth_revoke(request: Request, response: Response, repo: Repo, user: CurrentUser):
    settings = get_settings()
    token_data = verify_token(request.cookies.get(SESSION_COOKIE), settings.auth_secret) or {}
    seen_tokens: set[str] = set()
    for key in ("broadcaster_token", "login_token"):
        token = token_data.get(key)
        if isinstance(token, str) and token and token not in seen_tokens:
            seen_tokens.add(token)
            try:
                revoke_twitch_token(token, settings)
            except Exception:
                pass

    stored_token = repo.get_broadcaster_token(user["user_id"])
    if stored_token:
        try:
            db_access = decrypt_token(stored_token["access_token_enc"], settings)
        except TokenDecryptionError:
            db_access = None
        if db_access and db_access not in seen_tokens:
            seen_tokens.add(db_access)
            try:
                revoke_twitch_token(db_access, settings)
            except Exception:
                pass
        repo.delete_broadcaster_token(user["user_id"])

    if user.get("is_broadcaster"):
        try:
            unsubscribe_broadcaster_eventsub(user["user_id"], settings)
        except Exception:
            pass
        repo.set_broadcaster_status(user["user_id"], False)

    frontend_url = resolve_frontend_url(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    response.delete_cookie(SESSION_COOKIE, path="/", **c_opts)
    return {
        "authenticated": False,
        "user": None,
        "is_admin": False,
        "twitch_configured": settings.twitch_configured,
        "twitch_connections_url": TWITCH_CONNECTIONS_URL,
    }


@router.post("/eventsub/sync", response_model=EventSubSyncResult)
def eventsub_sync(request: Request, user: CurrentBroadcaster):
    settings = get_settings()
    callback_url = (
        settings.eventsub_callback_url
        or f"{resolve_public_base_url(request, settings)}/api/webhooks/eventsub"
    )
    return subscribe_broadcaster_eventsub(user["user_id"], callback_url, settings)


@router.post("/logout", response_model=AuthStatus, response_model_exclude_unset=True)
def logout(request: Request, response: Response):
    settings = get_settings()
    frontend_url = resolve_frontend_url(request, settings)
    c_opts = cookie_options(request, settings, frontend_url)
    response.delete_cookie(SESSION_COOKIE, path="/", **c_opts)
    return {
        "authenticated": False,
        "user": None,
        "is_admin": False,
        "twitch_configured": settings.twitch_configured,
    }
