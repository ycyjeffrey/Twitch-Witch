from typing import Literal

from fastapi import APIRouter

from ..deps import Repo
from ..schemas import CollectionCreate, CollectionList, CollectionResult, EventType

router = APIRouter(tags=["collections"])


@router.get("/collections", response_model=CollectionList)
def collections(
    repo: Repo, user_id: str, event_type: EventType | Literal["all"] = "all",
    sort: Literal["collected_at", "occurred_at", "broadcaster"] = "collected_at",
):
    return repo.collections(user_id, event_type, sort)


@router.post("/collections", response_model=CollectionResult)
def collect(body: CollectionCreate, repo: Repo):
    return repo.collect(body.user_id, str(body.event_id))


@router.delete("/collections/{event_id}", response_model=CollectionResult)
def remove_collection(event_id: str, user_id: str, repo: Repo):
    return repo.collect(user_id, event_id, remove=True)
