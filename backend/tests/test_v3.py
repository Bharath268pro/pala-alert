import json
from datetime import date, datetime, timedelta

import pytest

from handlers import admin, api, climatology as clim_handler, sensor_ingest
from pala import climatology, leadtime, places, sensors, statewide
from pala.frost import HIGH, LOW, MODERATE, HourReading, assess
from pala.states import POINTS, STATES, STATES_BY_ID
from tests.test_frost import COLD_CLEAR_CALM, make_night


# ---------- states ----------

def test_every_state_and_ut_is_covered_and_in_india():
    assert len(STATES) == 36
    assert sum(s["kind"] == "state" for s in STATES) == 28
    assert sum(s["kind"] == "ut" for s in STATES) == 8
    for s in STATES:
        assert s["points"], s["id"]
        assert s["name"]["en"] and s["name"]["hi"]
    for _, p in POINTS:
        assert places.in_india(p["lat"], p["lon"]), p
    assert len({s["id"] for s in STATES}) == 36


# ---------- climatology ----------

def series_for_winter(start_year, cold_nights):
    """Hourly series 1 Dec 00:00 -> 1 Mar 23:00; listed nights are clear, calm and freezing."""
    start = datetime(start_year, 12, 1)
    end = datetime(start_year + 1, 3, 2)
    out, t = [], start
    while t < end:
        night = (t - timedelta(hours=18)).date() if t.hour < 18 else t.date()
        cold = night in cold_nights and (t.hour >= 22 or t.hour <= 6)
        out.append(HourReading(t, -1.0 if cold else 9.0, -4.0, 2.0, 0.0))
        t += timedelta(hours=1)
    return out


def test_summarise_counts_state_nights_once_and_by_month():
    state = {"id": "PB", "points": [{"place": "A", "lat": 30.0, "lon": 75.0, "setting": "farm"},
                                    {"place": "B", "lat": 31.0, "lon": 75.5, "setting": "farm"}]}
    cold = {date(2024, 12, 16), date(2025, 1, 10), date(2025, 1, 11)}
    series = {("PB", "A"): series_for_winter(2024, cold), ("PB", "B"): series_for_winter(2024, {date(2024, 12, 16)})}
    s = climatology.summarise([state], series, 2024)
    pb = s["states"]["PB"]
    assert s["complete"] is True
    assert pb["high"] == 3                          # 16 Dec counted once even though both points froze
    assert pb["by_month"] == {"Dec": 1, "Jan": 2, "Feb": 0}
    assert pb["coldest"]["min_temp_c"] == -1.0
    assert {p["place"]: p["high"] for p in pb["points"]} == {"A": 3, "B": 1}


def test_winters_to_build():
    assert clim_handler.winters_to_build(date(2026, 12, 19)) == [2022, 2023, 2024, 2025, 2026]
    assert clim_handler.winters_to_build(date(2026, 12, 3)) == [2022, 2023, 2024, 2025]
    assert clim_handler.winters_to_build(date(2026, 6, 1)) == [2022, 2023, 2024, 2025]


def test_winter_nights_partial():
    nights = climatology.winter_nights(2026, last_night=date(2026, 12, 12))
    assert nights[0] == date(2026, 12, 1) and nights[-1] == date(2026, 12, 12)
    assert len(climatology.winter_nights(2023)) == 91      # Feb 2024 is a leap month


# ---------- state bulletins ----------

class FakeSns:
    def __init__(self):
        self.published = []

    def publish(self, **kw):
        self.published.append(kw)


