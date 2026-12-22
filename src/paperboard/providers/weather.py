"""Open-Meteo current conditions and one-day forecast."""

import asyncio
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel

from paperboard.providers.cache import TrackedProvider

_URL = "https://api.open-meteo.com/v1/forecast"
_CURRENT = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,"
    "wind_speed_10m,weather_code,precipitation"
)
_DAILY = "temperature_2m_max,temperature_2m_min,precipitation_probability_max"
_CONDITIONS = {
    range(1): "Clear",
    range(1, 3): "Partly cloudy",
    range(3, 4): "Overcast",
    range(45, 49): "Fog",
    range(51, 58): "Drizzle",
    range(61, 68): "Rain",
    range(71, 78): "Snow",
    range(80, 83): "Showers",
    range(85, 87): "Snow showers",
    range(95, 100): "Thunderstorm",
}


class _Current(BaseModel):
    time: datetime | None = None
    temperature_2m: float
    apparent_temperature: float | None = None
    relative_humidity_2m: int | None = None
    wind_speed_10m: float | None = None
    weather_code: int
    precipitation: float | None = None


def _value(group: dict[str, Any], key: str, index: int = 0) -> Any:
    values = group.get(key) or []
    return values[index] if index < len(values) else None


def _hourly(group: dict[str, Any], now: datetime, zone: ZoneInfo) -> list[dict[str, Any]]:
    slots = []
    for index, timestamp in enumerate(group.get("time") or []):
        slot = datetime.fromisoformat(timestamp)
        slot = slot.replace(tzinfo=zone) if slot.tzinfo is None else slot.astimezone(zone)
        temp = _value(group, "temperature_2m", index)
        if slot < now or temp is None:
            continue
        rain = _value(group, "precipitation_probability", index)
        slots.append(
            {
                "time": slot.strftime("%H:%M"),
                "temp_c": float(temp),
                "rain_prob_pct": int(rain) if rain is not None else None,
            }
        )
        if len(slots) == 6:
            break
    return slots


class WeatherProvider(TrackedProvider):
    name = "weather"

    def __init__(
        self,
        latitude: float = 22.3364,
        longitude: float = 114.2655,
        location: str = "HKUST Clear Water Bay",
        timezone: str = "Asia/Hong_Kong",
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__()
        self._location = location
        self._zone = ZoneInfo(timezone)
        self._timeout = timeout_seconds
        self._transport = transport
        self._params = {
            "latitude": latitude,
            "longitude": longitude,
            "timezone": timezone,
            "current": _CURRENT,
            "daily": _DAILY,
            "hourly": "temperature_2m,precipitation_probability",
            "forecast_days": 1,
        }

    def set_timezone(self, timezone: str) -> None:
        self._zone = ZoneInfo(timezone)
        self._params["timezone"] = timezone

    async def _fetch(self) -> dict[str, Any]:
        async with (
            asyncio.timeout(self._timeout),
            httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client,
        ):
            response = await client.get(_URL, params=self._params)
            response.raise_for_status()
            payload = response.json()
        current = _Current.model_validate(payload["current"])
        daily = payload.get("daily") or {}
        now = current.time or datetime.now(self._zone)
        if now.tzinfo is None:
            now = now.replace(tzinfo=self._zone)
        code = current.weather_code
        high = _value(daily, "temperature_2m_max")
        low = _value(daily, "temperature_2m_min")
        rain = _value(daily, "precipitation_probability_max")
        return {
            "location": self._location,
            "temperature_c": current.temperature_2m,
            "apparent_c": current.apparent_temperature,
            "humidity_pct": current.relative_humidity_2m,
            "wind_kmh": current.wind_speed_10m,
            "weather_code": code,
            "condition": next((v for k, v in _CONDITIONS.items() if code in k), "Unknown"),
            "high_c": float(high) if high is not None else None,
            "low_c": float(low) if low is not None else None,
            "rain_prob_pct": int(rain) if rain is not None else None,
            "precipitation_mm": current.precipitation,
            "hourly": _hourly(payload.get("hourly") or {}, now, self._zone),
            "updated_at": now.isoformat(),
        }
