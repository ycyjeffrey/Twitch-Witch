from fastapi import APIRouter

from ..deps import Repo
from ..schemas import UsersResponse

router = APIRouter(tags=["users"])


@router.get("/users", response_model=UsersResponse)
def users(repo: Repo):
    return repo.users()
