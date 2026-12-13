from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from ..deps import Repo, ensure_broadcaster_read_access, get_optional_user
from ..repositories.base import RepositoryError
from ..schemas import UsersResponse

router = APIRouter(tags=["users"])


@router.get("/users", response_model=UsersResponse)
def users(repo: Repo):
    return repo.users()


@router.get("/users/search", response_model=UsersResponse)
def search_users(
    repo: Repo,
    current_user: Annotated[dict[str, Any] | None, Depends(get_optional_user)],
    q: str = Query(..., min_length=1, max_length=100),
    scope: Literal["broadcaster", "chatter", "initiator"] = "broadcaster",
    broadcaster_id: str | None = None,
    limit: int = Query(8, ge=1, le=20),
):
    effective_bc = broadcaster_id
    if scope == "initiator":
        if current_user is None:
            raise RepositoryError(401, "Authentication required")
        effective_bc = ensure_broadcaster_read_access(current_user, broadcaster_id)
    return repo.search_users(
        query=q,
        scope=scope,
        broadcaster_id=effective_bc,
        limit=limit,
    )
