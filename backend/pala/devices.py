"""Farm devices on AWS IoT Core: one thing per farmer (farm-<farmer id>) with a device shadow.

Telemetry arrives on MQTT topic pala/farms/<farmer id>/telemetry (IoT rule -> sensor_ingest Lambda).
Auto-irrigation sets shadow desired.pump = "ON"; the device switches its pump and reports back.
"""

from __future__ import annotations

import json

from pala import store

SENSOR_PK = "SENSOR#"
HISTORY_TTL_DAYS = 2

_iot = None
_iot_data = None


def thing_name(farmer_id: str) -> str:
    return f"farm-{farmer_id}"


def topic(farmer_id: str) -> str:
    return f"pala/farms/{farmer_id}/telemetry"


def _iot_client():
    global _iot
    if _iot is None:
        import boto3

        _iot = boto3.client("iot")
    return _iot


def _data_client():
    """iot-data needs the account's own ATS endpoint."""
    global _iot_data
    if _iot_data is None:
        import boto3

        endpoint = _iot_client().describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
        _iot_data = boto3.client("iot-data", endpoint_url=f"https://{endpoint}")
    return _iot_data


def create_thing(farmer_id: str) -> str:
    name = thing_name(farmer_id)
    try:
        _iot_client().create_thing(thingName=name, attributePayload={"attributes": {"farmer": farmer_id}})
    except _iot_client().exceptions.ResourceAlreadyExistsException:
        pass
    return name


def request_pump(farmer_id: str, alert_id: str, reason: str, until: str) -> None:
    payload = {"state": {"desired": {"pump": "ON", "reason": reason[:200], "until": until, "alert_id": alert_id}}}
    _data_client().update_thing_shadow(thingName=thing_name(farmer_id), payload=json.dumps(payload).encode())


def shadow(farmer_id: str) -> dict | None:
    try:
        raw = _data_client().get_thing_shadow(thingName=thing_name(farmer_id))["payload"].read()
    except Exception:
        return None
    state = json.loads(raw).get("state", {})
    return {"desired": state.get("desired", {}), "reported": state.get("reported", {})}


def save_reading(reading: dict) -> None:
    pk = SENSOR_PK + reading["farmer_id"]
    store.put(pk, reading, sk="LATEST")
    store.put(pk, reading, sk=f"T#{reading['ts']}", ttl_days=HISTORY_TTL_DAYS)


def latest_reading(farmer_id: str) -> dict | None:
    return store.get(SENSOR_PK + farmer_id, sk="LATEST")
