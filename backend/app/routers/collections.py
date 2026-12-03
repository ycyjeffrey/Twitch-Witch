from typing import Literal

from fastapi import APIRouter

from ..deps import CurrentUser, Repo, ensure_self_user
from ..schemas import CollectionCreate, CollectionList, CollectionResult, EventType

router = APIRouter(tags=["collections"])


@router.get("/collections", response_model=CollectionList)
def collections(
    repo: Repo,
    current_user: CurrentUser,
    user_id: str | None = None,
    event_type: EventType | Literal["all"] = "all",
    sort: Literal["collected_at", "occurred_at", "broadcaster"] = "collected_at",
):
    effective_uid = ensure_self_user(current_user, user_id)
    return repo.collections(effective_uid, event_type, sort)


@router.post("/collections", response_model=CollectionResult)
def collect(body: CollectionCreate, repo: Repo, current_user: CurrentUser):
    effective_uid = ensure_self_user(current_user, body.user_id)
    return repo.collect(effective_uid, str(body.event_id))


@router.delete("/collections/{event_id}", response_model=CollectionResult)
def remove_collection(
    event_id: str,
    repo: Repo,
    current_user: CurrentUser,
    user_id: str | None = None,
):
    effective_uid = ensure_self_user(current_user, user_id)
    return repo.collect(effective_uid, event_id, remove=True)
