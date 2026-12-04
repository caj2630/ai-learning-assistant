"""Dashboard summary route."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as OrmSession

from ..db import get_db
from ..deps import get_current_user
from ..models import User
from ..schemas import DashboardOut
from ..services.stats import compute_dashboard, local_today

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary", response_model=DashboardOut)
def summary(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict:
    return compute_dashboard(db, user, local_today(user.timezone))
