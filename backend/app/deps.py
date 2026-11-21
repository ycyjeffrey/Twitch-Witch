from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from .config import get_settings
from .repositories.base import Repository
from .repositories.mock_repo import MockRepository
from .repositories.db_repo import DatabaseRepository


@lru_cache
def get_mock_repo() -> MockRepository:
    return MockRepository()


def get_repo() -> Repository:
    if get_settings().data_backend == "mock":
        return get_mock_repo()
    return get_database_repo()


@lru_cache
def get_database_repo() -> DatabaseRepository:
    return DatabaseRepository()


Repo = Annotated[Repository, Depends(get_repo)]
