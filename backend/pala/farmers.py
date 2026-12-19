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
    return {
        "name": name,
        "lang": lang,
        "place": {"name": short_name(place.get("name") or title) or "Village", "title": title,
                  "lat": round(lat, 4), "lon": round(lon, 4)},
        "email": email or None,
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
        result = (sns or _sns()).subscribe(
            TopicArn=topic,
            Protocol="email",
            Endpoint=farmer["email"],
            Attributes={"FilterPolicy": json.dumps({"farmer_id": [farmer["id"]]})},
            ReturnSubscriptionArn=True,
        )
        farmer["subscription_arn"] = result.get("SubscriptionArn")
    store.put(PK, farmer, sk=farmer["id"])
    return farmer


def delete(farmer_id: str, sns=None) -> bool:
    farmer = get(farmer_id)
    if not farmer:
        return False
    arn = farmer.get("subscription_arn") or ""
    if arn.startswith("arn:"):
        try:
            (sns or _sns()).unsubscribe(SubscriptionArn=arn)
        except Exception:  # pending or already removed subscriptions can't be unsubscribed
            pass
    store.delete(PK, sk=farmer_id)
    return True


def public_view(farmer: dict) -> dict:
    """Farmer without contact details, for the public site."""
    return {k: farmer[k] for k in ("id", "name", "lang", "place", "simulated")}