def test_bulletins_only_for_risky_states(monkeypatch):
    saved = {}
    monkeypatch.setattr(statewide.store, "put", lambda pk, payload, sk="ITEM", **kw: saved.update({(pk, sk): payload}))
    point = lambda level: {"place": "X", "setting": "farm", "lat": 30, "lon": 75, "level": level,
                           "min_temp_c": 1.0, "min_temp_time": "05:00", "irrigate_by": "21:00", "frost_hours": 4}
    result = {"mode": "LIVE", "night": "2026-12-19", "states": {
        "PB": {"level": HIGH, "points": [point(HIGH)]},
        "HR": {"level": MODERATE, "points": [point(MODERATE)]},
        "KL": {"level": LOW, "points": [point(LOW)]},
    }}
    sns = FakeSns()
    sent = statewide.publish(result, sns, "arn:topic")
    assert sent == ["PB", "HR"]
    assert sns.published[0]["MessageAttributes"]["state"]["StringValue"] == "PB"
    assert "1800-180-1551" in sns.published[0]["Message"]
    assert saved[("BULLETIN#2026-12-19", "LIVE")]["states"] == ["PB", "HR"]


def test_replay_bulletins_are_labelled():
    entry = {"level": HIGH, "points": [{"place": "Shimla", "level": HIGH, "min_temp_c": -2.0, "min_temp_time": "06:00", "irrigate_by": "19:00"}]}
    subject, message = statewide.compose("HP", entry, "REPLAY", "2024-12-24")
    assert subject.startswith("[REPLAY 2024-12-24]")
    assert "Himachal Pradesh" in message and "हिमाचल प्रदेश" in message


# ---------- sensors ----------

NOW = 1_800_000_000


def test_validate_reading():
    r = sensors.validate_reading({"ts": NOW, "air_c": "1.24", "leaf_c": -1, "rh_pct": 90}, "f-harjit", NOW * 1000)
    assert r == {"farmer_id": "f-harjit", "received_ms": NOW * 1000, "ts": NOW, "air_c": 1.2, "leaf_c": -1.0, "rh_pct": 90.0, "source": "SENSOR"}
    for bad in ({"air_c": 99}, {"leaf_c": 1}, {"air_c": "x"}, {"air_c": 1, "rh_pct": 120}):
        with pytest.raises(sensors.ReadingError):
            sensors.validate_reading(bad, "f-harjit", NOW * 1000)
    with pytest.raises(sensors.ReadingError):
        sensors.validate_reading({"air_c": 1}, "../etc", NOW * 1000)


def test_sensor_raises_low_to_high_but_never_lowers():
    low = assess(make_night([12] * 15), date(2026, 1, 10))
    assert low.level == LOW
    frost_reading = {"ts": NOW - 300, "air_c": 1.5, "leaf_c": -1.0, "rh_pct": 92}
    raised = sensors.adjust_with_sensor(low, frost_reading, NOW, datetime(2026, 1, 10, 22, 0))
    assert raised.level == HIGH
    assert "sensor_confirms_frost" in raised.reasons
    assert raised.irrigate_by == "22:30"

    high = assess(make_night(COLD_CLEAR_CALM), date(2026, 1, 10))
    warm_reading = {"ts": NOW - 60, "air_c": 9.0, "leaf_c": 8.0, "rh_pct": 50}
    assert sensors.adjust_with_sensor(high, warm_reading, NOW, datetime(2026, 1, 10, 22)).level == HIGH


def test_stale_sensor_reading_is_ignored():
    low = assess(make_night([12] * 15), date(2026, 1, 10))
    old = {"ts": NOW - 3 * 3600, "air_c": 0.5, "leaf_c": -2.0}
    assert sensors.adjust_with_sensor(low, old, NOW, datetime(2026, 1, 10, 22)).level == LOW


def test_sensor_ingest_rejects_unknown_farmer(monkeypatch):
    monkeypatch.setattr(sensor_ingest.farmers, "get", lambda fid: None)
    res = sensor_ingest.handler({"farmer_id": "f-nobody", "air_c": 1, "received_ms": NOW * 1000}, None)
    assert res["stored"] is False


# ---------- lead time ----------

def test_lead_time_from_first_frost_hour():
    a = assess(make_night(COLD_CLEAR_CALM), date(2026, 1, 10)).to_dict()
    first = leadtime.first_risk_time(a)
    assert first == datetime(2026, 1, 10, 22, 0)
    assert leadtime.lead_hours(first, datetime(2026, 1, 10, 17, 0)) == 5.0
    assert leadtime.lead_hours(first, datetime(2026, 1, 10, 23, 30)) == -1.5     # late
    assert leadtime.planned_lead_hours(a, "2026-01-10") == 5.0


