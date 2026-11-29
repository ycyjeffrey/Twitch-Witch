from fastapi import APIRouter, Query

from ..deps import OptionalUser, Repo, ensure_self_user
from ..repositories.base import RepositoryError
from ..schemas import DateBoundary, MessageList, ThreadResponse

router = APIRouter(tags=["messages"])


def _resolve_viewer(current_user: OptionalUser, viewer_user_id: str | None) -> str | None:
    if current_user is None:
        if viewer_user_id:
            raise RepositoryError(403, "Login required to query personal collection state")
        return None
    return ensure_self_user(current_user, viewer_user_id)


@router.get("/messages", response_model=MessageList)
def messages(
    repo: Repo,
    current_user: OptionalUser,
    keyword: str | None = None,
    broadcaster_id: str | None = None,
    chatter_id: str | None = None,
    start_date: DateBoundary | None = Query(None),
    end_date: DateBoundary | None = Query(None),
    viewer_user_id: str | None = None,
    limit: int = Query(30, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    effective_viewer = _resolve_viewer(current_user, viewer_user_id)
    return repo.messages(
        keyword=keyword, broadcaster_id=broadcaster_id, chatter_id=chatter_id,
        start_date=start_date, end_date=end_date, viewer_user_id=effective_viewer,
        limit=limit, offset=offset,
    )


@router.get("/messages/{event_id}/thread", response_model=ThreadResponse)
def thread(
    event_id: str,
    repo: Repo,
    current_user: OptionalUser,
    viewer_user_id: str | None = None,
):
    effective_viewer = _resolve_viewer(current_user, viewer_user_id)
    return repo.thread(event_id, effective_viewer)
