"""DynamoDB Streams consumer: turns alert status changes into CloudWatch metrics (EMF)."""

from __future__ import annotations

import json

from pala import metrics

STATUS_METRIC = {"SENT": "AlertsSent", "ACKED": "AlertsAcked", "ESCALATED": "AlertsEscalated"}


def _status(image: dict | None) -> str | None:
    if not image or "payload" not in image:
        return None
    try:
        return json.loads(image["payload"]["S"]).get("status")
    except (KeyError, ValueError, TypeError):
        return None


def counts(records: list[dict]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for record in records:
        ddb = record.get("dynamodb") or {}
        if not ddb.get("Keys", {}).get("pk", {}).get("S", "").startswith("ALERT#"):
            continue
        old, new = _status(ddb.get("OldImage")), _status(ddb.get("NewImage"))
        if new and new != old and new in STATUS_METRIC:
            name = STATUS_METRIC[new]
            totals[name] = totals.get(name, 0) + 1
    return totals


def handler(event, _context):
    totals = counts(event.get("Records", []))
    metrics.emit(**totals)
    return totals