def test_lead_time_falls_back_to_coldest_hour():
    a = assess(make_night([9, 8, 7, 6, 5, 5, 5, 5, 5, 5, 4.5, 4.2, 4.4, 5, 6], cloud=90), date(2026, 1, 10)).to_dict()
    assert a["frost_hours"] == []
    assert leadtime.first_risk_time(a) == datetime(2026, 1, 11, 5, 0)


# ---------- records + routes ----------

def call(method, path, query=None, body=None):
    res = api.handler({"httpMethod": method, "path": path, "queryStringParameters": query,
                       "body": json.dumps(body) if body is not None else None}, None)
    return res["statusCode"], json.loads(res["body"])


def test_alert_record_uses_snapshot(monkeypatch):
    a = assess(make_night(COLD_CLEAR_CALM), date(2026, 1, 10)).to_dict()
    alert = {"id": "a" * 32, "status": "ACKED", "mode": "REPLAY", "night": "2026-01-10", "assessment": a,
             "source": "archive", "fetched_at": "2026-12-19T10:00", "farmer": {"name": "Harjit", "simulated": True},
             "area": {"name": {"en": "Hoshiarpur"}}, "place": {"title": "Hoshiarpur", "lat": 31.5, "lon": 75.9},
             "planned_lead_hours": 5.0}
    monkeypatch.setattr(api.alerts, "get", lambda alert_id: alert)
    status, body = call("GET", "/alerts/" + "a" * 32 + "/record")
    assert status == 200
    assert body["assessment"]["level"] == "HIGH"
    assert body["alert"]["planned_lead_hours"] == 5.0
    assert "not an official document" in body["notice"]
    assert body["first_risk_time"] == "2026-01-10T22:00"


def test_record_route_validates_location():
    status, _ = call("GET", "/record", {"lat": "51", "lon": "0"})
    assert status == 400


def test_states_tonight_route(monkeypatch):
    fake = {"mode": "LIVE", "night": "2026-12-19", "fetched_at": "x", "source": "y", "states": {"PB": {"level": "LOW", "points": []}}}
    monkeypatch.setattr(api.statewide, "tonight", lambda night: fake)
    status, body = call("GET", "/states/tonight")
    assert status == 200 and body["states"]["PB"]["level"] == "LOW"
    assert len(body["state_list"]) == 36


# ---------- admin: bulletins + devices ----------

def admin_call(method, path, body=None):
    event = {"httpMethod": method, "path": path, "body": json.dumps(body) if body is not None else None,
             "requestContext": {"authorizer": {"claims": {"cognito:groups": "volunteers", "email": "v@example.com"}}}}
    res = admin.handler(event, None)
    return res["statusCode"], json.loads(res["body"])


def test_bulletin_subscription_validation(monkeypatch):
    monkeypatch.setenv("STATE_BULLETIN_TOPIC_ARN", "arn:aws:sns:us-east-1:1:b")
    calls = []
    monkeypatch.setattr(admin._sns, "subscribe", lambda **kw: calls.append(kw) or {})
    assert admin_call("POST", "/admin/bulletins", {"state": "XX", "email": "a@b.co"})[0] == 400
    assert admin_call("POST", "/admin/bulletins", {"state": "PB", "email": "nope"})[0] == 400
    status, body = admin_call("POST", "/admin/bulletins", {"state": "PB", "email": "vol@example.com"})
    assert status == 201
    assert json.loads(calls[0]["Attributes"]["FilterPolicy"]) == {"state": ["PB"]}


def test_device_requires_boolean_and_existing_farmer(monkeypatch):
    monkeypatch.setattr(admin.farmers, "get", lambda fid: None)
    assert admin_call("POST", "/admin/farmers/f-nobody/device", {"auto_irrigation": True})[0] == 404
    monkeypatch.setattr(admin.farmers, "get", lambda fid: {"id": fid})
    assert admin_call("POST", "/admin/farmers/f-harjit/device", {"auto_irrigation": "yes"})[0] == 400
