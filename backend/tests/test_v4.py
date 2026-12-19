"""v4: live data after midnight, reading source labels, cloud virtual sensor."""

import json
from datetime import date, datetime, timedelta

import pytest

from handlers import virtual_sensor
from pala import devices, open_meteo, sensors
from pala.frost import HIGH, LOW, NO_DATA, HourReading, assess
from tests.test_frost import COLD_CLEAR_CALM

NOW = 1_768_000_000


def _forecast_from_yesterday(night: date) -> list[HourReading]:
    """What forecast(past_days=1) returns: hourly from 00:00 the day of `night` onward."""
    start = datetime.combine(night, datetime.min.time())
    temps = [10.0] * 18 + COLD_CLEAR_CALM + [6.0] * 30
    return [HourReading(start + timedelta(hours=i), t, -2.0, 3.0, 10.0) for i, t in enumerate(temps)]


def test_night_still_assessed_after_midnight():
    night = date(2026, 12, 19)
    now = datetime(2026, 12, 20, 1, 7)  # 01:07 IST: still inside the 19 Dec night
    a = assess(_forecast_from_yesterday(night), night, fetched_at=now, now=now)
    assert a.level == HIGH


def test_without_last_evening_the_night_has_no_data():
    night = date(2026, 12, 19)
    readings = [r for r in _forecast_from_yesterday(night) if r.time >= datetime(2026, 12, 20)]
    assert assess(readings, night).level == NO_DATA


def test_forecast_asks_for_yesterday(monkeypatch):
    seen = {}
    monkeypatch.setattr(open_meteo, "_get", lambda url, params, timeout=15: seen.update(params) or {"hourly": {}})
    open_meteo.forecast([(30.0, 75.0)])
    assert seen["past_days"] == 1


def test_reading_source_kept_and_checked():
    r = sensors.validate_reading({"ts": NOW, "air_c": 1, "source": "VIRTUAL"}, "f-abc", NOW * 1000)
    assert r["source"] == "VIRTUAL"
    with pytest.raises(sensors.ReadingError):
        sensors.validate_reading({"air_c": 1, "source": "FAKE"}, "f-abc", NOW * 1000)


def test_virtual_reading_reason_is_labelled():
    low = assess([HourReading(datetime(2026, 1, 10, 18) + timedelta(hours=i), 12, -2, 3, 10) for i in range(15)], date(2026, 1, 10))
    assert low.level == LOW
    reading = {"ts": NOW - 60, "air_c": -4.0, "leaf_c": -5.5, "rh_pct": 82, "source": "VIRTUAL"}
    raised = sensors.adjust_with_sensor(low, reading, NOW, datetime(2026, 1, 10, 23))
    assert raised.level == HIGH
    assert "virtual_sensor_confirms_frost" in raised.reasons
    assert "sensor_confirms_frost" not in raised.reasons


def test_build_reading_maps_open_meteo_current():
    cur = {"time": "2026-12-20T01:00", "temperature_2m": -4.0, "relative_humidity_2m": 82,
           "wind_speed_10m": 3.4, "soil_temperature_0cm": -5.5}
    assert virtual_sensor.build_reading(cur, NOW) == {
        "ts": NOW, "source": "VIRTUAL", "air_c": -4.0, "leaf_c": -5.5, "rh_pct": 82, "wind_kmh": 3.4}
    assert virtual_sensor.build_reading({"relative_humidity_2m": 80}, NOW) is None
    # the payload passes the same validation a real device's would
    assert sensors.validate_reading(virtual_sensor.build_reading(cur, NOW), "f-abc", NOW * 1000)["leaf_c"] == -5.5


def test_pump_follows_shadow_until_time():
    on = {"desired": {"pump": "ON", "until": "2026-12-21T08:00"}, "reported": {}}
    assert devices.pump_to_report(on, "2026-12-20T22:00") == "ON"
    assert devices.pump_to_report({**on, "reported": {"pump": "ON"}}, "2026-12-20T22:00") is None
    assert devices.pump_to_report({**on, "reported": {"pump": "ON"}}, "2026-12-21T08:30") == "OFF"
    assert devices.pump_to_report({"desired": {}, "reported": {}}, "2026-12-20T22:00") is None
    assert devices.pump_to_report(None, "2026-12-20T22:00") is None


def test_virtual_sensor_handler_publishes_for_farms_with_devices(monkeypatch):
    farms = [
        {"id": "f-aaa", "place": {"lat": 34.08, "lon": 74.8}, "device": {"thing": "farm-f-aaa"}},
        {"id": "f-bbb", "place": {"lat": 30.0, "lon": 75.0}},  # no device: skipped
    ]
    published, reported = [], []
    monkeypatch.setattr(virtual_sensor.farmers, "list_all", lambda: farms)
    monkeypatch.setattr(virtual_sensor, "current", lambda pts: [{"temperature_2m": -4.0, "soil_temperature_0cm": -5.5}])
    monkeypatch.setattr(devices, "publish_reading", lambda fid, r: published.append((fid, r)))
    monkeypatch.setattr(devices, "shadow", lambda fid: {"desired": {"pump": "ON", "until": "2999-01-01T08:00"}, "reported": {}})
    monkeypatch.setattr(devices, "report_pump", lambda fid, p: reported.append((fid, p)))
    out = virtual_sensor.handler({}, None)
    assert out == {"farms": 1, "published": 1, "pump_reports": 1}
    assert published[0][0] == "f-aaa" and published[0][1]["source"] == "VIRTUAL"
    assert reported == [("f-aaa", "ON")]


