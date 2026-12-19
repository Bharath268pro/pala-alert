"""Runs every evening at 17:00 IST (EventBridge Scheduler), or on demand from the volunteer dashboard.

Loads registered farmers from DynamoDB, assesses each farmer's own location (Open-Meteo forecast,
or the archive for a replay), and starts one alert workflow (Step Functions) per farmer whose
location is HIGH or MODERATE risk.

Event (all optional):
  {"replay_night": "2024-12-16"}   run the whole pipeline on a past night from the archive
  {"farmers": ["f-..."]}            only these farmers
"""

from __future__ import annotations

import json
import os
import re
import uuid

import boto3

from pala import assessments, farmers, metrics, statewide
from pala.frost import HIGH, MODERATE

_sfn = boto3.client("stepfunctions")
_sns = boto3.client("sns")


def handler(event, _context):
    event = event or {}
    replay_night = event.get("replay_night") or None
    wanted = set(event.get("farmers") or [])
    roster = [f for f in farmers.list_all() if not wanted or f["id"] in wanted]

    try:
        results = assessments.for_points([(f["place"]["lat"], f["place"]["lon"]) for f in roster], replay_night)
    except Exception:
        metrics.emit(ForecastFailures=1)
        raise

    started, skipped = [], []
    night = mode = None
    for farmer in roster:
        payload = results[assessments.cell_key(assessments.cell_of(farmer["place"]["lat"], farmer["place"]["lon"]))]
        night, mode = payload["night"], payload["mode"]
        level = payload["assessment"]["level"]
        if level not in (HIGH, MODERATE):
            skipped.append({"farmer": farmer["id"], "level": level})
            continue
        name = re.sub(r"[^A-Za-z0-9-_]", "-", f"{night}-{farmer['id']}-{mode.lower()}-{uuid.uuid4().hex[:6]}")[:80]
        _sfn.start_execution(
            stateMachineArn=os.environ["ALERT_STATE_MACHINE_ARN"],
            name=name,
            input=json.dumps({"farmer_id": farmer["id"], "night": night, "mode": mode, "level": level}),
        )
        started.append({"farmer": farmer["id"], "village": farmer["place"]["name"], "level": level, "execution": name})

    # State bulletins: one email per HIGH/MODERATE state to volunteers subscribed to that state.
    bulletins: list[str] = []
    topic = os.environ.get("STATE_BULLETIN_TOPIC_ARN")
    if topic and not wanted:
        try:
            states_result = statewide.tonight(replay_night)
            bulletins = statewide.publish(states_result, _sns, topic)
            night, mode = night or states_result["night"], mode or states_result["mode"]
        except Exception as e:  # bulletins must never stop farmer alerts
            print(json.dumps({"level": "ERROR", "bulletins": repr(e)}))

    metrics.emit(FarmersChecked=len(roster), FarmersAtRisk=len(started), BulletinsSent=len(bulletins))
    summary = {"night": night, "mode": mode, "checked": len(roster), "started": started, "skipped": skipped,
               "bulletins": bulletins}
    print(json.dumps(summary))
    return summary
