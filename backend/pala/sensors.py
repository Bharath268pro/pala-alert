"""Farm sensor readings (AWS IoT Core) and how they adjust the forecast risk. Pure functions.

A recent sensor reading can only RAISE the risk (sensors catch frost the coarse forecast misses).
It never lowers a forecast warning: a single sensor can be faulty or badly placed.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timedelta

from pala.frost import HIGH, Assessment

FARMER_ID = re.compile(r"^f-[0-9a-z-]{3,40}$")
LIMITS = {"air_c": (-40.0, 60.0), "leaf_c": (-40.0, 60.0), "rh_pct": (0.0, 100.0), "wind_kmh": (0.0, 200.0)}
MAX_AGE = timedelta(minutes=60)
LEAF_FROST_C = 0.0
AIR_FROST_C = 2.0
HUMID_PCT = 85.0
SOURCES = ("SENSOR", "VIRTUAL")  # VIRTUAL = cloud virtual sensor fed by live Open-Meteo current conditions


class ReadingError(ValueError):
    pass


def validate_reading(raw: dict, farmer_id: str, received_ms: int) -> dict:
    if not FARMER_ID.match(farmer_id or ""):
        raise ReadingError("bad farmer id in topic")
    if not isinstance(raw, dict):
        raise ReadingError("reading must be an object")
    reading = {"farmer_id": farmer_id, "received_ms": int(received_ms)}
    ts = raw.get("ts")
    try:
        reading["ts"] = int(ts) if ts is not None else int(received_ms) // 1000
    except (TypeError, ValueError):
        raise ReadingError("ts must be epoch seconds")
    for key, (low, high) in LIMITS.items():
        if raw.get(key) is None:
            continue
        try:
            value = float(raw[key])
        except (TypeError, ValueError):
            raise ReadingError(f"{key} must be a number")
        if not low <= value <= high:
            raise ReadingError(f"{key} out of range")
        reading[key] = round(value, 1)
    if "air_c" not in reading:
        raise ReadingError("air_c is required")
    source = raw.get("source", "SENSOR")
    if source not in SOURCES:
        raise ReadingError("source must be SENSOR or VIRTUAL")
    reading["source"] = source
    return reading


def is_fresh(reading: dict | None, now_epoch: float) -> bool:
    return bool(reading) and 0 <= now_epoch - reading["ts"] <= MAX_AGE.total_seconds()


def confirms_frost(reading: dict) -> bool:
    leaf = reading.get("leaf_c")
    if leaf is not None and leaf <= LEAF_FROST_C:
        return True
    return reading["air_c"] <= AIR_FROST_C and reading.get("rh_pct", 0) >= HUMID_PCT


def adjust_with_sensor(assessment: Assessment, reading: dict | None, now_epoch: float, now_ist: datetime) -> Assessment:
    """Return the assessment, raised to HIGH if a fresh sensor reading shows frost conditions."""
    if not is_fresh(reading, now_epoch) or not confirms_frost(reading):
        return assessment
    reason = "virtual_sensor_confirms_frost" if reading.get("source") == "VIRTUAL" else "sensor_confirms_frost"
    reasons = list(assessment.reasons) + ([reason] if reason not in assessment.reasons else [])
    irrigate_by = assessment.irrigate_by or (now_ist + timedelta(minutes=30)).strftime("%H:%M")
    return replace(assessment, level=HIGH, reasons=reasons, irrigate_by=irrigate_by)
