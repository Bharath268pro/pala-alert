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
