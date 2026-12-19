"""Builds all-India frost statistics (per state, per winter) from the Open-Meteo archive.

Writes to the media bucket:
  stats/winter-<year>.json   one winter (finished winters are cached and never refetched)
  stats/state-frost.json     all winters combined, served by GET /states/history

Runs weekly (EventBridge Scheduler) to refresh the winter in progress, or on demand.
Event (optional): {"force": true} recompute finished winters too.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta

from pala import assessments, metrics
from pala.climatology import summarise, winter_label
from pala.open_meteo import archive
from pala.states import STATES, POINTS

FIRST_WINTER = 2022            # winter 2022-23
POINTS_PER_REQUEST = 50
ARCHIVE_DELAY_DAYS = 6


def _s3():
    import boto3

    return boto3.client("s3")


def winters_to_build(today: date) -> list[int]:
    """Start years of winters with data: 2022 up to the current one (if it has started)."""
    last = today.year if today.month == 12 and today.day > ARCHIVE_DELAY_DAYS else today.year - 1
    return list(range(FIRST_WINTER, last + 1))


def build_winter(start_year: int, today: date) -> dict:
    first = date(start_year, 12, 1)
    season_last = date(start_year + 1, 3, 1) - timedelta(days=1)
    available_last = today - timedelta(days=ARCHIVE_DELAY_DAYS)
    last_night = min(season_last, available_last - timedelta(days=1))   # need the morning after
    coords = [(p["lat"], p["lon"]) for _, p in POINTS]
    series: dict[tuple[str, str], list] = {}
    for i in range(0, len(coords), POINTS_PER_REQUEST):
        chunk = coords[i:i + POINTS_PER_REQUEST]
        keys = POINTS[i:i + POINTS_PER_REQUEST]
        for (sid, p), readings in zip(keys, archive(chunk, first, last_night + timedelta(days=1), timeout=90)):
            series[(sid, p["place"])] = readings
    return summarise(STATES, series, start_year, last_night if last_night < season_last else None)


def handler(event, _context, s3=None, today: date | None = None):
    event = event or {}
    s3 = s3 or _s3()
    bucket = os.environ["MEDIA_BUCKET"]
    today = today or assessments.now_ist().date()
    winters = []
    for year in winters_to_build(today):
        key = f"stats/winter-{year}.json"
        cached = None
        if not event.get("force"):
            try:
                cached = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
            except Exception:
                cached = None
        if cached and cached.get("complete"):
            winters.append(cached)
            continue
        summary = build_winter(year, today)
        s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(summary).encode(), ContentType="application/json")
        winters.append(summary)
        print(json.dumps({"level": "INFO", "built": winter_label(year), "complete": summary["complete"]}))

    combined = {
        "generated_at": assessments.now_ist().isoformat(timespec="minutes"),
        "source": "Open-Meteo historical archive (ERA5 reanalysis), assessed with the Pala Alert frost rules",
        "states": [{"id": s["id"], "name": s["name"], "kind": s["kind"],
                    "points": [{k: p[k] for k in ("place", "lat", "lon", "setting")} for p in s["points"]]}
                   for s in STATES],
        "winters": winters,
    }
    s3.put_object(Bucket=bucket, Key="stats/state-frost.json", Body=json.dumps(combined).encode(),
                  ContentType="application/json")
    metrics.emit(ClimatologyRuns=1)
    return {"winters": [w["winter"] for w in winters]}
