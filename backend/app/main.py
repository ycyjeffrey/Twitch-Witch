from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import close_db_clients, ping_databases
from .repositories.base import RepositoryError
from .routers import analytics, auth, collections, dashboard, events, keywords, messages, streams, users, webhooks
from .schemas import Health

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        close_db_clients()


app = FastAPI(title="Twitch Witch API", version="0.5.0", lifespan=lifespan)
_settings = get_settings()
if "*" in _settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],
        allow_origin_regex=".*",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(RepositoryError)
async def repository_error_handler(request: Request, exc: RepositoryError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/api/health", response_model=Health, tags=["health"])
def health():
    mock = get_settings().data_backend == "mock"
    postgres, mongodb = (True, True) if mock else ping_databases()
    return {"status": "ok" if postgres and mongodb else "degraded",
            "mode": "mock" if mock else "database", "postgres": postgres, "mongodb": mongodb}


for router in (
    auth.router, users.router, dashboard.router, messages.router, events.router, collections.router,
    keywords.router, streams.router, analytics.router, webhooks.router,
):
    app.include_router(router, prefix="/api")
