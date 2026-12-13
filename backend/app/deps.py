import base64
import hashlib
import hmac
import json
import time
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends, Request

from .config import Settings, get_settings
from .repositories.base import Repository, RepositoryError
from .repositories.db_repo import DatabaseRepository
from .repositories.mock_repo import MockRepository

SESSION_COOKIE = "tw_session"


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


@lru_cache
def get_mock_repo() -> MockRepository:
    return MockRepository()


def get_repo() -> Repository:
    if get_settings().data_backend == "mock":
        return get_mock_repo()
    return get_database_repo()


@lru_cache
def get_database_repo() -> DatabaseRepository:
    return DatabaseRepository()


Repo = Annotated[Repository, Depends(get_repo)]


def get_optional_user(request: Request, repo: Repo) -> dict[str, Any] | None:
    settings = get_settings()
    token_data = verify_token(request.cookies.get(SESSION_COOKIE), settings.auth_secret)
    if not token_data or not token_data.get("user_id"):
        return None
    return repo.get_user(str(token_data["user_id"]))


def require_user(
    user: Annotated[dict[str, Any] | None, Depends(get_optional_user)],
) -> dict[str, Any]:
    if user is None:
        raise RepositoryError(401, "Authentication required")
    return user


def is_admin_user(user: dict[str, Any] | None, settings: Settings | None = None) -> bool:
    if user is None:
        return False
    cfg = settings or get_settings()
    user_id = str(user.get("user_id") or "").strip()
    user_login = str(user.get("user_login") or "").strip().lower()
    if (cfg.data_backend == "mock" or cfg.enable_dev_login) and user_id == "u_shroud":
        return True
    if user_id and user_id in cfg.admin_user_ids:
        return True
    if user_login and user_login in cfg.admin_twitch_logins:
        return True
    return False


def require_broadcaster(
    user: Annotated[dict[str, Any], Depends(require_user)],
) -> dict[str, Any]:
    if not user.get("is_broadcaster"):
        raise RepositoryError(403, "Broadcaster authorization required")
    return user


def require_admin(
    user: Annotated[dict[str, Any], Depends(require_user)],
) -> dict[str, Any]:
    if not is_admin_user(user):
        raise RepositoryError(403, "Admin privileges required")
    return user


def require_broadcaster_or_admin(
    user: Annotated[dict[str, Any], Depends(require_user)],
) -> dict[str, Any]:
    if not user.get("is_broadcaster") and not is_admin_user(user):
        raise RepositoryError(403, "Broadcaster authorization required")
    return user


def ensure_self_user(current_user: dict[str, Any], requested_user_id: str | None) -> str:
    if requested_user_id and requested_user_id != current_user["user_id"]:
        raise RepositoryError(403, "You can only access your own user data")
    return current_user["user_id"]


def ensure_self_broadcaster(
    current_user: dict[str, Any],
    requested_broadcaster_id: str | None,
) -> str:
    if not current_user.get("is_broadcaster"):
        raise RepositoryError(403, "Broadcaster authorization required")
    if requested_broadcaster_id and requested_broadcaster_id != current_user["user_id"]:
        raise RepositoryError(403, "You can only access your own broadcaster channel")
    return current_user["user_id"]


def ensure_broadcaster_read_access(
    current_user: dict[str, Any],
    requested_broadcaster_id: str | None,
) -> str:
    if is_admin_user(current_user):
        if requested_broadcaster_id:
            return requested_broadcaster_id
        if current_user.get("is_broadcaster"):
            return current_user["user_id"]
        raise RepositoryError(400, "broadcaster_id is required when inspecting channels as an admin")
    return ensure_self_broadcaster(current_user, requested_broadcaster_id)


OptionalUser = Annotated[dict[str, Any] | None, Depends(get_optional_user)]
CurrentUser = Annotated[dict[str, Any], Depends(require_user)]
CurrentBroadcaster = Annotated[dict[str, Any], Depends(require_broadcaster)]
CurrentAdmin = Annotated[dict[str, Any], Depends(require_admin)]
CurrentBroadcasterOrAdmin = Annotated[dict[str, Any], Depends(require_broadcaster_or_admin)]
