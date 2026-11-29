from typing import Literal

from fastapi import APIRouter, Query

from ..deps import Repo
from ..schemas import ChannelEventType, DateBoundary, EventList

router = APIRouter(tags=["events"])


@router.get("/events", response_model=EventList)
def events(
    repo: Repo,
    role: Literal["viewer", "broadcaster"] = "viewer",
    viewer_user_id: str | None = None,
    broadcaster_id: str | None = None,
    user_id: str | None = None,
    event_type: ChannelEventType | None = None,
    query: str | None = None,
    start_date: DateBoundary | None = Query(None),
    end_date: DateBoundary | None = Query(None),
    limit: int = Query(30, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return repo.channel_events(
        role=role, viewer_user_id=viewer_user_id, broadcaster_id=broadcaster_id,
        user_id=user_id, event_type=event_type, query=query,
        start_date=start_date, end_date=end_date, limit=limit, offset=offset,
    )
