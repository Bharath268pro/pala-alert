import json
from datetime import timedelta

import pytest

from handlers import admin, api, stream_metrics
from pala import assessments, farmers, metrics, places
from pala.frost import HourReading


# ---------- places ----------

class FakeGeo:
    def __init__(self, items):
        self.items, self.kwargs = items, None

    def search_text(self, **kwargs):
        self.kwargs = kwargs
        return {"ResultItems": self.items}


def test_place_search_parses_and_filters_to_india():
    geo = FakeGeo([
        {"Title": "Mahilpur, Garhshankar, Punjab, India", "PlaceType": "District", "Position": [76.03882, 31.3682]},
        {"Title": "Nowhere", "Position": [10.0, 50.0]},          # outside India: dropped
        {"Title": "No position"},                                 # dropped
    ])
    results = places.search("Mahilpur", geo=geo)
    assert results == [{"name": "Mahilpur", "title": "Mahilpur, Garhshankar, Punjab, India",
                        "place_type": "District", "lat": 31.3682, "lon": 76.0388}]
    assert geo.kwargs["Filter"] == {"IncludeCountries": ["IND"]}
    assert geo.kwargs["BiasPosition"] == places.INDIA_CENTRE


def test_short_queries_are_not_sent():
    geo = FakeGeo([])
    assert places.search(" a ", geo=geo) == []
    assert geo.kwargs is None


# ---------- farmers ----------

GOOD = {"name": "Kuldeep Singh", "lang": "pa", "place": {"name": "Mahilpur", "title": "Mahilpur, Punjab", "lat": 31.3682, "lon": 76.0388}}


def test_farmer_validation_accepts_good_input():
    f = farmers.validate(GOOD | {"email": "kuldeep@example.com"})
    assert f["place"]["name"] == "Mahilpur"
    assert f["email"] == "kuldeep@example.com"


@pytest.mark.parametrize("bad, message", [
    (GOOD | {"name": ""}, "name"),
    (GOOD | {"name": "x" * 61}, "name"),
    (GOOD | {"lang": "fr"}, "lang"),
    (GOOD | {"place": {"lat": 51.5, "lon": -0.1}}, "India"),
    (GOOD | {"place": {"name": "x"}}, "lat"),
    (GOOD | {"email": "not-an-email"}, "email"),
])
def test_farmer_validation_rejects_bad_input(bad, message):
    with pytest.raises(farmers.FarmerError, match=message):
        farmers.validate(bad)


def test_create_subscribes_email_with_filter_policy(monkeypatch):
    saved = {}
    monkeypatch.setattr(farmers.store, "put", lambda pk, payload, sk="ITEM", **kw: saved.update({sk: payload}))
    monkeypatch.setenv("FARMER_TOPIC_ARN", "arn:aws:sns:us-east-1:1:topic")

    class FakeSns:
        def subscribe(self, **kwargs):
            self.kwargs = kwargs
            return {"SubscriptionArn": "pending confirmation"}

    sns = FakeSns()
    f = farmers.create(GOOD | {"email": "k@example.com"}, created_by="vol@example.com", sns=sns)
    assert json.loads(sns.kwargs["Attributes"]["FilterPolicy"]) == {"farmer_id": [f["id"]]}
    assert saved[f["id"]]["name"] == "Kuldeep Singh"


def test_display_area_uses_localized_names_for_seeded_areas():
    seeded = farmers.display_area({"place": {"name": "Agra", "area_id": "agra"}})
    assert seeded["name"]["hi"] == "आगरा"
    custom = farmers.display_area({"place": {"name": "Mahilpur"}})
    assert custom["name"]["pa"] == "Mahilpur"


# ---------- admin auth ----------

def admin_event(groups, method="GET", path="/admin/farmers", body=None):
    claims = {"sub": "u1", "email": "vol@example.com"}
    if groups is not None:
        claims["cognito:groups"] = groups
    return {"httpMethod": method, "path": path, "body": json.dumps(body) if body else None,
            "requestContext": {"authorizer": {"claims": claims}}}


def test_admin_rejects_missing_or_wrong_group():
    for groups in (None, "", "farmers", "[farmers]"):
        assert admin.handler(admin_event(groups), None)["statusCode"] == 403


