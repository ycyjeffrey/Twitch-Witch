"""Process-environment settings; intentionally does not load dotenv files."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field


DEFAULT_PG_URL = "postgresql://twitch:twitch_pw@localhost:5433/twitch_witch"
DEFAULT_MONGO_URL = "mongodb://localhost:27017"


class Settings(BaseModel):
    data_backend: Literal["database", "db", "mock"] = "database"
    database_url: str = Field(default=DEFAULT_PG_URL, repr=False)
    mongo_url: str = Field(default=DEFAULT_MONGO_URL, repr=False)
    mongo_db: str = "twitch_witch"
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])


@lru_cache
def get_settings() -> Settings:
    return Settings(
        data_backend=os.getenv("DATA_BACKEND", "database").strip().lower(),
        database_url=os.getenv("DATABASE_URL") or DEFAULT_PG_URL,
        mongo_url=os.getenv("MONGO_URL") or DEFAULT_MONGO_URL,
        mongo_db=os.getenv("MONGO_DB", "twitch_witch"),
        cors_origins=[
            origin.strip()
            for origin in os.getenv("CORS_ORIGINS", "*").split(",")
            if origin.strip()
        ],
    )
