"""Current weather lookup backed by Open-Meteo.

The dashboard greeting card is an enhancement, so this module NEVER raises to
its caller: any upstream failure degrades to a documented "unavailable" object.
Results are cached in-process with a TTL to avoid hammering the external API.
"""

import logging
import time

import httpx

from ..config import get_settings
from ..schemas import WeatherOut

logger = logging.getLogger("app.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather code -> (中文描述, 图标标识). Open-Meteo returns WMO codes.
WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("晴", "sunny"),
    1: ("大部晴朗", "mostly-sunny"),
    2: ("多云", "partly-cloudy"),
    3: ("阴", "cloudy"),
    45: ("有雾", "fog"),
    48: ("雾凇", "fog"),
    51: ("小毛毛雨", "drizzle"),
    53: ("毛毛雨", "drizzle"),
    55: ("大毛毛雨", "drizzle"),
    56: ("小冻毛毛雨", "drizzle"),
    57: ("大冻毛毛雨", "drizzle"),
    61: ("小雨", "rain"),
    63: ("中雨", "rain"),
    65: ("大雨", "rain"),
    66: ("冻雨", "rain"),
    67: ("强冻雨", "rain"),
    71: ("小雪", "snow"),
    73: ("中雪", "snow"),
    75: ("大雪", "snow"),
    77: ("米雪", "snow"),
    80: ("小阵雨", "showers"),
    81: ("阵雨", "showers"),
    82: ("强阵雨", "showers"),
    85: ("小阵雪", "snow"),
    86: ("大阵雪", "snow"),
    95: ("雷阵雨", "thunderstorm"),
    96: ("雷阵雨伴冰雹", "thunderstorm"),
    99: ("强雷阵雨伴冰雹", "thunderstorm"),
}

UNKNOWN_DESCRIPTION = "未知天气"
UNAVAILABLE_DESCRIPTION = "天气暂不可用"
FALLBACK_ICON = "unknown"

# (fetched_at monotonic, result). A single city is configured globally, so one
# entry is sufficient. ``clear_weather_cache`` resets it for tests/config flips.
_cache: tuple[float, WeatherOut] | None = None


def describe(code: object) -> tuple[str, str]:
    """Map a WMO weather code to (description, icon); unknown codes fall back."""
    try:
        return WEATHER_CODES.get(int(code), (UNKNOWN_DESCRIPTION, FALLBACK_ICON))
    except (TypeError, ValueError):
        return UNKNOWN_DESCRIPTION, FALLBACK_ICON


def clear_weather_cache() -> None:
    """Drop the cached weather so the next call re-fetches (used by tests)."""
    global _cache
    _cache = None


def _unavailable() -> WeatherOut:
    return WeatherOut(
        city=get_settings().weather_city,
        temperature=None,
        description=UNAVAILABLE_DESCRIPTION,
        icon=FALLBACK_ICON,
        available=False,
    )


def _request_current(client: httpx.Client) -> dict:
    """Fetch the raw current-weather payload. Isolated so tests can stub it."""
    settings = get_settings()
    response = client.get(
        OPEN_METEO_URL,
        params={
            "latitude": settings.weather_latitude,
            "longitude": settings.weather_longitude,
            "current": "temperature_2m,weather_code",
            "timezone": "auto",
        },
    )
    response.raise_for_status()
    return response.json()


def _parse(payload: dict) -> WeatherOut:
    current = payload.get("current") or {}
    temperature = current.get("temperature_2m")
    if temperature is None:
        raise ValueError("响应缺少温度数据")
    code = current.get("weather_code")
    description, icon = describe(code)
    return WeatherOut(
        city=get_settings().weather_city,
        temperature=round(float(temperature), 1),
        description=description,
        icon=icon,
        available=True,
    )


def get_weather() -> WeatherOut:
    """Return current weather, serving a TTL cache and degrading on any failure."""
    global _cache

    settings = get_settings()
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < settings.weather_cache_ttl_seconds:
        return _cache[1]

    try:
        with httpx.Client(timeout=settings.weather_timeout_seconds) as client:
            payload = _request_current(client)
        result = _parse(payload)
    except Exception:
        logger.warning("天气数据获取失败，返回降级结果", exc_info=True)
        result = _unavailable()

    _cache = (now, result)
    return result
