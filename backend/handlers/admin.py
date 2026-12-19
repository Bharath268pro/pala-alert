"""Volunteer API, behind an API Gateway Cognito authorizer. Callers must be in the `volunteers` group.

Routes:
  GET    /admin/farmers                 all registered farmers (with contact details)
  POST   /admin/farmers                 {name, lang, place: {name, title, lat, lon}, email?}
  DELETE /admin/farmers/{id}
  GET    /admin/alerts?night=YYYY-MM-DD alerts for a night (default: tonight)
  POST   /admin/run                     {replay_night?} start the evening check now (async)
  POST   /admin/farmers/{id}/device     {auto_irrigation: bool} register the farm's IoT device
  GET    /admin/bulletins               state bulletin subscriptions
  POST   /admin/bulletins               {state, email} subscribe an email to a state's frost bulletin
"""

from __future__ import annotations

import json
import os
import re

import boto3

from pala import alerts, assessments, devices, farmers, statewide, store
from pala.states import STATES_BY_ID
from handlers.api import DATE_PATTERN, BadRequest, respond

GROUP = "volunteers"
FARMER_ID = re.compile(r"^f-[0-9a-z-]{3,40}$")

_lambda = boto3.client("lambda")
_sns = boto3.client("sns")


def _with_device_status(farmer: dict) -> dict:
    out = dict(farmer)
    if farmer.get("device"):
        out["sensor"] = devices.latest_reading(farmer["id"])
        out["shadow"] = devices.shadow(farmer["id"])
    return out


def set_device(farmer_id: str, body: dict) -> dict:
    farmer = farmers.get(farmer_id)
    if not farmer:
        raise BadRequest("farmer not found", 404)
    auto = body.get("auto_irrigation")
    if not isinstance(auto, bool):
        raise BadRequest("auto_irrigation must be true or false")
    thing = devices.create_thing(farmer_id)
    farmer["device"] = {"thing": thing, "topic": devices.topic(farmer_id), "auto_irrigation": auto,
                        "updated_at": assessments.now_ist().isoformat(timespec="seconds")}
    store.put(farmers.PK, farmer, sk=farmer_id)
    return farmer


def list_bulletins() -> list[dict]:
    topic = os.environ["STATE_BULLETIN_TOPIC_ARN"]
    subs = []
    for page in _sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=topic):
        for s in page["Subscriptions"]:
            state = None
            if s["SubscriptionArn"].startswith("arn:"):
                attrs = _sns.get_subscription_attributes(SubscriptionArn=s["SubscriptionArn"])["Attributes"]
                state = (json.loads(attrs.get("FilterPolicy") or "{}").get("state") or [None])[0]
            subs.append({"email": s["Endpoint"], "state": state,
                         "confirmed": s["SubscriptionArn"].startswith("arn:")})
    return subs


def subscribe_bulletin(body: dict) -> dict:
    state = body.get("state")
    if state not in STATES_BY_ID:
        raise BadRequest("unknown state")
    email = str(body.get("email") or "").strip()
    if not farmers.EMAIL.match(email):
        raise BadRequest("email is not valid")
    _sns.subscribe(
        TopicArn=os.environ["STATE_BULLETIN_TOPIC_ARN"], Protocol="email", Endpoint=email,
        Attributes={"FilterPolicy": json.dumps({"state": [state]})},
    )
    return {"state": state, "email": email, "confirmed": False}


def caller(event) -> dict:
    """Cognito claims of a caller in the volunteers group, else raise 403."""
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("claims") or {}
    raw = claims.get("cognito:groups") or ""
    if isinstance(raw, list):
        groups = raw
    else:
        groups = [g for g in re.split(r"[\s,\[\]]+", str(raw)) if g]
    if GROUP not in groups:
        raise BadRequest("volunteer access only", 403)
    return {"sub": claims.get("sub", ""), "email": claims.get("email", "")}


def _night_param(value) -> str:
    if not value:
        return assessments.tonight().isoformat()
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        raise BadRequest("night must be YYYY-MM-DD")
    return value


def route(method: str, parts: list[str], query: dict, body: dict, who: dict):
    if parts[:1] == ["admin"]:
        parts = parts[1:]

    if method == "GET" and parts == ["farmers"]:
        roster = sorted(farmers.list_all(), key=lambda f: f.get("created_at", ""), reverse=True)
        return 200, {"farmers": [_with_device_status(f) for f in roster]}
    if method == "POST" and len(parts) == 3 and parts[0] == "farmers" and parts[2] == "device":
        if not FARMER_ID.match(parts[1]):
            raise BadRequest("invalid farmer id")
        return 200, set_device(parts[1], body)
    if method == "GET" and parts == ["bulletins"]:
        return 200, {"subscriptions": list_bulletins(), "states": statewide.state_list()}
    if method == "POST" and parts == ["bulletins"]:
        return 201, subscribe_bulletin(body)
    if method == "POST" and parts == ["farmers"]:
        try:
            farmer = farmers.create(body, created_by=who["email"] or who["sub"],
                                    now=assessments.now_ist().isoformat(timespec="seconds"))
        except farmers.FarmerError as e:
            raise BadRequest(str(e))
        return 201, farmer
    if method == "DELETE" and len(parts) == 2 and parts[0] == "farmers":
        if not FARMER_ID.match(parts[1]):
            raise BadRequest("invalid farmer id")
        if not farmers.delete(parts[1]):
            raise BadRequest("farmer not found", 404)
        return 200, {"deleted": parts[1]}
    if method == "GET" and parts == ["alerts"]:
        night = _night_param(query.get("night"))
        return 200, {"night": night, "alerts": alerts.for_night(night)}
    if method == "POST" and parts == ["run"]:
        payload = {}
        if body.get("replay_night"):
            payload["replay_night"] = _night_param(body["replay_night"])
        _lambda.invoke(
            FunctionName=os.environ["EVALUATE_FUNCTION"],
            InvocationType="Event",
            Payload=json.dumps(payload).encode(),
        )
        return 202, {"started": True, **payload}
    raise BadRequest("route not found", 404)


def handler(event, _context):
    if event.get("httpMethod") == "OPTIONS":
        return respond(204, {})
    try:
        who = caller(event)
        body = json.loads(event["body"]) if event.get("body") else {}
        if not isinstance(body, dict):
            raise BadRequest("body must be a JSON object")
        parts = [p for p in (event.get("path") or "").split("/") if p]
        status, payload = route(event.get("httpMethod", "GET"), parts, event.get("queryStringParameters") or {}, body, who)
        print(json.dumps({"level": "INFO", "admin": who["email"] or who["sub"], "method": event.get("httpMethod"),
                          "path": event.get("path"), "status": status}))
        return respond(status, payload)
    except BadRequest as e:
        return respond(e.status, {"error": str(e)})
    except json.JSONDecodeError:
        return respond(400, {"error": "body must be valid JSON"})
    except Exception as e:
        print(json.dumps({"level": "ERROR", "error": repr(e), "path": event.get("path")}))
        return respond(500, {"error": "internal error"})
