"""Load the 9 SIMULATED demo farmers into DynamoDB (idempotent: fixed ids).

Usage: python scripts/seed_farmers.py [--profile bharathG]
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pala.villages import AREAS_BY_ID, FARMERS  # noqa: E402


def main(profile: str) -> None:
    outputs = json.loads((ROOT / "cdk-outputs.json").read_text(encoding="utf-8"))["PalaAlert"]
    table = boto3.Session(profile_name=profile, region_name="us-east-1").resource("dynamodb").Table(outputs["DataTable"])
    now = datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None).isoformat(timespec="seconds")
    for f in FARMERS:
        area = AREAS_BY_ID[f["area"]]
        farmer = {
            "id": f["id"],
            "name": f["name"],
            "lang": f["lang"],
            "place": {"name": area["name"]["en"], "title": f"{area['name']['en']} (district centre), {area['state']}",
                      "lat": area["lat"], "lon": area["lon"], "area_id": area["id"]},
            "email": None,
            "simulated": True,
            "created_by": "seed",
            "created_at": now,
            "subscription_arn": None,
        }
        table.put_item(Item={"pk": "FARMER", "sk": f["id"], "payload": json.dumps(farmer, ensure_ascii=False)})
        print("seeded", f["id"], area["id"])


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[args.index("--profile") + 1] if "--profile" in args else "bharathG")
