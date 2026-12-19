"""AWS IoT rule target: one farm sensor reading per invocation.

Rule SQL: SELECT *, topic(3) AS farmer_id, timestamp() AS received_ms FROM 'pala/farms/+/telemetry'
Readings are only kept for registered farmers who have a device.
"""

from __future__ import annotations

import json

from pala import devices, farmers, metrics
from pala.sensors import ReadingError, validate_reading


def handler(event, _context):
    farmer_id = str(event.get("farmer_id", ""))
    try:
        reading = validate_reading(event, farmer_id, event.get("received_ms") or 0)
    except ReadingError as e:
        print(json.dumps({"level": "WARN", "rejected": str(e), "farmer_id": farmer_id[:50]}))
        metrics.emit(SensorRejected=1)
        return {"stored": False, "reason": str(e)}
    farmer = farmers.get(farmer_id)
    if not farmer or not farmer.get("device"):
        metrics.emit(SensorRejected=1)
        return {"stored": False, "reason": "unknown farmer or no device"}
    devices.save_reading(reading)
    metrics.emit(SensorReadings=1)
    return {"stored": True}
