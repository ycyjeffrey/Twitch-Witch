"""Admin-only endpoints for site-wide broadcaster oversight and scheduled follower sync."""

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException

from ..config import get_settings
from ..db import ensure_pg_migrations, get_mongo_db, get_pg_pool
from ..deps import CurrentAdmin, Repo
from ..schemas import AdminBroadcasterList, FollowerSyncResponse
from ..services.follower_sync import sync_all_authorized_broadcasters
from ..services.twitch_tokens import compute_missing_scopes, normalize_scopes

router = APIRouter(prefix="/admin", tags=["admin"])
cron_router = APIRouter(prefix="/cron", tags=["cron"])


def _run_follower_sync(repo: Repo, broadcaster_id: str | None = None):
    settings = get_settings()
    if settings.data_backend == "mock":
        return repo.sync_followers(broadcaster_id=broadcaster_id)
    ensure_pg_migrations()
    return sync_all_authorized_broadcasters(
        get_pg_pool(),
        get_mongo_db(),
        settings,
        broadcaster_id=broadcaster_id,
    )


def _verify_cron_secret(
    x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    settings = get_settings()
    expected = settings.cron_secret.strip()
    if not expected:
        raise HTTPException(status_code=503, detail="CRON_SECRET is not configured")

    candidate: str | None = None
    if x_cron_secret:
        candidate = x_cron_secret.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()

    if not candidate or not hmac.compare_digest(candidate, expected):
        raise HTTPException(status_code=401, detail="Invalid cron secret")


@router.get("/broadcasters", response_model=AdminBroadcasterList)
def list_admin_broadcasters(repo: Repo, _admin: CurrentAdmin):
    settings = get_settings()
    required_scopes = normalize_scopes(settings.twitch_broadcaster_scopes)
    rows = repo.admin_broadcasters()
    items = []
    for row in rows:
        granted = normalize_scopes(row.get("granted_scopes"))
        if row.get("token_status") == "active":
            missing = compute_missing_scopes(granted, required_scopes)
        else:
            missing = list(required_scopes)
        items.append({
            **row,
            "granted_scopes": granted,
            "missing_scopes": missing,
        })
    return {"total": len(items), "items": items}


@router.post("/sync-followers", response_model=FollowerSyncResponse)
def admin_sync_followers(
    repo: Repo,
    _admin: CurrentAdmin,
    broadcaster_id: str | None = None,
):
    return _run_follower_sync(repo, broadcaster_id=broadcaster_id)


@cron_router.post("/sync-followers", response_model=FollowerSyncResponse)
def cron_sync_followers(
    repo: Repo,
    _cron_auth: None = Depends(_verify_cron_secret),
    broadcaster_id: str | None = None,
):
    return _run_follower_sync(repo, broadcaster_id=broadcaster_id)
