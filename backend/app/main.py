from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db import close_db_clients, ensure_mongo_indexes, ensure_pg_migrations, ping_databases
from .repositories.base import RepositoryError
from .routers import admin, analytics, auth, collections, dashboard, events, keywords, messages, streams, users, webhooks
from .schemas import Health

@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().data_backend != "mock":
        ensure_pg_migrations()
        ensure_mongo_indexes()
    try:
        yield
    finally:
        close_db_clients()


app = FastAPI(title="Twitch Witch API", version="0.5.0", lifespan=lifespan)
_settings = get_settings()
if "*" in _settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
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
    admin.router, admin.cron_router, auth.router, users.router, dashboard.router, messages.router, events.router,
    collections.router, keywords.router, streams.router, analytics.router, webhooks.router,
):
    app.include_router(router, prefix="/api")

_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_FRONTEND_INDEX = _FRONTEND_DIST / "index.html"

if _FRONTEND_INDEX.is_file():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="frontend-assets")

    _dist_root = _FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            try:
                candidate.relative_to(_dist_root)
            except ValueError:
                raise HTTPException(status_code=404, detail="Not Found")
            if candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(_FRONTEND_INDEX)

