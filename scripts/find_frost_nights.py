"""Scan the Open-Meteo archive for past frost nights and write web/frost-nights.json.

Usage: python scripts/find_frost_nights.py 2024-12-01:2025-02-15 2025-12-01:2026-02-15
"""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pala.frost import HIGH, MODERATE, assess  # noqa: E402
from pala.open_meteo import archive  # noqa: E402
from pala.villages import AREAS  # noqa: E402


def scan(start: date, end: date) -> list[dict]:
    points = [(a["lat"], a["lon"]) for a in AREAS]
    # Need the morning after the last night too.
    series = archive(points, start, end + timedelta(days=1))

    nights = []
    night = start
    while night <= end:
        risky = []
        for area, readings in zip(AREAS, series):
            a = assess(readings, night)
            if a.level in (HIGH, MODERATE):
                risky.append({"area": area["id"], "level": a.level, "min_temp_c": a.min_temp_c})
        if risky:
            high = sum(1 for r in risky if r["level"] == HIGH)
            nights.append({"night": night.isoformat(), "high": high, "moderate": len(risky) - high, "areas": risky})
        night += timedelta(days=1)
    return nights


def main(ranges: list[tuple[date, date]]) -> None:
    nights = []
    for start, end in ranges:
        nights.extend(scan(start, end))
    nights.sort(key=lambda n: (-n["high"], -n["moderate"], n["night"]))
    out = {
        "source": "Open-Meteo historical archive (ERA5 reanalysis), scanned with the Pala Alert rules",
        "ranges": [[s.isoformat(), e.isoformat()] for s, e in ranges],
        "nights": nights,
    }
    target = ROOT / "web" / "frost-nights.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(nights)} risky nights written to {target}")
    for n in nights[:10]:
        print(n["night"], "HIGH:", n["high"], "MODERATE:", n["moderate"],
              [f'{r["area"]} {r["min_temp_c"]}' for r in n["areas"]])


if __name__ == "__main__":
    args = sys.argv[1:] or ["2024-12-01:2025-02-15", "2025-12-01:2026-02-15"]
    parsed = []
    for arg in args:
        s, e = arg.split(":")
        parsed.append((date.fromisoformat(s), date.fromisoformat(e)))
    main(parsed)
