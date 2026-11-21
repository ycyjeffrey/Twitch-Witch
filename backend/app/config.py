"""Process-environment settings; intentionally does not load dotenv files."""

import os
from functools import lru_cache

from pydantic import BaseModel, Field


class Settings(BaseModel):
    data_backend: str = "mock"
    database_url: str = Field(default="", repr=False)
    mongo_url: str = Field(default="", repr=False)
    mongo_db: str = "twitch_witch"
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])


@lru_cache
def get_settings() -> Settings:
    return Settings(
        data_backend=os.getenv("DATA_BACKEND", "mock").lower(),
        database_url=os.getenv("DATABASE_URL", ""),
        mongo_url=os.getenv("MONGO_URL", ""),
        mongo_db=os.getenv("MONGO_DB", "twitch_witch"),
        cors_origins=[
            origin.strip()
            for origin in os.getenv("CORS_ORIGINS", "*").split(",")
            if origin.strip()
        ],
    )
