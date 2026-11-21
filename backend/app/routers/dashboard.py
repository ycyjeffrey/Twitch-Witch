from fastapi import APIRouter

from ..deps import Repo
from ..schemas import DashboardResponse, Period

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(repo: Repo, broadcaster_id: str, period: Period = "7d"):
    return repo.dashboard(broadcaster_id, period)
