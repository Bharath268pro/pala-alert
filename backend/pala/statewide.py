"""Tonight's (or a replay night's) frost risk for every state and UT, plus state email bulletins."""

from __future__ import annotations

from pala import assessments, store
from pala.climatology import LEVEL_RANK
from pala.frost import HIGH, MODERATE, NO_DATA
from pala.states import POINTS, STATES, STATES_BY_ID

HELP_LINE = ("What to do: give a light irrigation in the evening and cover nurseries or young plants. "
             "Kisan Call Centre: 1800-180-1551. Crop insurance (PMFBY / RWBCIS): https://pmfby.gov.in. "
             "IMD advisories: https://mausam.imd.gov.in")


def tonight(night: str | None = None) -> dict:
    results = assessments.for_points([(p["lat"], p["lon"]) for _, p in POINTS], night)
    out_states: dict[str, dict] = {}
    meta = None
    for sid, p in POINTS:
        payload = results[assessments.cell_key(assessments.cell_of(p["lat"], p["lon"]))]
        meta = meta or payload
        a = payload["assessment"]
        entry = out_states.setdefault(sid, {"level": NO_DATA, "points": []})
        entry["points"].append({
            "place": p["place"], "setting": p["setting"], "lat": p["lat"], "lon": p["lon"],
            "level": a["level"], "min_temp_c": a["min_temp_c"], "min_temp_time": a["min_temp_time"],
            "irrigate_by": a["irrigate_by"], "frost_hours": len(a["frost_hours"]),
        })
        if LEVEL_RANK[a["level"]] > LEVEL_RANK[entry["level"]]:
            entry["level"] = a["level"]
    return {
        "mode": meta["mode"], "night": meta["night"], "fetched_at": meta["fetched_at"], "source": meta["source"],
        "states": out_states,
    }


def compose(state_id: str, entry: dict, mode: str, night: str) -> tuple[str, str]:
    state = STATES_BY_ID[state_id]
    tag = f"[{mode} {night}] " if mode == "REPLAY" else ""
    subject = f"{tag}Pala Alert: {entry['level']} frost risk in {state['name']['en']} tonight"
    lines = [f"{tag}Frost bulletin for {state['name']['en']} ({state['name']['hi']}), night of {night}.", ""]
    for p in sorted(entry["points"], key=lambda x: -LEVEL_RANK[x["level"]]):
        if p["level"] in (HIGH, MODERATE):
            lines.append(f"- {p['place']}: {p['level']}, lowest about {p['min_temp_c']} °C around {p['min_temp_time']}, "
                         f"irrigate before {p['irrigate_by']}.")
    lines += ["", HELP_LINE, "",
              "Forecast for representative points only, not every field. Frost rules are a heuristic."]
    return subject[:99], "\n".join(lines)


def publish(result: dict, sns, topic_arn: str) -> list[str]:
    """Publish one bulletin per HIGH/MODERATE state. Subscriptions filter on the `state` attribute."""
    sent = []
    for sid, entry in result["states"].items():
        if entry["level"] not in (HIGH, MODERATE):
            continue
        subject, message = compose(sid, entry, result["mode"], result["night"])
        sns.publish(TopicArn=topic_arn, Subject=subject, Message=message,
                    MessageAttributes={"state": {"DataType": "String", "StringValue": sid}})
        sent.append(sid)
    store.put(f"BULLETIN#{result['night']}", {
        "night": result["night"], "mode": result["mode"], "states": sent,
        "levels": {sid: e["level"] for sid, e in result["states"].items()},
    }, sk=result["mode"], ttl_days=60)
    return sent


def latest_bulletin(night: str, mode: str = "LIVE") -> dict | None:
    return store.get(f"BULLETIN#{night}", sk=mode)


def state_list() -> list[dict]:
    return [{"id": s["id"], "name": s["name"], "kind": s["kind"]} for s in STATES]
