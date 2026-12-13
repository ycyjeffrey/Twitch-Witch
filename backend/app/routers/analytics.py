from fastapi import APIRouter, Query

from ..deps import CurrentBroadcasterOrAdmin, Repo, ensure_broadcaster_read_access, is_admin_user
from ..repositories.base import RepositoryError
from ..schemas import (
    FollowerChanges,
    InteractionsResponse,
    OverviewResponse,
    Period,
    TagPerformanceResponse,
    TimelineResponse,
    TopInteractorsResponse,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview", response_model=OverviewResponse)
def overview(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
    period: Period = "7d",
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.overview(effective_bc, period)


@router.get("/followers/changes", response_model=FollowerChanges)
def follower_changes(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
    period: Period = "7d",
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.follower_changes(effective_bc, period)


@router.get("/behavior-insights", response_model=InteractionsResponse)
@router.get("/interactions", response_model=InteractionsResponse)
def interactions(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.interactions(effective_bc)


@router.get("/stream-timeline/{stream_id}", response_model=TimelineResponse)
@router.get("/streams/{stream_id}/timeline", response_model=TimelineResponse)
def timeline(
    stream_id: str,
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    bucket_minutes: int = Query(5, ge=1, le=1440),
):
    owner_id = repo.get_stream_broadcaster_id(stream_id)
    if owner_id is not None and not is_admin_user(current_broadcaster) and owner_id != current_broadcaster["user_id"]:
        raise RepositoryError(403, "You can only access your own broadcaster channel")
    return repo.timeline(stream_id, bucket_minutes)


@router.get("/tag-performance", response_model=TagPerformanceResponse)
def tag_performance(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.tag_performance(effective_bc)


@router.get("/top-interactors", response_model=TopInteractorsResponse)
def top_interactors(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
    period: Period = "30d",
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.top_interactors(effective_bc, period)
