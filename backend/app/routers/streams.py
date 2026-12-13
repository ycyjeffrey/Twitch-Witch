from fastapi import APIRouter

from ..deps import (
    CurrentBroadcaster,
    CurrentBroadcasterOrAdmin,
    Repo,
    ensure_broadcaster_read_access,
    ensure_self_broadcaster,
)
from ..schemas import (
    Stream,
    StreamList,
    StreamTagCreate,
    Tag,
    TagCreate,
    TagList,
    TagUpdate,
)

router = APIRouter(tags=["streams"])


@router.get("/streams", response_model=StreamList)
def streams(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
    tag_id: str | None = None,
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.streams(effective_bc, tag_id)


@router.get("/tags", response_model=TagList)
def tags(
    repo: Repo,
    current_broadcaster: CurrentBroadcasterOrAdmin,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_broadcaster_read_access(current_broadcaster, broadcaster_id)
    return repo.tags(effective_bc)


@router.post("/tags", response_model=Tag, status_code=201)
def create_tag(body: TagCreate, repo: Repo, current_broadcaster: CurrentBroadcaster):
    effective_bc = ensure_self_broadcaster(current_broadcaster, body.broadcaster_id)
    payload = body.model_dump()
    payload["broadcaster_id"] = effective_bc
    return repo.create_tag(**payload)


@router.put("/tags/{tag_id}", response_model=Tag)
def update_tag(tag_id: str, body: TagUpdate, repo: Repo, current_broadcaster: CurrentBroadcaster):
    effective_bc = ensure_self_broadcaster(current_broadcaster, body.broadcaster_id)
    payload = body.model_dump()
    payload["broadcaster_id"] = effective_bc
    return repo.update_tag(tag_id, **payload)


@router.delete("/tags/{tag_id}")
def delete_tag(
    tag_id: str,
    repo: Repo,
    current_broadcaster: CurrentBroadcaster,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_self_broadcaster(current_broadcaster, broadcaster_id)
    return repo.delete_tag(tag_id, effective_bc)


@router.post("/streams/{stream_id}/tags", response_model=Stream)
def assign_tag(
    stream_id: str,
    body: StreamTagCreate,
    repo: Repo,
    current_broadcaster: CurrentBroadcaster,
):
    effective_bc = ensure_self_broadcaster(current_broadcaster, body.broadcaster_id)
    return repo.assign_tag(stream_id, effective_bc, str(body.tag_id))


@router.delete("/streams/{stream_id}/tags/{tag_id}", response_model=Stream)
def remove_tag(
    stream_id: str,
    tag_id: str,
    repo: Repo,
    current_broadcaster: CurrentBroadcaster,
    broadcaster_id: str | None = None,
):
    effective_bc = ensure_self_broadcaster(current_broadcaster, broadcaster_id)
    return repo.assign_tag(stream_id, effective_bc, tag_id, remove=True)
