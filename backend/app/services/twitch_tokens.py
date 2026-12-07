"""Encrypted storage and automatic refresh for Twitch broadcaster OAuth tokens."""

import base64
import hashlib
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
DEFAULT_REFRESH_LEEWAY_SECONDS = 300

_refresh_locks_guard = threading.Lock()
_refresh_locks: dict[str, threading.Lock] = {}


def _get_broadcaster_lock(broadcaster_id: str) -> threading.Lock:
    with _refresh_locks_guard:
        lock = _refresh_locks.get(broadcaster_id)
        if lock is None:
            lock = threading.Lock()
            _refresh_locks[broadcaster_id] = lock
        return lock


class BroadcasterTokenError(Exception):
    """Base error for broadcaster OAuth token operations."""


class TokenDecryptionError(BroadcasterTokenError):
    """Raised when an encrypted token cannot be decrypted with the current key."""


class TokenUnavailableError(BroadcasterTokenError):
    """Raised when no active token exists for the broadcaster."""


class TokenRefreshRejectedError(BroadcasterTokenError):
    """Raised when Twitch permanently rejects a refresh token (HTTP 400/401)."""


class TokenRefreshTemporaryError(BroadcasterTokenError):
    """Raised on transient network or upstream failures during token refresh."""


def _build_fernet(settings: Settings) -> Fernet:
    raw_key = settings.token_encryption_key.strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except (ValueError, TypeError):
            derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode("utf-8")).digest())
            return Fernet(derived)

    derived = base64.urlsafe_b64encode(
        hashlib.sha256(f"twitch-witch-token-enc:{settings.auth_secret}".encode("utf-8")).digest()
    )
    return Fernet(derived)


def encrypt_token(plaintext: str, settings: Settings) -> str:
    if not plaintext:
        raise ValueError("Token plaintext must not be empty")
    return _build_fernet(settings).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str, settings: Settings) -> str:
    if not ciphertext:
        raise TokenDecryptionError("Token ciphertext is empty")
    try:
        return _build_fernet(settings).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise TokenDecryptionError("Failed to decrypt broadcaster OAuth token") from exc


def normalize_scopes(raw_scopes: Any) -> list[str]:
    if raw_scopes is None:
        return []
    if isinstance(raw_scopes, str):
        items = raw_scopes.split()
    elif isinstance(raw_scopes, (list, tuple, set)):
        items = [str(item).strip() for item in raw_scopes]
    else:
        return []

    seen: set[str] = set()
    normalized: list[str] = []
    for scope in items:
        clean = scope.strip()
        if clean and clean not in seen:
            seen.add(clean)
            normalized.append(clean)
    return normalized


def compute_missing_scopes(
    granted_scopes: list[str] | None,
    required_scopes_str: str,
) -> list[str]:
    required = normalize_scopes(required_scopes_str)
    if not required:
        return []
    granted = set(normalize_scopes(granted_scopes))
    return [scope for scope in required if scope not in granted]


def refresh_broadcaster_token(refresh_token: str, settings: Settings) -> dict[str, Any]:
    if not settings.twitch_configured:
        raise TokenRefreshTemporaryError("Twitch OAuth client credentials are not configured")

    try:
        response = httpx.post(
            TWITCH_TOKEN_URL,
            data={
                "client_id": settings.twitch_client_id,
                "client_secret": settings.twitch_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise TokenRefreshTemporaryError(f"Network error refreshing Twitch token: {exc}") from exc

    if response.status_code in (400, 401):
        raise TokenRefreshRejectedError(f"Twitch rejected refresh token (HTTP {response.status_code})")
    if response.status_code < 200 or response.status_code >= 300:
        raise TokenRefreshTemporaryError(f"Unexpected Twitch refresh status HTTP {response.status_code}")

    try:
        payload = response.json()
    except ValueError as exc:
        raise TokenRefreshTemporaryError("Invalid JSON response from Twitch refresh endpoint") from exc

    access_token = payload.get("access_token") if isinstance(payload, dict) else None
    if not isinstance(access_token, str) or not access_token:
        raise TokenRefreshTemporaryError("Missing access_token in Twitch refresh response")

    new_refresh = payload.get("refresh_token")
    expires_in = payload.get("expires_in", 14400)
    try:
        expires_seconds = max(60, int(expires_in))
    except (TypeError, ValueError):
        expires_seconds = 14400

    return {
        "access_token": access_token,
        "refresh_token": new_refresh if isinstance(new_refresh, str) and new_refresh else refresh_token,
        "expires_in": expires_seconds,
        "scope": normalize_scopes(payload.get("scope")),
    }


def _parse_expires_at(value: Any) -> datetime | None:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return None


def get_valid_broadcaster_access_token(
    repo: Any,
    broadcaster_id: str,
    settings: Settings,
    leeway_seconds: int = DEFAULT_REFRESH_LEEWAY_SECONDS,
) -> str:
    with _get_broadcaster_lock(broadcaster_id):
        record = repo.get_broadcaster_token(broadcaster_id)
        if not record or record.get("status") != "active":
            raise TokenUnavailableError(f"No active OAuth token stored for broadcaster {broadcaster_id}")

        now = datetime.now(timezone.utc)
        expires_at = _parse_expires_at(record.get("expires_at"))
        if expires_at is not None and expires_at > now + timedelta(seconds=leeway_seconds):
            return decrypt_token(record["access_token_enc"], settings)

        orig_refresh_enc = record["refresh_token_enc"]
        refresh_token = decrypt_token(orig_refresh_enc, settings)
        try:
            refreshed = refresh_broadcaster_token(refresh_token, settings)
        except TokenRefreshRejectedError:
            latest = repo.get_broadcaster_token(broadcaster_id)
            if latest and latest.get("refresh_token_enc") != orig_refresh_enc:
                latest_exp = _parse_expires_at(latest.get("expires_at"))
                if latest.get("status") == "active" and latest_exp is not None and latest_exp > now:
                    return decrypt_token(latest["access_token_enc"], settings)
                raise
            repo.mark_broadcaster_token_status(
                broadcaster_id,
                "refresh_failed",
                expected_refresh_token_enc=orig_refresh_enc,
            )
            raise

        new_expires_at = now + timedelta(seconds=refreshed["expires_in"])
        granted_scopes = refreshed["scope"] or normalize_scopes(record.get("granted_scopes"))
        repo.upsert_broadcaster_token(
            broadcaster_id=broadcaster_id,
            access_token_enc=encrypt_token(refreshed["access_token"], settings),
            refresh_token_enc=encrypt_token(refreshed["refresh_token"], settings),
            granted_scopes=granted_scopes,
            expires_at=new_expires_at,
            status="active",
        )
        return refreshed["access_token"]
