"""Weather lookup: code mapping, TTL cache, degradation, and endpoint shape."""

import pytest

from app.config import get_settings
from app.services import weather as weather_service
from tests.utils import register


@pytest.fixture(autouse=True)
def clear_cache():
    weather_service.clear_weather_cache()
    yield
    weather_service.clear_weather_cache()


def test_describe_known_and_unknown_codes():
    assert weather_service.describe(0) == ("晴", "sunny")
    assert weather_service.describe(63) == ("中雨", "rain")
    assert weather_service.describe(71) == ("小雪", "snow")
    assert weather_service.describe(999) == ("未知天气", "unknown")
    assert weather_service.describe(None) == ("未知天气", "unknown")
    assert weather_service.describe("bad") == ("未知天气", "unknown")


def test_get_weather_success(monkeypatch):
    calls = []

    def fake_request(client):
        calls.append(1)
        return {"current": {"temperature_2m": 26.36, "weather_code": 0}}

    monkeypatch.setattr(weather_service, "_request_current", fake_request)
    result = weather_service.get_weather()

    assert result.available is True
    assert result.city == get_settings().weather_city
    assert result.temperature == 26.4
    assert result.description == "晴"
    assert result.icon == "sunny"


def test_get_weather_cache_hit(monkeypatch):
    calls = []

    def fake_request(client):
        calls.append(1)
        return {"current": {"temperature_2m": 26.0, "weather_code": 2}}

    monkeypatch.setattr(weather_service, "_request_current", fake_request)
    weather_service.get_weather()
    weather_service.get_weather()

    assert len(calls) == 1


def test_get_weather_cache_expiry(monkeypatch):
    calls = []

    def fake_request(client):
        calls.append(1)
        return {"current": {"temperature_2m": 26.0, "weather_code": 2}}

    monkeypatch.setattr(weather_service, "_request_current", fake_request)
    monkeypatch.setattr(get_settings(), "weather_cache_ttl_seconds", 0)
    weather_service.get_weather()
    weather_service.get_weather()

    assert len(calls) == 2


@pytest.mark.parametrize(
    "behavior",
    ["raise", "http_error", "bad_json", "missing_temp"],
)
def test_get_weather_degrades(monkeypatch, behavior):
    import httpx

    def raise_request(client):
        raise RuntimeError("upstream down")

    def http_error(client):
        response = httpx.Response(500)
        response.raise_for_status()

    def bad_json(client):
        response = httpx.Response(200, text="not json")
        response.read = lambda: b"not json"
        return response.json()

    def missing_temp(client):
        return {"current": {"weather_code": 0}}

    stubs = {
        "raise": raise_request,
        "http_error": http_error,
        "bad_json": bad_json,
        "missing_temp": missing_temp,
    }
    monkeypatch.setattr(weather_service, "_request_current", stubs[behavior])
    result = weather_service.get_weather()

    assert result.available is False
    assert result.temperature is None
    assert result.description == "天气暂不可用"
    assert result.icon == "unknown"


def test_weather_endpoint_requires_auth(client):
    response = client.get("/api/weather")
    assert response.status_code == 401


def test_weather_endpoint_shape(client, monkeypatch):
    def fake_request(client_inner):
        return {"current": {"temperature_2m": 28.0, "weather_code": 1}}

    monkeypatch.setattr(weather_service, "_request_current", fake_request)
    register(client)
    response = client.get("/api/weather")

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"city", "temperature", "description", "icon", "available"}
    assert data["city"] == get_settings().weather_city
    assert data["available"] is True
    assert data["temperature"] == 28.0
    assert data["description"] == "大部晴朗"
