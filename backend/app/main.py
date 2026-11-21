from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .repositories.base import RepositoryError
from .routers import analytics, collections, dashboard, events, keywords, messages, streams, users, webhooks
from .schemas import Health

app = FastAPI(title="Twitch Witch API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RepositoryError)
async def repository_error_handler(request: Request, exc: RepositoryError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/api/health", response_model=Health, tags=["health"])
def health():
    mock = get_settings().data_backend == "mock"
    return {"status": "ok", "mode": "mock" if mock else "database", "postgres": mock, "mongodb": mock}


for router in (
    users.router, dashboard.router, messages.router, events.router, collections.router,
    keywords.router, streams.router, analytics.router, webhooks.router,
):
    app.include_router(router, prefix="/api")