def test_real_farmers_are_never_listed_publicly(monkeypatch):
    from handlers import api
    roster = [{"id": "f-real", "name": "Real Person", "lang": "hi", "place": {"lat": 34.1, "lon": 74.8}, "email": "x@example.com"}]
    monkeypatch.setattr(api.farmers, "list_all", lambda: roster)
    status, body = api.get_areas({}, None)
    assert status == 200 and body["farmers"] == []


def test_live_no_data_is_not_served_from_cache(monkeypatch):
    from pala import assessments
    now = datetime(2026, 12, 20, 1, 20)
    night = date(2026, 12, 19)
    stale = {"mode": "LIVE", "night": "2026-12-19", "fetched_at": "2026-12-20T01:07", "cell": [34.1, 74.8],
             "assessment": {"level": "NO_DATA"}}
    monkeypatch.setattr(assessments, "now_ist", lambda: now)
    monkeypatch.setattr(assessments.store, "get", lambda key: stale)
    monkeypatch.setattr(assessments.store, "put", lambda *a, **k: None)
    monkeypatch.setattr(assessments, "forecast", lambda pts, days=3: [_forecast_from_yesterday(night)])
    out = assessments.for_point(34.1, 74.8)
    assert out["assessment"]["level"] == HIGH


class ConflictSns:
    """SNS stub where the email already has a subscription on the topic."""

    def __init__(self, policy):
        self.policy = policy
        self.set_calls, self.unsubscribed = [], []

    def subscribe(self, **kw):
        raise Exception("InvalidParameter: Subscription already exists with different attributes")

    def get_paginator(self, _name):
        sns = self

        class Pager:
            def paginate(self, TopicArn):
                return [{"Subscriptions": [{"Protocol": "email", "Endpoint": "Me@Example.com", "SubscriptionArn": "arn:sub/1"}]}]
        return Pager()

    def get_subscription_attributes(self, SubscriptionArn):
        return {"Attributes": {"FilterPolicy": json.dumps(self.policy)} if self.policy else {}}

    def set_subscription_attributes(self, SubscriptionArn, AttributeName, AttributeValue):
        self.policy = json.loads(AttributeValue)
        self.set_calls.append(self.policy)

    def unsubscribe(self, SubscriptionArn):
        self.unsubscribed.append(SubscriptionArn)


FARMER_IN = {"name": "Bharath", "lang": "en", "place": {"name": "Dehradun", "lat": 30.32, "lon": 78.03}, "email": "me@example.com"}


def _patch_store(monkeypatch):
    from pala import farmers
    saved = {}
    monkeypatch.setenv("FARMER_TOPIC_ARN", "arn:topic")
    monkeypatch.setattr(farmers.store, "put", lambda pk, item, sk=None, **k: saved.__setitem__(sk, item))
    monkeypatch.setattr(farmers.store, "get", lambda pk, sk=None: saved.get(sk))
    monkeypatch.setattr(farmers.store, "delete", lambda pk, sk=None: saved.pop(sk, None))
    return farmers


def test_same_email_joins_existing_filtered_subscription(monkeypatch):
    farmers = _patch_store(monkeypatch)
    sns = ConflictSns({"farmer_id": ["f-earlier"]})
    f = farmers.create(FARMER_IN, "volunteer", sns=sns)
    assert f["subscription_arn"] == "arn:sub/1"
    assert sns.policy == {"farmer_id": ["f-earlier", f["id"]]}
    farmers.delete(f["id"], sns=sns)
    assert sns.policy == {"farmer_id": ["f-earlier"]} and not sns.unsubscribed


def test_ops_address_without_filter_is_reused_and_never_unsubscribed(monkeypatch):
    farmers = _patch_store(monkeypatch)
    sns = ConflictSns(None)
    f = farmers.create(FARMER_IN, "volunteer", sns=sns)
    assert f["subscription_arn"] == "arn:sub/1" and not sns.set_calls
    farmers.delete(f["id"], sns=sns)
    assert not sns.unsubscribed and not sns.set_calls


def test_last_farmer_on_subscription_unsubscribes(monkeypatch):
    farmers = _patch_store(monkeypatch)
    sns = ConflictSns({"farmer_id": []})
    f = farmers.create(FARMER_IN, "volunteer", sns=sns)
    farmers.delete(f["id"], sns=sns)
    assert sns.unsubscribed == ["arn:sub/1"]
