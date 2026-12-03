from fastapi import APIRouter

from ..deps import CurrentBroadcaster, Repo, ensure_self_broadcaster
from ..schemas import DashboardResponse, Period

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(
    repo: Repo,
    current_broadcaster: CurrentBroadcaster,
    broadcaster_id: str | None = None,
    period: Period = "7d",
):
    effective_bc = ensure_self_broadcaster(current_broadcaster, broadcaster_id)
    return repo.dashboard(effective_bc, period)
