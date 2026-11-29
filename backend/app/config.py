"""Application settings loaded from process environment with .env fallback."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

DEFAULT_PG_URL = "postgresql://twitch:twitch_pw@localhost:5433/twitch_witch"
DEFAULT_MONGO_URL = "mongodb://localhost:27017"
DEFAULT_FRONTEND_URL = "http://localhost:5173"
DEFAULT_TWITCH_REDIRECT_URI = "http://localhost:8000/api/auth/twitch/callback"
DEFAULT_AUTH_SECRET = "twitch-witch-dev-secret-change-in-prod"
DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class Settings(BaseModel):
    data_backend: Literal["database", "db", "mock"] = "database"
    database_url: str = Field(default=DEFAULT_PG_URL, repr=False)
    mongo_url: str = Field(default=DEFAULT_MONGO_URL, repr=False)
    mongo_db: str = "twitch_witch"
    twitch_client_id: str = ""
    twitch_client_secret: str = Field(default="", repr=False)
    twitch_redirect_uri: str = DEFAULT_TWITCH_REDIRECT_URI
    twitch_oauth_scopes: str = "user:read:email"
    frontend_url: str = DEFAULT_FRONTEND_URL
    auth_secret: str = Field(default=DEFAULT_AUTH_SECRET, repr=False)
    cors_origins: list[str] = Field(default_factory=lambda: list(DEFAULT_CORS_ORIGINS))

    @property
    def twitch_configured(self) -> bool:
        return bool(self.twitch_client_id.strip() and self.twitch_client_secret.strip())


@lru_cache
def get_settings() -> Settings:
    frontend_url = (os.getenv("FRONTEND_URL") or DEFAULT_FRONTEND_URL).strip().rstrip("/")
    raw_cors = os.getenv("CORS_ORIGINS")
    if raw_cors is not None and raw_cors.strip():
        cors_origins = [origin.strip() for origin in raw_cors.split(",") if origin.strip()]
    else:
        cors_origins = list(DEFAULT_CORS_ORIGINS)
    if "*" not in cors_origins and frontend_url and frontend_url not in cors_origins:
        cors_origins.append(frontend_url)

    return Settings(
        data_backend=os.getenv("DATA_BACKEND", "database").strip().lower(),
        database_url=os.getenv("DATABASE_URL") or DEFAULT_PG_URL,
        mongo_url=os.getenv("MONGO_URL") or DEFAULT_MONGO_URL,
        mongo_db=os.getenv("MONGO_DB", "twitch_witch"),
        twitch_client_id=os.getenv("TWITCH_CLIENT_ID", "").strip(),
        twitch_client_secret=os.getenv("TWITCH_CLIENT_SECRET", "").strip(),
        twitch_redirect_uri=(os.getenv("TWITCH_REDIRECT_URI") or DEFAULT_TWITCH_REDIRECT_URI).strip(),
        twitch_oauth_scopes=os.getenv("TWITCH_OAUTH_SCOPES", "user:read:email").strip(),
        frontend_url=frontend_url,
        auth_secret=os.getenv("AUTH_SECRET") or DEFAULT_AUTH_SECRET,
        cors_origins=cors_origins,
    )
