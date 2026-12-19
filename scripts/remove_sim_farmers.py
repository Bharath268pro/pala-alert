"""One-off: remove the SIMULATED demo farmers (and their IoT things and sensor readings).

Real farmers are added by volunteers on volunteer.html. Past alerts expire by TTL.
Usage: python scripts/remove_sim_farmers.py [--profile bharathG] [--dry-run]
"""

import json
import sys
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

ROOT = Path(__file__).resolve().parents[1]


def main(profile: str, dry_run: bool) -> None:
    outputs = json.loads((ROOT / "cdk-outputs.json").read_text(encoding="utf-8"))["PalaAlert"]
    session = boto3.Session(profile_name=profile, region_name="us-east-1")
    table = session.resource("dynamodb").Table(outputs["DataTable"])
    iot = session.client("iot")
    items = table.query(KeyConditionExpression=Key("pk").eq("FARMER"))["Items"]
    for item in items:
        farmer = json.loads(item["payload"])
        if not farmer.get("simulated"):
            print("keep  ", farmer["id"], "(real)")
            continue
        print("remove", farmer["id"], farmer["name"], "(dry run)" if dry_run else "")
        if dry_run:
            continue
        if farmer.get("device"):
            try:
                iot.delete_thing(thingName=farmer["device"]["thing"])
            except iot.exceptions.ResourceNotFoundException:
                pass
        sensor = table.query(KeyConditionExpression=Key("pk").eq("SENSOR#" + farmer["id"]))["Items"]
        for s in sensor:
            table.delete_item(Key={"pk": s["pk"], "sk": s["sk"]})
        table.delete_item(Key={"pk": "FARMER", "sk": farmer["id"]})


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[args.index("--profile") + 1] if "--profile" in args else "bharathG", "--dry-run" in args)
