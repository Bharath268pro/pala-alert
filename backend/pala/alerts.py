"""Alert records. Every save keeps the night index (GSI gsi1) so volunteers can list a night's alerts."""

from __future__ import annotations

import json

from pala import store

TTL_DAYS = 30
NIGHT_INDEX = "gsi1"


def key(alert_id: str) -> str:
    return f"ALERT#{alert_id}"


def save(alert: dict, task_token: str | None = None) -> None:
    extra = {"gsi1pk": f"NIGHT#{alert['night']}", "gsi1sk": alert["created_at"]}
    if task_token:
        extra["task_token"] = task_token
    store.put(key(alert["id"]), alert, ttl_days=TTL_DAYS, **extra)


def get_raw(alert_id: str) -> dict | None:
    return store.get_raw(key(alert_id))


def get(alert_id: str) -> dict | None:
    item = get_raw(alert_id)
    return json.loads(item["payload"]) if item else None


def for_night(night: str) -> list[dict]:
    items = store.query(f"NIGHT#{night}", index=NIGHT_INDEX, key="gsi1pk")
    return [json.loads(i["payload"]) for i in items if "payload" in i]


class ConfirmError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


_sfn = None


def _stepfunctions():
    global _sfn
    if _sfn is None:
        import boto3

        _sfn = boto3.client("stepfunctions")
    return _sfn


def confirm(alert_id: str, via: str, sfn=None) -> dict:
    """The farmer will irrigate: end the workflow's wait and record when and how they confirmed.

    Used by the web link (via="web") and the phone key press (via="phone").
    """
    from pala import assessments, leadtime, metrics

    item = get_raw(alert_id)
    if not item:
        raise ConfirmError("alert not found", 404)
    alert = json.loads(item["payload"])
    if alert["status"] == "ACKED":
        return alert
    if alert["status"] == "ESCALATED":
        raise ConfirmError("this alert was already passed to the village volunteer", 410)
    token = item.get("task_token")
    if not token:
        raise ConfirmError("alert is not waiting for a reply yet, try again in a moment", 409)
    sfn = sfn or _stepfunctions()
    try:
        sfn.send_task_success(taskToken=token, output=json.dumps({"acked": True, "via": via}))
    except (sfn.exceptions.TaskTimedOut, sfn.exceptions.TaskDoesNotExist, sfn.exceptions.InvalidToken):
        raise ConfirmError("this alert has expired", 410)
    now = assessments.now_ist()
    alert["status"] = "ACKED"
    alert["acked_at"] = now.isoformat(timespec="seconds")
    alert["confirmed_via"] = via
    if alert.get("mode") == "LIVE" and alert.get("assessment"):
        alert["lead_hours_confirmed"] = leadtime.lead_hours(leadtime.first_risk_time(alert["assessment"]), now)
        metrics.emit_value("ConfirmLeadHours", alert["lead_hours_confirmed"])
    save(alert)
    return alert
