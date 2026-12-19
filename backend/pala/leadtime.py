"""Warning lead time: how many hours before the first frost-prone hour an alert was sent or confirmed."""

from __future__ import annotations

from datetime import datetime, time

PLANNED_SEND = time(17, 0)   # EventBridge Scheduler runs the evening check at 17:00 IST


def first_risk_time(assessment: dict) -> datetime | None:
    """First frost-prone hour, else the coldest hour, from an assessment dict with hourly data."""
    hours = assessment.get("hours") or []
    for h in hours:
        if h.get("frost_prone"):
            return datetime.fromisoformat(h["time"])
    temps = [h for h in hours if h.get("temp_c") is not None]
    if not temps:
        return None
    return datetime.fromisoformat(min(temps, key=lambda h: h["temp_c"])["time"])


def lead_hours(first_risk: datetime | None, event: datetime | None) -> float | None:
    if first_risk is None or event is None:
        return None
    return round((first_risk - event).total_seconds() / 3600, 1)


def planned_lead_hours(assessment: dict, night: str) -> float | None:
    """Lead time if the alert goes out at the scheduled 17:00 on the evening of `night`."""
    return lead_hours(first_risk_time(assessment), datetime.combine(datetime.fromisoformat(night).date(), PLANNED_SEND))