def test_admin_accepts_volunteers_group(monkeypatch):
    monkeypatch.setattr(admin.farmers, "list_all", lambda: [{"id": "f-1", "created_at": "x"}])
    for groups in ("volunteers", "[volunteers, other]", "other,volunteers"):
        res = admin.handler(admin_event(groups), None)
        assert res["statusCode"] == 200
        assert json.loads(res["body"])["farmers"][0]["id"] == "f-1"


def test_admin_rejects_bad_farmer_id_and_bad_night():
    assert admin.handler(admin_event("volunteers", "DELETE", "/admin/farmers/../../x"), None)["statusCode"] in (400, 404)
    res = admin.handler({**admin_event("volunteers", path="/admin/alerts"), "queryStringParameters": {"night": "bad"}}, None)
    assert res["statusCode"] == 400


# ---------- per-point assessments ----------

def test_cell_of_groups_nearby_points():
    assert assessments.cell_of(31.3682, 76.0388) == assessments.cell_of(31.3701, 76.0402)
    assert assessments.cell_of(31.3682, 76.0388) != assessments.cell_of(31.53, 75.91)


def test_for_points_fetches_each_cell_once_and_caches(monkeypatch):
    mem, calls = {}, []
    monkeypatch.setattr(assessments.store, "get", lambda pk, sk="ITEM": mem.get(pk))
    monkeypatch.setattr(assessments.store, "put", lambda pk, payload, sk="ITEM", **kw: mem.__setitem__(pk, payload))
    now = assessments.now_ist()
    night = assessments.tonight(now)
    start = __import__("datetime").datetime.combine(night, __import__("datetime").time(18))
    readings = [HourReading(start + timedelta(hours=i), 10.0, 2.0, 10.0, 80.0) for i in range(15)]

    def fake_forecast(points, days=3):
        calls.append(list(points))
        return [readings for _ in points]

    monkeypatch.setattr(assessments, "forecast", fake_forecast)
    pts = [(31.3682, 76.0388), (31.3701, 76.0402), (27.17, 78.0)]
    first = assessments.for_points(pts)
    assert len(calls) == 1 and len(calls[0]) == 2          # two cells, one request
    assert first[assessments.cell_key(assessments.cell_of(*pts[0]))]["assessment"]["level"] == "LOW"
    assessments.for_points(pts)
    assert len(calls) == 1                                  # second call served from cache


# ---------- metrics ----------

def test_emf_line_format():
    line = json.loads(metrics.emf_line({"AlertsSent": 2}))
    spec = line["_aws"]["CloudWatchMetrics"][0]
    assert spec["Namespace"] == "PalaAlert"
    assert spec["Metrics"] == [{"Name": "AlertsSent", "Unit": "Count"}]
    assert line["AlertsSent"] == 2


def stream_record(pk, old_status, new_status):
    def image(status):
        return None if status is None else {"pk": {"S": pk}, "payload": {"S": json.dumps({"status": status})}}
    return {"dynamodb": {"Keys": {"pk": {"S": pk}}, "OldImage": image(old_status), "NewImage": image(new_status)}}


def test_stream_counts_only_status_changes_on_alerts():
    records = [
        stream_record("ALERT#a", "PREPARED", "SENT"),
        stream_record("ALERT#b", "SENT", "ACKED"),
        stream_record("ALERT#c", "SENT", "ESCALATED"),
        stream_record("ALERT#d", "SENT", "SENT"),          # no change
        stream_record("FARMER", None, "SENT"),             # not an alert
        stream_record("ALERT#e", None, "PREPARED"),        # not a counted status
    ]
    assert stream_metrics.counts(records) == {"AlertsSent": 1, "AlertsAcked": 1, "AlertsEscalated": 1}


# ---------- public point route ----------

def test_point_route_validates_location():
    res = api.handler({"httpMethod": "GET", "path": "/point", "queryStringParameters": {"lat": "51.5", "lon": "-0.1"}}, None)
    assert res["statusCode"] == 400
    res = api.handler({"httpMethod": "GET", "path": "/point", "queryStringParameters": {"lat": "x", "lon": "1"}}, None)
    assert res["statusCode"] == 400


def test_places_route_needs_two_characters():
    res = api.handler({"httpMethod": "GET", "path": "/places", "queryStringParameters": {"q": "a"}}, None)
    assert res["statusCode"] == 400
