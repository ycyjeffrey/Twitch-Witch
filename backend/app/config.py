"""Application settings loaded from process environment with .env fallback."""

import hashlib
import hmac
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
DEFAULT_BROADCASTER_SCOPES = (
    "user:read:chat user:bot channel:bot moderator:read:followers channel:read:subscriptions bits:read"
)
DEFAULT_TWITCH_OAUTH_SCOPES = DEFAULT_BROADCASTER_SCOPES
DEFAULT_AUTH_SECRET = "twitch-witch-dev-secret-change-in-prod"
DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class Settings(BaseModel):
    data_backend: Literal["database", "db", "mock"] = "database"
    enable_dev_login: bool = False
    database_url: str = Field(default=DEFAULT_PG_URL, repr=False)
    mongo_url: str = Field(default=DEFAULT_MONGO_URL, repr=False)
    mongo_db: str = "twitch_witch"
    twitch_client_id: str = ""
    twitch_client_secret: str = Field(default="", repr=False)
    twitch_redirect_uri: str = ""
    twitch_login_scopes: str = ""
    twitch_broadcaster_scopes: str = DEFAULT_BROADCASTER_SCOPES
    twitch_oauth_scopes: str = DEFAULT_BROADCASTER_SCOPES
    public_base_url: str = ""
    frontend_url: str = ""
    twitch_webhook_secret: str = Field(default="", repr=False)
    eventsub_callback_url: str = ""
    auth_secret: str = Field(default=DEFAULT_AUTH_SECRET, repr=False)
    token_encryption_key: str = Field(default="", repr=False)
    cron_secret: str = Field(default="", repr=False)
    admin_twitch_logins: list[str] = Field(default_factory=list)
    admin_user_ids: list[str] = Field(default_factory=list)
    cors_origins: list[str] = Field(default_factory=lambda: list(DEFAULT_CORS_ORIGINS))

    @property
    def twitch_configured(self) -> bool:
        return bool(self.twitch_client_id.strip() and self.twitch_client_secret.strip())

    @property
    def effective_webhook_secret(self) -> str:
        if self.twitch_webhook_secret.strip():
            return self.twitch_webhook_secret.strip()
        return hmac.new(
            self.auth_secret.encode(),
            b"twitch-eventsub-webhook",
            hashlib.sha256,
        ).hexdigest()[:32]

    @property
    def webhook_signature_required(self) -> bool:
        return bool(
            self.twitch_webhook_secret.strip()
            or self.twitch_configured
            or self.public_base_url.strip()
        )


@lru_cache
def get_settings() -> Settings:
    public_base_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not public_base_url:
        railway_domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip().rstrip("/")
        if railway_domain:
            public_base_url = (
                railway_domain
                if railway_domain.startswith(("http://", "https://"))
                else f"https://{railway_domain}"
            )

    frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    raw_cors = os.getenv("CORS_ORIGINS")
    if raw_cors is not None and raw_cors.strip():
        cors_origins = [origin.strip() for origin in raw_cors.split(",") if origin.strip()]
    else:
        cors_origins = list(DEFAULT_CORS_ORIGINS)
    if "*" not in cors_origins:
        for origin in (frontend_url, public_base_url):
            if origin and origin not in cors_origins:
                cors_origins.append(origin)

    twitch_login_scopes = os.getenv("TWITCH_LOGIN_SCOPES", "").strip()
    twitch_broadcaster_scopes = (
        os.getenv("TWITCH_BROADCASTER_SCOPES", "").strip()
        or os.getenv("TWITCH_OAUTH_SCOPES", "").strip()
        or DEFAULT_BROADCASTER_SCOPES
    )
    admin_twitch_logins = [
        login.strip().lower()
        for login in os.getenv("ADMIN_TWITCH_LOGINS", "").split(",")
        if login.strip()
    ]
    admin_user_ids = [
        uid.strip()
        for uid in os.getenv("ADMIN_USER_IDS", "").split(",")
        if uid.strip()
    ]

    return Settings(
        data_backend=os.getenv("DATA_BACKEND", "database").strip().lower(),
        enable_dev_login=os.getenv("ENABLE_DEV_LOGIN", "").strip().lower() in {"1", "true", "yes", "on"},
        database_url=os.getenv("DATABASE_URL") or DEFAULT_PG_URL,
        mongo_url=os.getenv("MONGO_URL") or DEFAULT_MONGO_URL,
        mongo_db=os.getenv("MONGO_DB", "twitch_witch"),
        twitch_client_id=os.getenv("TWITCH_CLIENT_ID", "").strip(),
        twitch_client_secret=os.getenv("TWITCH_CLIENT_SECRET", "").strip(),
        twitch_redirect_uri=os.getenv("TWITCH_REDIRECT_URI", "").strip(),
        twitch_login_scopes=twitch_login_scopes,
        twitch_broadcaster_scopes=twitch_broadcaster_scopes,
        twitch_oauth_scopes=twitch_broadcaster_scopes,
        public_base_url=public_base_url,
        frontend_url=frontend_url,
        twitch_webhook_secret=os.getenv("TWITCH_WEBHOOK_SECRET", "").strip(),
        eventsub_callback_url=os.getenv("EVENTSUB_CALLBACK_URL", "").strip(),
        auth_secret=os.getenv("AUTH_SECRET") or DEFAULT_AUTH_SECRET,
        token_encryption_key=os.getenv("TOKEN_ENCRYPTION_KEY", "").strip(),
        cron_secret=os.getenv("CRON_SECRET", "").strip(),
        admin_twitch_logins=admin_twitch_logins,
        admin_user_ids=admin_user_ids,
        cors_origins=cors_origins,
    )
