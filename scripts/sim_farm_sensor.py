"""SIMULATED farm sensor for one farmer, talking to AWS IoT Core.

Publishes readings to pala/farms/<farmer id>/telemetry and acts as the pump controller:
if the shadow asks for desired.pump = "ON", it reports pump = "ON" back (a real device would
switch a relay). A real device would use MQTT over TLS with an X.509 certificate; this script
uses the IoT HTTPS publish API with your AWS credentials so no hardware or certificates are needed.

Usage:
  python scripts/sim_farm_sensor.py f-harjit                 # normal night readings, 3 readings 10 s apart
  python scripts/sim_farm_sensor.py f-harjit --frost         # leaf temperature below 0 °C
  python scripts/sim_farm_sensor.py f-harjit --count 1 --profile bharathG
"""

import argparse
import json
import random
import time

import boto3


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("farmer_id")
    ap.add_argument("--frost", action="store_true", help="send frost conditions (leaf below 0 °C, humid)")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--interval", type=float, default=10)
    ap.add_argument("--profile", default="bharathG")
    ap.add_argument("--region", default="us-east-1")
    args = ap.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    endpoint = session.client("iot").describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
    data = session.client("iot-data", endpoint_url=f"https://{endpoint}")
    topic = f"pala/farms/{args.farmer_id}/telemetry"
    thing = f"farm-{args.farmer_id}"

    for i in range(args.count):
        if args.frost:
            air, leaf, rh, wind = random.uniform(0.5, 1.8), random.uniform(-2.5, -0.5), random.uniform(88, 97), random.uniform(0, 4)
        else:
            air, leaf, rh, wind = random.uniform(6, 10), random.uniform(4, 8), random.uniform(60, 80), random.uniform(3, 10)
        reading = {"ts": int(time.time()), "air_c": round(air, 1), "leaf_c": round(leaf, 1),
                   "rh_pct": round(rh, 1), "wind_kmh": round(wind, 1), "device": "SIMULATED"}
        data.publish(topic=topic, qos=1, payload=json.dumps(reading).encode())
        print("published", topic, reading)

        try:
            state = json.loads(data.get_thing_shadow(thingName=thing)["payload"].read())["state"]
            desired, reported = state.get("desired", {}), state.get("reported", {})
            if desired.get("pump") and desired.get("pump") != reported.get("pump"):
                data.update_thing_shadow(thingName=thing, payload=json.dumps(
                    {"state": {"reported": {"pump": desired["pump"], "since": int(time.time()), "device": "SIMULATED"}}}).encode())
                print(f"pump -> {desired['pump']} (reason: {desired.get('reason')}, until {desired.get('until')})")
        except data.exceptions.ResourceNotFoundException:
            pass  # no shadow yet: nothing requested
        if i < args.count - 1:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
