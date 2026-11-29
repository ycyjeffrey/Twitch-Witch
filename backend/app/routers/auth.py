"""Twitch OAuth 2.0 login and signed HttpOnly cookie session endpoints."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from ..config import Settings, get_settings
from ..deps import Repo
from ..repositories.base import RepositoryError
from ..schemas import AuthStatus

TWITCH_AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize"
TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_USERS_URL = "https://api.twitch.tv/helix/users"

SESSION_COOKIE = "tw_session"
STATE_COOKIE = "tw_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600
STATE_TTL_SECONDS = 600

router = APIRouter(prefix="/auth", tags=["auth"])


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def sign_token(payload: dict[str, Any], secret: str) -> str:
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}"


def verify_token(token: str | None, secret: str) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    body, sig = parts
    expected = _b64url_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp <= time.time():
        return None
    return payload


def exchange_twitch_code(code: str, settings: Settings) -> str:
    response = httpx.post(
        TWITCH_TOKEN_URL,
        data={
            "client_id": settings.twitch_client_id,
            "client_secret": settings.twitch_client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": settings.twitch_redirect_uri,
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
    return str(access_token)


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


@router.get("/me", response_model=AuthStatus)
def auth_me(request: Request, repo: Repo):
    settings = get_settings()
    token_data = verify_token(request.cookies.get(SESSION_COOKIE), settings.auth_secret)
    if token_data and token_data.get("user_id"):
        user = repo.get_user(str(token_data["user_id"]))
        if user:
            return {
                "authenticated": True,
                "user": user,
                "twitch_configured": settings.twitch_configured,
            }
    return {
        "authenticated": False,
        "user": None,
        "twitch_configured": settings.twitch_configured,
    }


@router.get("/twitch/login")
def twitch_login():
    settings = get_settings()
    frontend_url = settings.frontend_url.rstrip("/")
    if not settings.twitch_configured:
        return RedirectResponse(f"{frontend_url}/?auth_error=twitch_not_configured", status_code=302)

    state_nonce = secrets.token_urlsafe(24)
    state_cookie_val = sign_token(
        {"state": state_nonce, "exp": int(time.time()) + STATE_TTL_SECONDS},
        settings.auth_secret,
    )
    params = {
        "response_type": "code",
        "client_id": settings.twitch_client_id,
        "redirect_uri": settings.twitch_redirect_uri,
        "state": state_nonce,
    }
    if settings.twitch_oauth_scopes.strip():
        params["scope"] = settings.twitch_oauth_scopes.strip()

    response = RedirectResponse(f"{TWITCH_AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(
        STATE_COOKIE,
        state_cookie_val,
        httponly=True,
        samesite="lax",
        max_age=STATE_TTL_SECONDS,
        path="/",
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
    frontend_url = settings.frontend_url.rstrip("/")

    def _error_redirect(reason: str) -> RedirectResponse:
        resp = RedirectResponse(f"{frontend_url}/?auth_error={quote(reason, safe='')}", status_code=302)
        resp.delete_cookie(STATE_COOKIE, path="/")
        return resp

    if error:
        return _error_redirect(error_description or error)
    if not settings.twitch_configured:
        return _error_redirect("twitch_not_configured")

    cookie_data = verify_token(request.cookies.get(STATE_COOKIE), settings.auth_secret)
    expected_state = cookie_data.get("state") if cookie_data else None
    if not code or not state or not isinstance(expected_state, str) or not hmac.compare_digest(expected_state, state):
        return _error_redirect("invalid_state")

    try:
        access_token = exchange_twitch_code(code, settings)
        tw = fetch_twitch_user(access_token, settings)
    except (RepositoryError, httpx.HTTPError):
        return _error_redirect("twitch_oauth_failed")

    user = repo.upsert_twitch_user(
        user_id=str(tw["id"]),
        login=tw["login"],
        display_name=tw.get("display_name") or tw["login"],
        profile_image_url=tw.get("profile_image_url") or None,
        broadcaster_type=tw.get("broadcaster_type") or "",
    )
    session_val = sign_token(
        {"user_id": user["user_id"], "exp": int(time.time()) + SESSION_TTL_SECONDS},
        settings.auth_secret,
    )
    response = RedirectResponse(f"{frontend_url}/?auth=success", status_code=302)
    response.set_cookie(
        SESSION_COOKIE,
        session_val,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_SECONDS,
        path="/",
    )
    response.delete_cookie(STATE_COOKIE, path="/")
    return response


@router.post("/logout", response_model=AuthStatus)
def logout(response: Response):
    settings = get_settings()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {
        "authenticated": False,
        "user": None,
        "twitch_configured": settings.twitch_configured,
    }
