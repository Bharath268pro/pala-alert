"""Tonight's (live) and past (replay) frost assessments for every area, cached in DynamoDB."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from pala import store
from pala.frost import assess
from pala.open_meteo import archive, forecast
from pala.villages import AREAS

IST = timezone(timedelta(hours=5, minutes=30))
LIVE_CACHE_MINUTES = 60
EARLIEST_REPLAY = date(2022, 1, 1)


def now_ist() -> datetime:
    """Current IST time as a naive datetime (Open-Meteo returns naive IST times)."""
    return datetime.now(IST).replace(tzinfo=None)


def tonight(now: datetime | None = None) -> date:
    """Before 08:00 we are still inside last evening's night."""
    now = now or now_ist()
    return (now - timedelta(days=1)).date() if now.hour < 8 else now.date()


def _all_no_data(assessments) -> bool:
    """A LIVE result with no usable data is retried on the next request instead of being served from cache."""
    return all(a.get("level") == "NO_DATA" for a in assessments)


def _build(series, night: date, fetched_at: datetime | None, now: datetime | None) -> dict:
    return {
        area["id"]: assess(readings, night, fetched_at=fetched_at, now=now).to_dict()
        for area, readings in zip(AREAS, series)
    }


def live(force: bool = False) -> dict:
    """Assessment for tonight from the latest forecast. Labelled LIVE."""
    now = now_ist()
    night = tonight(now)
    key = f"LIVE#{night.isoformat()}"
    cached = store.get(key)
    if cached and not force and not _all_no_data(cached["areas"].values()):
        fetched = datetime.fromisoformat(cached["fetched_at"])
        if now - fetched < timedelta(minutes=LIVE_CACHE_MINUTES):
            return cached

    points = [(a["lat"], a["lon"]) for a in AREAS]
    series = forecast(points, days=3)
    payload = {
        "mode": "LIVE",
        "night": night.isoformat(),
        "fetched_at": now.isoformat(timespec="minutes"),
        "source": "Open-Meteo forecast",
        "areas": _build(series, night, fetched_at=now, now=now),
    }
    store.put(key, payload, ttl_days=30)
    return payload


def replay(night: date) -> dict:
    """Assessment for a past night from the historical archive. Labelled REPLAY."""
    if night < EARLIEST_REPLAY or night >= tonight() - timedelta(days=5):
        raise ValueError("Replay needs a night between 2022-01-01 and five days ago (archive delay).")
    key = f"REPLAY#{night.isoformat()}"
    cached = store.get(key)
    if cached:
        return cached

    points = [(a["lat"], a["lon"]) for a in AREAS]
    series = archive(points, night, night + timedelta(days=1))
    payload = {
        "mode": "REPLAY",
        "night": night.isoformat(),
        "fetched_at": now_ist().isoformat(timespec="minutes"),
        "source": "Open-Meteo historical archive (ERA5)",
        "areas": _build(series, night, fetched_at=None, now=None),
    }
    store.put(key, payload)  # past nights never change
    return payload


def for_night(night: str | None) -> dict:
    """LIVE when no night (or tonight) is given, otherwise REPLAY."""
    if not night or night == tonight().isoformat():
        return live()
    return replay(date.fromisoformat(night))


# ---------- any location (registered farmers, "check my village") ----------

CELL_DEG = 0.05          # ~5 km; points in one cell share a forecast
POINTS_PER_REQUEST = 50


def cell_of(lat: float, lon: float) -> tuple[float, float]:
    return (round(round(lat / CELL_DEG) * CELL_DEG, 2), round(round(lon / CELL_DEG) * CELL_DEG, 2))


def cell_key(cell: tuple[float, float]) -> str:
    return f"{cell[0]:.2f},{cell[1]:.2f}"


def for_points(points: list[tuple[float, float]], night: str | None = None) -> dict[str, dict]:
    """Assessment per cell for any points in India. Returns {cell_key: payload}; look up with cell_key(cell_of(lat, lon))."""
    now = now_ist()
    live_mode = not night or night == tonight(now).isoformat()
    night_date = tonight(now) if live_mode else date.fromisoformat(night)
    if not live_mode and (night_date < EARLIEST_REPLAY or night_date >= tonight(now) - timedelta(days=5)):
        raise ValueError("Replay needs a night between 2022-01-01 and five days ago (archive delay).")
    mode = "LIVE" if live_mode else "REPLAY"
    prefix = f"POINT#{mode}#{night_date.isoformat()}#"

    results: dict[str, dict] = {}
    missing: list[tuple[float, float]] = []
    for cell in dict.fromkeys(cell_of(lat, lon) for lat, lon in points):
        cached = store.get(prefix + cell_key(cell))
        fresh = cached and (
            not live_mode
            or (now - datetime.fromisoformat(cached["fetched_at"]) < timedelta(minutes=LIVE_CACHE_MINUTES)
                and cached["assessment"].get("level") != "NO_DATA")
        )
        if fresh:
            results[cell_key(cell)] = cached
        else:
            missing.append(cell)

    for i in range(0, len(missing), POINTS_PER_REQUEST):
        chunk = missing[i:i + POINTS_PER_REQUEST]
        if live_mode:
            series = forecast(chunk, days=3)
        else:
            series = archive(chunk, night_date, night_date + timedelta(days=1))
        for cell, readings in zip(chunk, series):
            a = assess(readings, night_date, fetched_at=now if live_mode else None, now=now if live_mode else None)
            payload = {
                "mode": mode,
                "night": night_date.isoformat(),
                "fetched_at": now.isoformat(timespec="minutes"),
                "source": "Open-Meteo forecast" if live_mode else "Open-Meteo historical archive (ERA5)",
                "cell": list(cell),
                "assessment": a.to_dict(),
            }
            store.put(prefix + cell_key(cell), payload, ttl_days=30 if live_mode else None)
            results[cell_key(cell)] = payload
    return results


def for_point(lat: float, lon: float, night: str | None = None) -> dict:
    return for_points([(lat, lon)], night)[cell_key(cell_of(lat, lon))]
