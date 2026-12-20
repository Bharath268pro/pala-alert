"""Read-only AWS calls that feed the video's AWS scenes (no console login needed).

- CloudWatch: every metric widget of the PalaAlert dashboard rendered by GetMetricWidgetImage, plus alarm states
- Step Functions: state names and real recent executions (status, states visited, timings)
- IoT Core: telemetry rule SQL, one farm's device shadow and latest sensor reading
No ARNs, account ids, emails or phone numbers are written.
Usage: python demo/aws_views.py [--profile bharathG]
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key

HERE = Path(__file__).resolve().parent
DATA = HERE / "pages" / "data"
REGION = "us-east-1"
IST = timezone(timedelta(hours=5, minutes=30))
WIDGET_KEYS = {"metrics", "view", "stacked", "title", "yAxis", "region", "period", "stat"}
SKIP = {"Phone-call alerts (Amazon Connect)", "Farmer questions: Bedrock vs fixed rules message"}


def ist(ts) -> str:
    return ts.astimezone(IST).strftime("%H:%M:%S")


def cloudwatch(s) -> dict:
    cw = s.client("cloudwatch")
    body = json.loads(cw.get_dashboard(DashboardName="PalaAlert")["DashboardBody"])
    widgets = []
    for i, w in enumerate(x for x in body["widgets"] if x["type"] == "metric"):
        p = {k: v for k, v in w["properties"].items() if k in WIDGET_KEYS}
        if p.get("title") in SKIP:
            continue
        single = p.get("view") == "singleValue"
        p.update({"start": "-PT24H", "width": 900 if not single else 600, "height": 420 if not single else 260,
                  "timezone": "+0530"})
        if single:
            p["view"] = "singleValue"
        name = f"cw-{i:02d}.png"
        try:
            png = cw.get_metric_widget_image(MetricWidget=json.dumps(p), OutputFormat="png")["MetricWidgetImage"]
        except Exception as e:  # e.g. a view this API can't draw: draw it as a time series
            p["view"] = "timeSeries"
            png = cw.get_metric_widget_image(MetricWidget=json.dumps(p), OutputFormat="png")["MetricWidgetImage"]
            print("redrew", p.get("title"), "as timeSeries:", type(e).__name__)
        (DATA / name).write_bytes(png)
        widgets.append({"file": name, "title": p.get("title", ""), "single": single})
        print("widget", name, p.get("title"), len(png), "bytes")
    alarms = [{"name": a["AlarmName"], "state": a["StateValue"]}
              for a in cw.describe_alarms(AlarmNamePrefix="pala-alert")["MetricAlarms"]]
    return {"widgets": widgets, "alarms": alarms}


def stepfunctions(s) -> dict:
    sfn = s.client("stepfunctions")
    arn = next(m["stateMachineArn"] for m in sfn.list_state_machines()["stateMachines"] if m["name"] == "pala-alert-farmer-alert")
    states = list(json.loads(sfn.describe_state_machine(stateMachineArn=arn)["definition"])["States"].keys())
    runs = []
    for ex in sfn.list_executions(stateMachineArn=arn, maxResults=12)["executions"]:
        hist = sfn.get_execution_history(executionArn=ex["executionArn"], maxResults=200)["events"]
        visited = [e["stateEnteredEventDetails"]["name"] for e in hist if e["type"].endswith("StateEntered")]
        runs.append({
            "name": ex["name"][:48], "status": ex["status"], "start": ist(ex["startDate"]),
            "seconds": round(((ex.get("stopDate") or ex["startDate"]) - ex["startDate"]).total_seconds()),
            "visited": visited,
        })
    return {"states": states, "runs": runs}


def iot(s, table_name: str) -> dict:
    iot_c = s.client("iot")
    rule = iot_c.get_topic_rule(ruleName="pala_farm_telemetry")["rule"]
    endpoint = iot_c.describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
    data = s.client("iot-data", endpoint_url=f"https://{endpoint}")
    table = s.resource("dynamodb").Table(table_name)
    farms = [json.loads(i["payload"]) for i in table.query(KeyConditionExpression=Key("pk").eq("FARMER"))["Items"]]
    out = {"sql": rule["sql"], "farms": []}
    for f in farms:
        if not f.get("device"):
            continue
        try:
            shadow = json.loads(data.get_thing_shadow(thingName=f["device"]["thing"])["payload"].read())["state"]
        except Exception:
            shadow = {}
        latest = table.get_item(Key={"pk": "SENSOR#" + f["id"], "sk": "LATEST"}).get("Item")
        reading = json.loads(latest["payload"]) if latest else None
        if reading:
            reading = {k: reading[k] for k in ("air_c", "leaf_c", "rh_pct", "wind_kmh", "source", "ts") if k in reading}
            reading["at"] = datetime.fromtimestamp(reading.pop("ts"), IST).strftime("%H:%M IST")
        out["farms"].append({"village": f["place"]["name"], "thing": f["device"]["thing"], "auto": f["device"].get("auto_irrigation"),
                             "reading": reading, "shadow": {k: shadow.get(k) for k in ("desired", "reported") if shadow.get(k)}})
    return out


def main(profile: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    s = boto3.Session(profile_name=profile, region_name=REGION)
    outputs = json.loads((HERE.parent / "cdk-outputs.json").read_text(encoding="utf-8"))["PalaAlert"]
    views = {"rendered_at": datetime.now(IST).strftime("%d %b %Y, %H:%M IST"),
             "cloudwatch": cloudwatch(s), "stepfunctions": stepfunctions(s), "iot": iot(s, outputs["DataTable"])}
    text = json.dumps(views, indent=1, ensure_ascii=False, default=str)
    assert "arn:aws" not in text and "@" not in text, "views must not contain ARNs or emails"
    (DATA / "views.js").write_text("window.VIEWS = " + text + ";", encoding="utf-8")
    print(json.dumps({"alarms": views["cloudwatch"]["alarms"], "runs": [(r["status"], r["visited"][-1:] ) for r in views["stepfunctions"]["runs"]],
                      "iot": [(f["village"], f["reading"], f["shadow"]) for f in views["iot"]["farms"]]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[args.index("--profile") + 1] if "--profile" in args else "bharathG")
