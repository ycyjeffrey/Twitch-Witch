from fastapi import APIRouter

from ..deps import Repo
from ..schemas import (
    Stream,
    StreamCreate,
    StreamList,
    StreamTagCreate,
    StreamUpdate,
    Tag,
    TagCreate,
    TagList,
    TagUpdate,
)

router = APIRouter(tags=["streams"])


@router.get("/streams", response_model=StreamList)
def streams(broadcaster_id: str, repo: Repo, tag_id: str | None = None):
    return repo.streams(broadcaster_id, tag_id)


@router.post("/streams", response_model=Stream, status_code=201)
def create_stream(body: StreamCreate, repo: Repo):
    category = body.stream_category or body.game_name or "Just Chatting"
    return repo.create_stream(body.broadcaster_id, body.title, category)


@router.patch("/streams/{stream_id}", response_model=Stream)
def update_stream(stream_id: str, body: StreamUpdate, repo: Repo):
    return repo.update_stream(stream_id, **body.model_dump(exclude_unset=True))


@router.get("/tags", response_model=TagList)
def tags(broadcaster_id: str, repo: Repo):
    return repo.tags(broadcaster_id)


@router.post("/tags", response_model=Tag, status_code=201)
def create_tag(body: TagCreate, repo: Repo):
    return repo.create_tag(**body.model_dump())


@router.put("/tags/{tag_id}", response_model=Tag)
def update_tag(tag_id: str, body: TagUpdate, repo: Repo):
    return repo.update_tag(tag_id, **body.model_dump())


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: str, repo: Repo, broadcaster_id: str | None = None):
    return repo.delete_tag(tag_id, broadcaster_id)


@router.post("/streams/{stream_id}/tags", response_model=Stream)
def assign_tag(stream_id: str, body: StreamTagCreate, repo: Repo):
    return repo.assign_tag(stream_id, body.broadcaster_id, str(body.tag_id))


@router.delete("/streams/{stream_id}/tags/{tag_id}", response_model=Stream)
def remove_tag(stream_id: str, tag_id: str, broadcaster_id: str, repo: Repo):
    return repo.assign_tag(stream_id, broadcaster_id, tag_id, remove=True)
