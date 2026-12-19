"""Cloud virtual sensor: every 15 minutes, one reading per farm that has a device.

There is no physical field sensor yet, so this Lambda stands in for one. It reads Open-Meteo's live
current conditions for the farm (air temperature, humidity, wind, modelled ground-surface temperature
as the leaf proxy) and publishes them to AWS IoT Core on pala/farms/<farmer>/telemetry, the same topic
a real device would use. The IoT rule then stores it through sensor_ingest. Readings are labelled VIRTUAL.

It also plays the farm pump: when the device shadow asks for pump ON (auto-irrigation on a HIGH night)
it reports ON, and OFF again after the `until` time.
"""

from __future__ import annotations

import json
import time

from pala import devices, farmers, metrics
from pala.assessments import now_ist
from pala.open_meteo import OpenMeteoError, current

BATCH = 50


def build_reading(cur: dict, epoch: int) -> dict | None:
    """Open-Meteo 'current' block -> telemetry payload. None if the air temperature is missing."""
    if cur.get("temperature_2m") is None:
        return None
    reading = {"ts": epoch, "source": "VIRTUAL", "air_c": cur["temperature_2m"]}
    for key, name in (("leaf_c", "soil_temperature_0cm"), ("rh_pct", "relative_humidity_2m"), ("wind_kmh", "wind_speed_10m")):
        if cur.get(name) is not None:
            reading[key] = cur[name]
    return reading


def handler(_event, _context):
    farms = [f for f in farmers.list_all() if f.get("device")]
    published = pumps = 0
    epoch = int(time.time())
    now_iso = now_ist().isoformat(timespec="minutes")
    for i in range(0, len(farms), BATCH):
        chunk = farms[i:i + BATCH]
        try:
            conditions = current([(f["place"]["lat"], f["place"]["lon"]) for f in chunk])
        except OpenMeteoError as e:
            print(json.dumps({"level": "ERROR", "virtual_sensor": str(e)}))
            continue
        for farm, cur in zip(chunk, conditions):
            reading = build_reading(cur, epoch)
            if reading:
                devices.publish_reading(farm["id"], reading)
                published += 1
            want = devices.pump_to_report(devices.shadow(farm["id"]), now_iso)
            if want:
                devices.report_pump(farm["id"], want)
                pumps += 1
    metrics.emit(VirtualReadings=published, VirtualPumpReports=pumps)
    print(json.dumps({"farms": len(farms), "published": published, "pump_reports": pumps}))
    return {"farms": len(farms), "published": published, "pump_reports": pumps}
