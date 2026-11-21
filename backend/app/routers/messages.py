from fastapi import APIRouter, Query

from ..deps import Repo
from ..schemas import DateBoundary, MessageList, ThreadResponse

router = APIRouter(tags=["messages"])


@router.get("/messages", response_model=MessageList)
def messages(
    repo: Repo,
    keyword: str | None = None,
    broadcaster_id: str | None = None,
    chatter_id: str | None = None,
    start_date: DateBoundary | None = Query(None),
    end_date: DateBoundary | None = Query(None),
    viewer_user_id: str | None = None,
    limit: int = Query(30, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return repo.messages(
        keyword=keyword, broadcaster_id=broadcaster_id, chatter_id=chatter_id,
        start_date=start_date, end_date=end_date, viewer_user_id=viewer_user_id,
        limit=limit, offset=offset,
    )


@router.get("/messages/{event_id}/thread", response_model=ThreadResponse)
def thread(event_id: str, repo: Repo, viewer_user_id: str | None = None):
    return repo.thread(event_id, viewer_user_id)
