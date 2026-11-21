from fastapi import APIRouter

from ..deps import Repo
from ..schemas import KeywordCreate, KeywordItem, KeywordList, KeywordUpdate

router = APIRouter(tags=["keywords"])


@router.get("/keywords", response_model=KeywordList)
def keywords(user_id: str, repo: Repo):
    return repo.keywords(user_id)


@router.post("/keywords", response_model=KeywordItem, status_code=201)
def create_keyword(body: KeywordCreate, repo: Repo):
    return repo.create_keyword(**body.model_dump())


@router.patch("/keywords/{keyword_id}", response_model=KeywordItem)
def update_keyword(keyword_id: str, body: KeywordUpdate, repo: Repo):
    return repo.update_keyword(keyword_id, **body.model_dump())


@router.delete("/keywords/{keyword_id}", response_model=KeywordItem)
def delete_keyword(keyword_id: str, user_id: str, repo: Repo):
    return repo.update_keyword(keyword_id, user_id, "deleted")
