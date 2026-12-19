"""Step Functions tasks for one farmer's alert.

prepare  -> build the alert text (rules template), synthesize audio, save the alert
notify   -> save the task token, send the alert link; the workflow then waits for the ack
escalate -> no ack before the timeout: tell the village volunteer
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import date, datetime, timedelta

import boto3

from pala import alerts, assessments, calls, devices, farmers, leadtime, metrics, speech
from pala.frost import HIGH, Assessment
from pala.messages import render
from pala.sensors import adjust_with_sensor, is_fresh
from pala.statewide import HELP_LINE

_sns = boto3.client("sns")


def _publish(topic_env: str, subject: str, message: str, farmer_id: str | None = None) -> bool:
    topic = os.environ.get(topic_env)
    if not topic:
        return False
    kwargs = {"TopicArn": topic, "Subject": subject[:99], "Message": message}
    if farmer_id:
        # Farmer email subscriptions filter on this attribute, so each farmer gets only their own alerts.
        kwargs["MessageAttributes"] = {"farmer_id": {"DataType": "String", "StringValue": farmer_id}}
    _sns.publish(**kwargs)
    return True


def prepare(event, _context):
    farmer = farmers.get(event["farmer_id"])
    if not farmer:
        raise ValueError(f"farmer {event['farmer_id']} no longer exists")
    area = farmers.display_area(farmer)
    night = event["night"] if event["mode"] == "REPLAY" else None
    payload = assessments.for_point(farmer["place"]["lat"], farmer["place"]["lon"], night)
    assessment = Assessment(**payload["assessment"])

    # A fresh farm sensor reading can raise (never lower) the risk.
    device = farmer.get("device") or {}
    reading = devices.latest_reading(farmer["id"]) if device else None
    sensor_used = None
    if payload["mode"] == "LIVE" and is_fresh(reading, time.time()):
        sensor_used = reading
        assessment = adjust_with_sensor(assessment, reading, time.time(), assessments.now_ist())

    voice_lang = speech.audio_text_lang(farmer["lang"])
    alert = {
        "id": uuid.uuid4().hex,
        "status": "PREPARED",
        "created_at": assessments.now_ist().isoformat(timespec="seconds"),
        "farmer": {"id": farmer["id"], "name": farmer["name"], "lang": farmer["lang"], "simulated": farmer["simulated"]},
        "area": {"id": area.get("id"), "name": area["name"]},
        "place": farmer["place"],
        "night": assessment.night,
        "mode": payload["mode"],
        "level": assessment.level,
        "irrigate_by": assessment.irrigate_by,
        "min_temp_c": assessment.min_temp_c,
        "text": render(assessment, area, farmer["lang"]),
        "spoken_text": render(assessment, area, voice_lang),
        "spoken_lang": voice_lang,
        # Snapshot for the frost record: what the system knew when it decided.
        "assessment": assessment.to_dict(),
        "source": payload["source"],
        "fetched_at": payload["fetched_at"],
        "sensor": sensor_used,
        "planned_lead_hours": leadtime.planned_lead_hours(assessment.to_dict(), assessment.night),
        "pump_requested": False,
    }
    alert["audio_key"] = speech.synthesize(alert["spoken_text"], voice_lang)

    # Auto-irrigation: only on HIGH, only if a volunteer switched it on for this farm.
    if assessment.level == HIGH and device.get("auto_irrigation"):
        until = (datetime.combine(date.fromisoformat(assessment.night) + timedelta(days=1), datetime.min.time())
                 + timedelta(hours=8)).isoformat(timespec="minutes")
        try:
            devices.request_pump(farmer["id"], alert["id"], f"{alert['mode']} frost alert {assessment.night}", until)
            alert["pump_requested"] = True
            alert["pump_until"] = until
            metrics.emit(PumpRequests=1)
        except Exception as e:  # a device problem must not stop the alert
            alert["pump_error"] = type(e).__name__
    alerts.save(alert)
    return {"alert_id": alert["id"], "farmer_id": farmer["id"], "level": alert["level"]}


def notify(event, _context):
    alert = alerts.get(event["alert_id"])
    now = assessments.now_ist()
    alert["status"] = "SENT"
    alert["sent_at"] = now.isoformat(timespec="seconds")
    if alert["mode"] == "LIVE" and alert.get("assessment"):
        alert["lead_hours_sent"] = leadtime.lead_hours(leadtime.first_risk_time(alert["assessment"]), now)
        metrics.emit_value("AlertLeadHours", alert["lead_hours_sent"])
    alerts.save(alert, task_token=event["taskToken"])

    app = os.environ.get("APP_URL", "").rstrip("/")
    link = f"{app}/#/alert/{alert['id']}"
    tag = "[SIMULATED farmer] " if alert["farmer"]["simulated"] else ""
    pump = "\nYour farm pump has been asked to switch on for frost protection." if alert.get("pump_requested") else ""
    _publish(
        "FARMER_TOPIC_ARN",
        f"Pala Alert: {alert['level']} frost risk in {alert['area']['name']['en']}",
        f"{tag}{alert['farmer']['name']}\n\n{alert['text']}{pump}\n\nListen and confirm: {link}\n"
        f"Frost record: {app}/record.html?alert={alert['id']}\n\n{HELP_LINE}",
        farmer_id=alert["farmer"]["id"],
    )
    _call(alert, event["taskToken"])
    return {"alert_id": alert["id"], "status": "SENT"}


def _call(alert: dict, task_token: str) -> None:
    """Phone the farmer (Amazon Connect) if they gave a number. A failed call never fails the alert."""
    farmer = farmers.get(alert["farmer"]["id"]) or {}
    phone = farmer.get("phone")
    if not phone:
        return
    result = calls.start_call(alert, phone)
    result["at"] = assessments.now_ist().isoformat(timespec="seconds")
    alert["call"] = result  # the number itself is never stored on the alert (alert pages are link-public)
    alerts.save(alert, task_token=task_token)
    metrics.emit(**{{"STARTED": "CallsStarted", "BLOCKED": "CallsBlocked"}.get(result["status"], "CallsFailed"): 1})
    print(json.dumps({"call": {k: v for k, v in result.items() if k != "reason"}, "alert_id": alert["id"]}))


def escalate(event, _context):
    alert = alerts.get(event["alert_id"])
    alert["status"] = "ESCALATED"
    alert["escalated_at"] = assessments.now_ist().isoformat(timespec="seconds")
    alerts.save(alert)

    tag = "[SIMULATED farmer] " if alert["farmer"]["simulated"] else ""
    village = alert["area"]["name"]["en"]
    _publish(
        "VOLUNTEER_TOPIC_ARN",
        f"Pala Alert: no reply from {alert['farmer']['name']} ({village})",
        f"{tag}{alert['farmer']['name']} in {village} has not confirmed the "
        f"{alert['level']} frost alert for the night of {alert['night']}. "
        f"Irrigation should start before {alert['irrigate_by']}. Please call or visit.\n\n"
        f"Alert text: {alert['text']}\n\n{HELP_LINE}",
    )
    return {"alert_id": alert["id"], "status": "ESCALATED"}
