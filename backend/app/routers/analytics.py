from fastapi import APIRouter, Query

from ..deps import Repo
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
def overview(broadcaster_id: str, repo: Repo, period: Period = "7d"):
    return repo.overview(broadcaster_id, period)


@router.get("/followers/changes", response_model=FollowerChanges)
def follower_changes(broadcaster_id: str, repo: Repo, period: Period = "7d"):
    return repo.follower_changes(broadcaster_id, period)


@router.get("/behavior-insights", response_model=InteractionsResponse)
@router.get("/interactions", response_model=InteractionsResponse)
def interactions(broadcaster_id: str, repo: Repo):
    return repo.interactions(broadcaster_id)


@router.get("/stream-timeline/{stream_id}", response_model=TimelineResponse)
@router.get("/streams/{stream_id}/timeline", response_model=TimelineResponse)
def timeline(stream_id: str, repo: Repo, bucket_minutes: int = Query(5, ge=1, le=1440)):
    return repo.timeline(stream_id, bucket_minutes)


@router.get("/tag-performance", response_model=TagPerformanceResponse)
def tag_performance(broadcaster_id: str, repo: Repo):
    return repo.tag_performance(broadcaster_id)


@router.get("/top-interactors", response_model=TopInteractorsResponse)
def top_interactors(broadcaster_id: str, repo: Repo, period: Period = "30d"):
    return repo.top_interactors(broadcaster_id, period)
