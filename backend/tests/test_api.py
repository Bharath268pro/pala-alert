import json

import pytest

from handlers import api


def call(method, path, body=None, query=None):
    event = {
        "httpMethod": method,
        "path": path,
        "queryStringParameters": query,
        "body": json.dumps(body) if body is not None else None,
    }
    response = api.handler(event, None)
    return response["statusCode"], json.loads(response["body"])


def test_areas_route_with_and_without_api_prefix(monkeypatch):
    seeded = [{"id": "f-1", "name": "A", "lang": "hi", "place": {}, "simulated": True, "email": "secret@example.com"}]
    monkeypatch.setattr(api.farmers, "list_all", lambda: seeded)
    for path in ("/areas", "/api/areas"):
        status, body = call("GET", path)
        assert status == 200
        assert len(body["areas"]) == 9
        assert all(f["simulated"] for f in body["farmers"])
        assert "email" not in body["farmers"][0]          # contact details never public


def test_unknown_route_is_404():
    status, body = call("GET", "/api/nope")
    assert status == 404


def test_invalid_lang_is_rejected():
    status, body = call("POST", "/api/ask", {"area": "agra", "lang": "fr", "question": "x"})
    assert status == 400
    assert "lang" in body["error"]


def test_unknown_area_is_rejected():
    status, _ = call("POST", "/api/speak", {"area": "atlantis", "lang": "hi"})
    assert status == 400


def test_bad_date_is_rejected():
    status, body = call("GET", "/api/night", query={"date": "16-12-2024"})
    assert status == 400


def test_bad_id_is_rejected():
    status, _ = call("GET", "/api/alerts/../../etc")
    assert status in (400, 404)
    status, _ = call("POST", "/api/alerts/not-a-hex-id/ack")
    assert status == 400


def test_invalid_json_body():
    response = api.handler({"httpMethod": "POST", "path": "/api/ask", "body": "{oops"}, None)
    assert response["statusCode"] == 400


def test_night_route_renders_messages(monkeypatch):
    from tests.test_frost import COLD_CLEAR_CALM, make_night
    from pala.frost import assess
    from datetime import date

    a = assess(make_night(COLD_CLEAR_CALM), date(2026, 1, 10)).to_dict()
    fake_night = {
        "mode": "REPLAY", "night": "2026-01-10", "fetched_at": "2026-12-19T10:00", "source": "test",
        "areas": {area["id"]: a for area in api.AREAS},
    }
    monkeypatch.setattr(api.assessments, "for_night", lambda d: fake_night)
    status, body = call("GET", "/api/night", query={"date": "2026-01-10"})
    assert status == 200
    assert body["mode"] == "REPLAY"
    agra = body["areas"]["agra"]
    assert agra["assessment"]["level"] == "HIGH"
    assert "आगरा" in agra["messages"]["hi"]
    assert "ਆਗਰਾ" in agra["messages"]["pa"]
