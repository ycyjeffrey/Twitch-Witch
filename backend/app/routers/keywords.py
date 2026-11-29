from fastapi import APIRouter

from ..deps import CurrentUser, Repo, ensure_self_user
from ..schemas import KeywordCreate, KeywordItem, KeywordList, KeywordUpdate

router = APIRouter(tags=["keywords"])


@router.get("/keywords", response_model=KeywordList)
def keywords(repo: Repo, current_user: CurrentUser, user_id: str | None = None):
    effective_uid = ensure_self_user(current_user, user_id)
    return repo.keywords(effective_uid)


@router.post("/keywords", response_model=KeywordItem, status_code=201)
def create_keyword(body: KeywordCreate, repo: Repo, current_user: CurrentUser):
    effective_uid = ensure_self_user(current_user, body.user_id)
    payload = body.model_dump()
    payload["user_id"] = effective_uid
    return repo.create_keyword(**payload)


@router.patch("/keywords/{keyword_id}", response_model=KeywordItem)
def update_keyword(keyword_id: str, body: KeywordUpdate, repo: Repo, current_user: CurrentUser):
    effective_uid = ensure_self_user(current_user, body.user_id)
    payload = body.model_dump()
    payload["user_id"] = effective_uid
    return repo.update_keyword(keyword_id, **payload)


@router.delete("/keywords/{keyword_id}", response_model=KeywordItem)
def delete_keyword(
    keyword_id: str,
    repo: Repo,
    current_user: CurrentUser,
    user_id: str | None = None,
):
    effective_uid = ensure_self_user(current_user, user_id)
    return repo.update_keyword(keyword_id, effective_uid, "deleted")
