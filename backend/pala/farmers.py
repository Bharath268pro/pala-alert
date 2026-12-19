"""Registered farmers (DynamoDB pk=FARMER, sk=<id>).

Volunteers register farmers. If a farmer has an email, it is subscribed to the farmer
alerts SNS topic with a filter policy, so it only receives that farmer's alerts.
"""

from __future__ import annotations

import json
import os
import re
import uuid

from pala import store
from pala.calls import PhoneError, normalise_phone
from pala.messages import LANGS
from pala.places import in_india, short_name
from pala.villages import AREAS_BY_ID

PK = "FARMER"
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")


class FarmerError(ValueError):
    pass


def validate(data: dict) -> dict:
    """Return a clean farmer record from untrusted input, or raise FarmerError."""
    if not isinstance(data, dict):
        raise FarmerError("farmer must be an object")
    name = str(data.get("name", "")).strip()
    if not 1 <= len(name) <= 60:
        raise FarmerError("name must be 1-60 characters")
    lang = data.get("lang")
    if lang not in LANGS:
        raise FarmerError("lang must be one of hi, pa, en")
    place = data.get("place") or {}
    try:
        lat, lon = float(place["lat"]), float(place["lon"])
    except (KeyError, TypeError, ValueError):
        raise FarmerError("place.lat and place.lon are required numbers")
    if not in_india(lat, lon):
        raise FarmerError("place must be in India")
    title = str(place.get("title") or place.get("name") or "").strip()[:200]
    email = str(data.get("email") or "").strip()
    if email and not EMAIL.match(email):
        raise FarmerError("email is not valid")
    phone = None
    if os.environ.get("CALLS_ENABLED") == "true":  # no numbers are collected while calls can't happen
        try:
            phone = normalise_phone(data.get("phone"))
        except PhoneError as e:
            raise FarmerError(str(e))
    return {
        "name": name,
        "lang": lang,
        "place": {"name": short_name(place.get("name") or title) or "Village", "title": title,
                  "lat": round(lat, 4), "lon": round(lon, 4)},
        "email": email or None,
        "phone": phone,
    }


def display_area(farmer: dict) -> dict:
    """Area-like dict for message templates: localized name for seeded areas, else the village name."""
    area_id = farmer["place"].get("area_id")
    if area_id in AREAS_BY_ID:
        return AREAS_BY_ID[area_id]
    name = farmer["place"]["name"]
    return {"id": None, "name": {lang: name for lang in LANGS}}


def list_all() -> list[dict]:
    return [json.loads(i["payload"]) for i in store.query(PK)]


def get(farmer_id: str) -> dict | None:
    return store.get(PK, sk=farmer_id)


def _sns():
    import boto3

    return boto3.client("sns")


def create(data: dict, created_by: str, simulated: bool = False, sns=None, now: str = "") -> dict:
    farmer = validate(data)
    farmer.update({
        "id": f"f-{uuid.uuid4().hex[:12]}",
        "simulated": simulated,
        "created_by": created_by[:120],
        "created_at": now,
        "subscription_arn": None,
    })
    if isinstance(data.get("place"), dict) and data["place"].get("area_id") in AREAS_BY_ID:
        farmer["place"]["area_id"] = data["place"]["area_id"]
    topic = os.environ.get("FARMER_TOPIC_ARN")
    if farmer["email"] and topic:
        farmer["subscription_arn"] = _subscribe(sns or _sns(), topic, farmer["email"], farmer["id"])
    store.put(PK, farmer, sk=farmer["id"])
    return farmer


def _subscribe(sns, topic: str, email: str, farmer_id: str) -> str | None:
    """Email subscription that delivers this farmer's alerts.

    SNS keeps one subscription per email per topic. When the email is already subscribed (an earlier
    farmer with the same email, or the ops address that receives every alert), join that subscription
    instead of failing: add this farmer to its filter policy, or reuse it as is when it has no filter.
    """
    try:
        result = sns.subscribe(
            TopicArn=topic, Protocol="email", Endpoint=email,
            Attributes={"FilterPolicy": json.dumps({"farmer_id": [farmer_id]})},
            ReturnSubscriptionArn=True,
        )
        return result.get("SubscriptionArn")
    except Exception as e:
        if "already exists" not in str(e):
            raise
    existing = _find_subscription(sns, topic, email)
    if not existing or not existing.startswith("arn:"):
        raise FarmerError("this email has an unconfirmed alert subscription: click the confirmation link in its inbox, then add the farmer again")
    policy = _filter_policy(sns, existing)
    if policy is not None:
        ids = list(dict.fromkeys(policy.get("farmer_id", []) + [farmer_id]))
        sns.set_subscription_attributes(SubscriptionArn=existing, AttributeName="FilterPolicy",
                                        AttributeValue=json.dumps({"farmer_id": ids}))
    return existing


def _find_subscription(sns, topic: str, email: str) -> str | None:
    for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=topic):
        for sub in page["Subscriptions"]:
            if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == email.lower():
                return sub["SubscriptionArn"]
    return None


def _filter_policy(sns, arn: str) -> dict | None:
    """The subscription's filter policy, or None when it receives every message."""
    raw = sns.get_subscription_attributes(SubscriptionArn=arn)["Attributes"].get("FilterPolicy")
    return json.loads(raw) if raw else None


def _unsubscribe(sns, arn: str, farmer_id: str) -> None:
    """Stop this farmer's alerts; keep the subscription if other farmers (or all alerts) still use it."""
    policy = _filter_policy(sns, arn)
    if policy is None:
        return  # shared subscription that receives every alert (e.g. the ops address)
    ids = [i for i in policy.get("farmer_id", []) if i != farmer_id]
    if ids:
        sns.set_subscription_attributes(SubscriptionArn=arn, AttributeName="FilterPolicy",
                                        AttributeValue=json.dumps({"farmer_id": ids}))
    else:
        sns.unsubscribe(SubscriptionArn=arn)


def delete(farmer_id: str, sns=None) -> bool:
    farmer = get(farmer_id)
    if not farmer:
        return False
    arn = farmer.get("subscription_arn") or ""
    if arn.startswith("arn:"):
        try:
            _unsubscribe(sns or _sns(), arn, farmer_id)
        except Exception:  # pending or already removed subscriptions can't be changed
            pass
    store.delete(PK, sk=farmer_id)
    return True


def public_view(farmer: dict) -> dict:
    """Farmer without contact details, for the public site."""
    return {k: farmer[k] for k in ("id", "name", "lang", "place", "simulated")}
