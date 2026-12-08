from typing import Literal

from fastapi import APIRouter, Query

from ..deps import CurrentUser, Repo, ensure_broadcaster_read_access, ensure_self_user
from ..repositories.base import RepositoryError
from ..schemas import ChannelEventType, DateBoundary, EventList, UsersResponse

router = APIRouter(tags=["events"])


@router.get("/events/initiators", response_model=UsersResponse)
def event_initiators(
    repo: Repo,
    current_user: CurrentUser,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_broadcaster_read_access(current_user, broadcaster_id)
    return repo.event_initiators(effective_bc)


@router.get("/events", response_model=EventList)
def events(
    repo: Repo,
    current_user: CurrentUser,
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
    if role == "broadcaster":
        effective_bc: str | None = ensure_broadcaster_read_access(current_user, broadcaster_id)
        effective_viewer = ensure_self_user(current_user, viewer_user_id)
        effective_user_id = user_id
    else:
        effective_viewer = ensure_self_user(current_user, viewer_user_id)
        if user_id and user_id != current_user["user_id"]:
            raise RepositoryError(403, "You can only view events you initiated")
        effective_bc = broadcaster_id
        effective_user_id = current_user["user_id"]
    return repo.channel_events(
        role=role, viewer_user_id=effective_viewer, broadcaster_id=effective_bc,
        user_id=effective_user_id, event_type=event_type, query=query,
        start_date=start_date, end_date=end_date, limit=limit, offset=offset,
    )
