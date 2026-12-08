from fastapi import APIRouter

from ..deps import CurrentBroadcasterOrAdmin, Repo, ensure_broadcaster_read_access
from ..schemas import DashboardResponse, Period

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
    period: Period = "7d",
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.dashboard(effective_bc, period)
