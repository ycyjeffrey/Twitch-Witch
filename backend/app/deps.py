from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException

from .config import get_settings
from .repositories.base import Repository
from .repositories.mock_repo import MockRepository


@lru_cache
def get_mock_repo() -> MockRepository:
    return MockRepository()


def get_repo() -> Repository:
    if get_settings().data_backend == "mock":
        return get_mock_repo()
    raise HTTPException(503, "Database repository is not configured in Phase 2")


Repo = Annotated[Repository, Depends(get_repo)]
