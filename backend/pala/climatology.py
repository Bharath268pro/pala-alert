"""Frost statistics per state, per winter, from hourly archive data. Pure functions (no AWS, no network)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from pala.frost import HIGH, LOW, MODERATE, NO_DATA, HourReading, assess

LEVEL_RANK = {NO_DATA: -1, LOW: 0, MODERATE: 1, HIGH: 2}
MONTHS = ("Dec", "Jan", "Feb")
MONTH_NAME = {12: "Dec", 1: "Jan", 2: "Feb"}


def winter_nights(start_year: int, last_night: date | None = None) -> list[date]:
    """Evening dates 1 Dec <start_year> to the last night of February, optionally cut short."""
    first = date(start_year, 12, 1)
    last = date(start_year + 1, 3, 1) - timedelta(days=1)
    if last_night is not None:
        last = min(last, last_night)
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def winter_label(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def _windows(readings: list[HourReading], nights: list[date]) -> dict[date, list[HourReading]]:
    """Slice the hourly series into night windows (18:00 -> 08:00) without rescanning it per night."""
    index = {r.time: i for i, r in enumerate(readings)}
    out = {}
    for night in nights:
        start = index.get(datetime(night.year, night.month, night.day, 18))
        out[night] = readings[start:start + 15] if start is not None else []
    return out


def point_nights(readings: list[HourReading], nights: list[date]) -> dict[date, dict]:
    """Assessment summary for each night at one point."""
    result = {}
    for night, window in _windows(readings, nights).items():
        a = assess(window, night)
        result[night] = {"level": a.level, "min_temp_c": a.min_temp_c}
    return result


def summarise(states: list[dict], series_by_point: dict[tuple[str, str], list[HourReading]],
              start_year: int, last_night: date | None = None) -> dict:
    """Aggregate one winter. `series_by_point` is keyed by (state id, place)."""
    nights = winter_nights(start_year, last_night)
    summary = {"winter": winter_label(start_year), "start_year": start_year,
               "first_night": nights[0].isoformat(), "last_night": nights[-1].isoformat(),
               "complete": last_night is None or last_night >= date(start_year + 1, 3, 1) - timedelta(days=1),
               "states": {}}
    for state in states:
        per_point = {}
        for p in state["points"]:
            readings = series_by_point.get((state["id"], p["place"]))
            if readings:
                per_point[p["place"]] = point_nights(readings, nights)

        high = moderate = 0
        by_month = {m: 0 for m in MONTHS}
        coldest = None
        points_out = []
        for night in nights:
            worst = NO_DATA
            for place, by_night in per_point.items():
                n = by_night.get(night)
                if not n:
                    continue
                if LEVEL_RANK[n["level"]] > LEVEL_RANK[worst]:
                    worst = n["level"]
                if n["min_temp_c"] is not None and (coldest is None or n["min_temp_c"] < coldest["min_temp_c"]):
                    coldest = {"night": night.isoformat(), "min_temp_c": n["min_temp_c"], "place": place}
            if worst in (HIGH, MODERATE):
                high += worst == HIGH
                moderate += worst == MODERATE
                by_month[MONTH_NAME[night.month]] += 1
        for p in state["points"]:
            by_night = per_point.get(p["place"], {})
            levels = [n["level"] for n in by_night.values()]
            points_out.append({
                "place": p["place"], "setting": p["setting"], "lat": p["lat"], "lon": p["lon"],
                "high": levels.count(HIGH), "moderate": levels.count(MODERATE),
                "nights_with_data": sum(1 for lvl in levels if lvl != NO_DATA),
            })
        summary["states"][state["id"]] = {
            "high": high, "moderate": moderate, "risky": high + moderate,
            "by_month": by_month, "coldest": coldest, "points": points_out,
        }
    return summary
