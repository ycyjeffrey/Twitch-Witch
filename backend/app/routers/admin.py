"""Admin-only endpoints for site-wide broadcaster oversight."""

from fastapi import APIRouter

from ..config import get_settings
from ..deps import CurrentAdmin, Repo
from ..schemas import AdminBroadcasterList
from ..services.twitch_tokens import compute_missing_scopes, normalize_scopes

router = APIRouter(prefix="/admin", tags=["admin"])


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
