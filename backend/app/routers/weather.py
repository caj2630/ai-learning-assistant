"""Weather route for the dashboard greeting card."""

from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..models import User
from ..schemas import WeatherOut
from ..services.weather import get_weather

router = APIRouter(tags=["weather"])


@router.get("/weather", response_model=WeatherOut)
def current_weather(user: User = Depends(get_current_user)) -> WeatherOut:
    return get_weather()
