"""Twitch EventSub webhook subscription management."""

import time
from collections.abc import Callable
from typing import Any

import httpx

from ..config import Settings

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_REVOKE_URL = "https://id.twitch.tv/oauth2/revoke"
TWITCH_EVENTSUB_URL = "https://api.twitch.tv/helix/eventsub/subscriptions"
TWITCH_CHANNELS_URL = "https://api.twitch.tv/helix/channels"

EVENTSUB_SUBSCRIPTIONS: tuple[tuple[str, str, Callable[[str], dict[str, str]]], ...] = (
    ("channel.chat.message", "1", lambda bc_id: {"broadcaster_user_id": bc_id, "user_id": bc_id}),
    ("channel.follow", "2", lambda bc_id: {"broadcaster_user_id": bc_id, "moderator_user_id": bc_id}),
    ("channel.subscribe", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("channel.subscription.end", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("channel.subscription.gift", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("channel.cheer", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("stream.online", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("stream.offline", "1", lambda bc_id: {"broadcaster_user_id": bc_id}),
    ("channel.update", "2", lambda bc_id: {"broadcaster_user_id": bc_id}),
)

_app_token_cache: dict[tuple[str, str], tuple[str, float]] = {}


def get_app_access_token(settings: Settings) -> str:
    key = (settings.twitch_client_id, settings.twitch_client_secret)
    cached = _app_token_cache.get(key)
    now = time.monotonic()
    if cached and cached[1] > now:
        return cached[0]

    response = httpx.post(
        TWITCH_TOKEN_URL,
        data={
            "client_id": settings.twitch_client_id,
            "client_secret": settings.twitch_client_secret,
            "grant_type": "client_credentials",
        },
        timeout=10.0,
    )
    if response.status_code < 200 or response.status_code >= 300:
        raise RuntimeError(f"Failed to fetch Twitch app token: HTTP {response.status_code}")

    data = response.json()
    access_token = data.get("access_token") if isinstance(data, dict) else None
    if not access_token:
        raise RuntimeError("Missing access_token in Twitch client_credentials response")

    expires_in = data.get("expires_in", 3600)
    try:
        ttl = max(0.0, float(expires_in) - 60.0)
    except (TypeError, ValueError):
        ttl = 3540.0

    token_str = str(access_token)
    _app_token_cache[key] = (token_str, now + ttl)
    return token_str


def subscribe_broadcaster_eventsub(
    broadcaster_id: str,
    callback_url: str,
    settings: Settings,
) -> dict[str, Any]:
    if not settings.twitch_configured:
        return {
            "status": "not_configured",
            "callback_url": callback_url,
            "subscribed": [],
            "already_subscribed": [],
            "errors": [],
        }

    if not callback_url.lower().startswith("https://"):
        return {
            "status": "skipped_non_https",
            "callback_url": callback_url,
            "subscribed": [],
            "already_subscribed": [],
            "errors": [],
        }

    subscribed: list[str] = []
    already_subscribed: list[str] = []
    errors: list[str] = []

    try:
        app_token = get_app_access_token(settings)
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return {
            "status": "failed",
            "callback_url": callback_url,
            "subscribed": [],
            "already_subscribed": [],
            "errors": [f"app_token: {exc}"],
        }

    headers = {
        "Authorization": f"Bearer {app_token}",
        "Client-Id": settings.twitch_client_id,
    }
    secret = settings.effective_webhook_secret

    for sub_type, version, cond_fn in EVENTSUB_SUBSCRIPTIONS:
        payload = {
            "type": sub_type,
            "version": version,
            "condition": cond_fn(broadcaster_id),
            "transport": {
                "method": "webhook",
                "callback": callback_url,
                "secret": secret,
            },
        }
        try:
            resp = httpx.post(
                TWITCH_EVENTSUB_URL,
                headers=headers,
                json=payload,
                timeout=10.0,
            )
            if 200 <= resp.status_code < 300:
                subscribed.append(sub_type)
            elif resp.status_code == 409:
                already_subscribed.append(sub_type)
            else:
                errors.append(f"{sub_type}: HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            errors.append(f"{sub_type}: {exc}")

    if not errors:
        status = "subscribed"
    elif subscribed or already_subscribed:
        status = "partial"
    else:
        status = "failed"

    return {
        "status": status,
        "callback_url": callback_url,
        "subscribed": subscribed,
        "already_subscribed": already_subscribed,
        "errors": errors,
    }


def unsubscribe_broadcaster_eventsub(
    broadcaster_id: str,
    settings: Settings,
) -> dict[str, Any]:
    if not settings.twitch_configured:
        return {
            "status": "not_configured",
            "removed": [],
            "errors": [],
        }

    try:
        app_token = get_app_access_token(settings)
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        return {
            "status": "failed",
            "removed": [],
            "errors": [f"app_token: {exc}"],
        }

    headers = {
        "Authorization": f"Bearer {app_token}",
        "Client-Id": settings.twitch_client_id,
    }

    try:
        list_resp = httpx.get(
            TWITCH_EVENTSUB_URL,
            params={"user_id": broadcaster_id},
            headers=headers,
            timeout=10.0,
        )
        if list_resp.status_code < 200 or list_resp.status_code >= 300:
            return {
                "status": "failed",
                "removed": [],
                "errors": [f"list: HTTP {list_resp.status_code}"],
            }
        payload = list_resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "status": "failed",
            "removed": [],
            "errors": [f"list: {exc}"],
        }

    items = payload.get("data") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        items = []

    removed: list[str] = []
    errors: list[str] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        condition = item.get("condition")
        if not isinstance(condition, dict) or condition.get("broadcaster_user_id") != broadcaster_id:
            continue
        sub_id = item.get("id")
        if not sub_id:
            continue
        try:
            del_resp = httpx.delete(
                TWITCH_EVENTSUB_URL,
                params={"id": sub_id},
                headers=headers,
                timeout=10.0,
            )
            if 200 <= del_resp.status_code < 300 or del_resp.status_code == 404:
                removed.append(str(sub_id))
            else:
                errors.append(f"{sub_id}: HTTP {del_resp.status_code}")
        except httpx.HTTPError as exc:
            errors.append(f"{sub_id}: {exc}")

    if not errors:
        status = "revoked"
    elif removed:
        status = "partial"
    else:
        status = "failed"

    return {
        "status": status,
        "removed": removed,
        "errors": errors,
    }


def revoke_twitch_token(access_token: str | None, settings: Settings) -> dict[str, Any]:
    if not access_token or not settings.twitch_client_id:
        return {"status": "skipped", "revoked": False}

    try:
        resp = httpx.post(
            TWITCH_REVOKE_URL,
            data={
                "client_id": settings.twitch_client_id,
                "token": access_token,
            },
            timeout=10.0,
        )
        if 200 <= resp.status_code < 300:
            return {"status": "revoked", "revoked": True}
        return {"status": "failed", "revoked": False}
    except httpx.HTTPError:
        return {"status": "failed", "revoked": False}


def fetch_channel_info(broadcaster_id: str, settings: Settings) -> tuple[str | None, str | None]:
    if not settings.twitch_configured:
        return (None, None)

    try:
        app_token = get_app_access_token(settings)
        resp = httpx.get(
            TWITCH_CHANNELS_URL,
            params={"broadcaster_id": broadcaster_id},
            headers={
                "Authorization": f"Bearer {app_token}",
                "Client-Id": settings.twitch_client_id,
            },
            timeout=10.0,
        )
        if resp.status_code < 200 or resp.status_code >= 300:
            return (None, None)
        payload = resp.json()
        entry = payload["data"][0]
        raw_title = entry.get("title")
        raw_game = entry.get("game_name")
        title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else None
        game_name = raw_game.strip() if isinstance(raw_game, str) and raw_game.strip() else None
        return (title, game_name)
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
        return (None, None)
