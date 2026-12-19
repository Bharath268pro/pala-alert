"""Open-Meteo client (forecast and historical archive). No API key needed."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date, datetime

from pala.frost import HourReading

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = "temperature_2m,dew_point_2m,wind_speed_10m,cloud_cover"
TIMEZONE = "Asia/Kolkata"
TIMEOUT_SECONDS = 15


class OpenMeteoError(Exception):
    pass


def _get(url: str, params: dict, timeout: int = TIMEOUT_SECONDS) -> object:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "pala-alert/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:  # network, HTTP or JSON errors all mean "no data"
        raise OpenMeteoError(f"Open-Meteo request failed: {e}") from e


def parse_hourly(payload: dict) -> list[HourReading]:
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    temps = hourly.get("temperature_2m") or [None] * len(times)
    dews = hourly.get("dew_point_2m") or [None] * len(times)
    winds = hourly.get("wind_speed_10m") or [None] * len(times)
    clouds = hourly.get("cloud_cover") or [None] * len(times)
    return [
        HourReading(
            time=datetime.fromisoformat(t),
            temp_c=temps[i],
            dew_point_c=dews[i],
            wind_kmh=winds[i],
            cloud_pct=clouds[i],
        )
        for i, t in enumerate(times)
    ]


def _points_params(points: list[tuple[float, float]]) -> dict:
    return {
        "latitude": ",".join(f"{lat:.4f}" for lat, _ in points),
        "longitude": ",".join(f"{lon:.4f}" for _, lon in points),
        "hourly": HOURLY_VARS,
        "timezone": TIMEZONE,
        "wind_speed_unit": "kmh",
    }


def _split(payload: object, expected: int) -> list[list[HourReading]]:
    items = payload if isinstance(payload, list) else [payload]
    if len(items) != expected:
        raise OpenMeteoError(f"expected {expected} locations, got {len(items)}")
    return [parse_hourly(item) for item in items]


def forecast(points: list[tuple[float, float]], days: int = 3) -> list[list[HourReading]]:
    """Hourly forecast for each point, in IST, starting today."""
    params = _points_params(points) | {"forecast_days": days}
    return _split(_get(FORECAST_URL, params), len(points))


def archive(points: list[tuple[float, float]], start: date, end: date, timeout: int = TIMEOUT_SECONDS) -> list[list[HourReading]]:
    """Hourly reanalysis (ERA5-based) for each point between two dates, in IST."""
    params = _points_params(points) | {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    return _split(_get(ARCHIVE_URL, params, timeout=timeout), len(points))
