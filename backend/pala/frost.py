"""Frost rules engine. Code decides the risk; no model is involved here.

The rules are a radiation-frost heuristic: on clear, calm nights the ground and
crop surface cool several degrees below the 2 m air temperature that forecasts
report, so frost can form on leaves while the forecast air temperature is still
a few degrees above zero. The thresholds below are our own, chosen from that
rule of thumb. They are not validated against field observations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta

CLEAR_SKY_MAX_CLOUD_PCT = 30.0   # sky counts as clear at or below this cloud cover
CALM_MAX_WIND_KMH = 7.0          # about 2 m/s; wind mixes air and prevents ground cooling
FROST_AIR_TEMP_C = 4.0           # 2 m air temperature at which ground frost becomes possible
SEVERE_AIR_TEMP_C = 2.0          # near-freezing air
DRY_AIR_DEW_POINT_C = 0.0        # dry air lets the ground cool faster
HIGH_RISK_MIN_HOURS = 3          # clear + calm + cold hours needed for HIGH

NIGHT_START = time(18, 0)        # evening of the night being assessed
NIGHT_END = time(8, 0)           # next morning
IRRIGATION_LEAD = timedelta(hours=3)
EARLIEST_IRRIGATION = time(17, 0)
LATEST_IRRIGATION = time(21, 0)
STALE_AFTER = timedelta(hours=6)
MIN_HOURS_FOR_ADVICE = 10

HIGH, MODERATE, LOW, NO_DATA = "HIGH", "MODERATE", "LOW", "NO_DATA"


@dataclass
class HourReading:
    time: datetime
    temp_c: float | None
    dew_point_c: float | None
    wind_kmh: float | None
    cloud_pct: float | None

    def complete(self) -> bool:
        return None not in (self.temp_c, self.dew_point_c, self.wind_kmh, self.cloud_pct)

    def clear(self) -> bool:
        return self.cloud_pct is not None and self.cloud_pct <= CLEAR_SKY_MAX_CLOUD_PCT

    def calm(self) -> bool:
        return self.wind_kmh is not None and self.wind_kmh <= CALM_MAX_WIND_KMH

    def frost_prone(self) -> bool:
        return (
            self.temp_c is not None
            and self.temp_c <= FROST_AIR_TEMP_C
            and self.clear()
            and self.calm()
        )


@dataclass
class Assessment:
    level: str
    night: str                          # evening date, YYYY-MM-DD
    min_temp_c: float | None = None
    min_temp_time: str | None = None    # HH:MM local (IST)
    min_dew_point_c: float | None = None
    frost_hours: list[str] = field(default_factory=list)
    irrigate_by: str | None = None      # HH:MM local (IST)
    reasons: list[str] = field(default_factory=list)
    hours: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def night_window(readings: list[HourReading], night: date) -> list[HourReading]:
    start = datetime.combine(night, NIGHT_START)
    end = datetime.combine(night + timedelta(days=1), NIGHT_END)
    return [r for r in readings if start <= r.time <= end]


def _clamp(value: datetime, low: datetime, high: datetime) -> datetime:
    return max(low, min(value, high))


def assess(
    readings: list[HourReading],
    night: date,
    fetched_at: datetime | None = None,
    now: datetime | None = None,
) -> Assessment:
    """Assess frost risk for the night that starts on `night` evening."""
    night_str = night.isoformat()

    if fetched_at is not None and now is not None and now - fetched_at > STALE_AFTER:
        return Assessment(level=NO_DATA, night=night_str, reasons=["stale_forecast"])

    window = [r for r in night_window(readings, night) if r.complete()]
    if len(window) < MIN_HOURS_FOR_ADVICE:
        return Assessment(level=NO_DATA, night=night_str, reasons=["incomplete_forecast"])

    coldest = min(window, key=lambda r: r.temp_c)
    frost_hours = [r for r in window if r.frost_prone()]
    min_temp = coldest.temp_c
    min_dew = min(r.dew_point_c for r in window)

    if min_temp <= SEVERE_AIR_TEMP_C and len(frost_hours) >= HIGH_RISK_MIN_HOURS:
        level = HIGH
    elif (min_temp <= FROST_AIR_TEMP_C and frost_hours) or min_temp <= SEVERE_AIR_TEMP_C:
        level = MODERATE
    else:
        level = LOW

    reasons: list[str] = []
    avg_cloud = sum(r.cloud_pct for r in window) / len(window)
    avg_wind = sum(r.wind_kmh for r in window) / len(window)
    if min_temp <= SEVERE_AIR_TEMP_C:
        reasons.append("near_freezing_air")
    elif min_temp <= FROST_AIR_TEMP_C:
        reasons.append("cold_air")
    if frost_hours:
        reasons.append("clear_and_calm_hours")
    if min_dew <= DRY_AIR_DEW_POINT_C:
        reasons.append("dry_air")
    if avg_cloud > 60:
        reasons.append("cloud_cover_protects")
    if avg_wind > 12:
        reasons.append("wind_protects")

    irrigate_by = None
    if level in (HIGH, MODERATE):
        first_risk = frost_hours[0].time if frost_hours else coldest.time
        evening = datetime.combine(night, EARLIEST_IRRIGATION)
        latest = datetime.combine(night, LATEST_IRRIGATION)
        irrigate_by = _clamp(first_risk - IRRIGATION_LEAD, evening, latest).strftime("%H:%M")

    return Assessment(
        level=level,
        night=night_str,
        min_temp_c=round(min_temp, 1),
        min_temp_time=coldest.time.strftime("%H:%M"),
        min_dew_point_c=round(min_dew, 1),
        frost_hours=[r.time.strftime("%H:%M") for r in frost_hours],
        irrigate_by=irrigate_by,
        reasons=reasons,
        hours=[
            {
                "time": r.time.strftime("%Y-%m-%dT%H:%M"),
                "temp_c": r.temp_c,
                "dew_point_c": r.dew_point_c,
                "wind_kmh": r.wind_kmh,
                "cloud_pct": r.cloud_pct,
                "frost_prone": r.frost_prone(),
            }
            for r in window
        ],
    )
