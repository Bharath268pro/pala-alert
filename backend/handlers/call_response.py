"""Amazon Connect flow Lambda: what the farmer did on the frost-alert phone call.

Invoked by the "Pala frost alert call" flow with Parameters.action:
  confirm    the farmer pressed 1 -> same confirmation as the web link (ends the workflow wait)
  no_answer  no key press / timeout -> recorded; the workflow escalates to the volunteer on its own timeout
Returns a flat string map, as the flow's STRING_MAP response validation requires.
"""

from __future__ import annotations

import json

from pala import alerts, assessments, metrics


def handler(event, _context):
    details = event.get("Details") or {}
    attrs = (details.get("ContactData") or {}).get("Attributes") or {}
    action = (details.get("Parameters") or {}).get("action", "")
    alert_id = str(attrs.get("alert_id", ""))[:64]
    if not alert_id or action not in ("confirm", "no_answer"):
        return {"result": "ignored"}

    if action == "confirm":
        try:
            alerts.confirm(alert_id, via="phone")
            metrics.emit(CallsConfirmed=1)
            _record(alert_id, "CONFIRMED")
            return {"result": "confirmed"}
        except alerts.ConfirmError as e:
            print(json.dumps({"level": "WARN", "alert_id": alert_id, "confirm": str(e)}))
            return {"result": "not_confirmed", "reason": str(e)[:200]}

    metrics.emit(CallsNoAnswer=1)
    _record(alert_id, "NO_ANSWER")
    return {"result": "recorded"}


def _record(alert_id: str, status: str) -> None:
    alert = alerts.get(alert_id)
    if not alert:
        return
    call = dict(alert.get("call") or {})
    call.update({"status": status, "at": assessments.now_ist().isoformat(timespec="seconds")})
    alert["call"] = call
    # keep the workflow's task token on the item, so a later web confirmation still works
    raw = alerts.get_raw(alert_id) or {}
    alerts.save(alert, task_token=raw.get("task_token"))
