"""v5: phone-call alerts (Amazon Connect)."""

import json

import pytest

from handlers import alert_steps, call_response
from pala import alerts, calls, farmers


# ---------- phone numbers ----------

@pytest.mark.parametrize("raw,expected", [
    ("9876543210", "+919876543210"),
    ("+91 98765 43210", "+919876543210"),
    ("09876543210", "+919876543210"),
    ("919876543210", "+919876543210"),
    ("0091-98765-43210", "+919876543210"),
    ("+14155550123", "+14155550123"),
    ("", None),
    (None, None),
])
def test_normalise_phone(raw, expected):
    assert calls.normalise_phone(raw) == expected


@pytest.mark.parametrize("bad", ["12345", "5876543210", "+91 12345 67890", "phone", "+0123"])
def test_bad_phones_are_rejected(bad):
    with pytest.raises(calls.PhoneError):
        calls.normalise_phone(bad)


def test_phone_is_not_collected_while_calls_are_off(monkeypatch):
    monkeypatch.delenv("CALLS_ENABLED", raising=False)
    f = farmers.validate({"name": "A", "lang": "hi", "place": {"name": "X", "lat": 30.3, "lon": 78.0}, "phone": "9876543210"})
    assert f["phone"] is None


def test_farmer_phone_validated_and_never_public(monkeypatch):
    monkeypatch.setenv("CALLS_ENABLED", "true")
    f = farmers.validate({"name": "A", "lang": "hi", "place": {"name": "X", "lat": 30.3, "lon": 78.0}, "phone": "98765 43210"})
    assert f["phone"] == "+919876543210"
    with pytest.raises(farmers.FarmerError):
        farmers.validate({"name": "A", "lang": "hi", "place": {"name": "X", "lat": 30.3, "lon": 78.0}, "phone": "123"})
    view = farmers.public_view({**f, "id": "f-1", "simulated": True})
    assert "phone" not in view and "email" not in view


def test_mask():
    assert calls.mask("+919876543210") == "+91 ••••• 3210"


# ---------- call script ----------

ALERT = {
    "id": "a" * 32, "farmer": {"id": "f-1", "name": "A", "lang": "pa", "simulated": False},
    "text": "ਅੱਜ ਰਾਤ ਕੋਰਾ <ਖ਼ਤਰਾ> & ਸਿੰਚਾਈ", "spoken_text": "आज रात पाला <खतरा> & सिंचाई 9 बजे तक",
}


def test_call_script_speaks_hindi_for_punjabi_and_escapes_ssml():
    attrs = calls.call_script(ALERT)
    assert attrs["lang"] == "hi" and attrs["alert_id"] == ALERT["id"]
    assert attrs["script"].startswith("<speak>") and attrs["script"].endswith("</speak>")
    assert "&lt;खतरा&gt; &amp;" in attrs["script"]
    assert "1 दबाएँ" in attrs["script"]
    assert all(isinstance(v, str) for v in attrs.values())  # Connect attributes must be strings


def test_call_script_english():
    attrs = calls.call_script({**ALERT, "farmer": {**ALERT["farmer"], "lang": "en"}, "spoken_text": "Frost tonight."})
    assert attrs["lang"] == "en" and "press 1" in attrs["script"]


# ---------- starting calls ----------

class FakeConnect:
    def __init__(self, error=None):
        self.error, self.kwargs = error, None

    def start_outbound_voice_contact(self, **kw):
        self.kwargs = kw
        if self.error:
            raise self.error
        return {"ContactId": "c-123"}


@pytest.fixture
def connect_env(monkeypatch):
    monkeypatch.setenv("CONNECT_INSTANCE_ID", "inst")
    monkeypatch.setenv("CONNECT_FLOW_ID", "flow")
    monkeypatch.setenv("CONNECT_SOURCE_NUMBER", "+12025550100")


def test_start_call_passes_script_attributes(connect_env):
    client = FakeConnect()
    out = calls.start_call(ALERT, "+919876543210", client=client)
    assert out == {"status": "STARTED", "contact_id": "c-123"}
    assert client.kwargs["DestinationPhoneNumber"] == "+919876543210"
    assert client.kwargs["Attributes"]["alert_id"] == ALERT["id"]


def test_start_call_maps_country_block(connect_env):
    class DestinationNotAllowedException(Exception):
        pass
    out = calls.start_call(ALERT, "+919876543210", client=FakeConnect(DestinationNotAllowedException("Outbound calls to this country are not allowed")))
    assert out["status"] == "BLOCKED"
    assert "India" in out["reason"]


def test_start_call_other_failure_never_raises(connect_env):
    out = calls.start_call(ALERT, "+919876543210", client=FakeConnect(RuntimeError("throttled")))
    assert out["status"] == "FAILED"


def test_start_call_disabled_without_config(monkeypatch):
    for k in ("CONNECT_INSTANCE_ID", "CONNECT_FLOW_ID", "CONNECT_SOURCE_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    assert calls.start_call(ALERT, "+919876543210")["status"] == "DISABLED"


# ---------- confirmation (web and phone share it) ----------

class FakeSfn:
    class exceptions:
        class TaskTimedOut(Exception): pass
        class TaskDoesNotExist(Exception): pass
        class InvalidToken(Exception): pass

    def __init__(self):
        self.calls = []

    def send_task_success(self, taskToken, output):
        self.calls.append((taskToken, json.loads(output)))


@pytest.fixture
def alert_store(monkeypatch):
    db = {}

    def put(pk, item, sk=None, ttl_days=None, **extra):
        db[pk] = {"payload": json.dumps(item), **extra}

    monkeypatch.setattr(alerts.store, "put", put)
    monkeypatch.setattr(alerts.store, "get_raw", lambda pk, sk=None: db.get(pk))
    alert = {"id": "b" * 32, "night": "2026-12-20", "created_at": "2026-12-20T17:00:00", "status": "SENT",
             "mode": "REPLAY", "farmer": {"id": "f-1", "lang": "hi"}}
    put(alerts.key(alert["id"]), alert, task_token="tok-1")
    return db, alert


def test_confirm_by_phone(alert_store):
    db, alert = alert_store
    sfn = FakeSfn()
    out = alerts.confirm(alert["id"], via="phone", sfn=sfn)
    assert out["status"] == "ACKED" and out["confirmed_via"] == "phone"
    assert sfn.calls == [("tok-1", {"acked": True, "via": "phone"})]
    assert alerts.confirm(alert["id"], via="web", sfn=sfn)["status"] == "ACKED"  # idempotent
    assert len(sfn.calls) == 1


def test_call_response_confirm_and_no_answer(alert_store, monkeypatch):
    db, alert = alert_store
    sfn = FakeSfn()
    monkeypatch.setattr(alerts, "_sfn", sfn)
    event = {"Details": {"ContactData": {"Attributes": {"alert_id": alert["id"]}}, "Parameters": {"action": "no_answer"}}}
    assert call_response.handler(event, None) == {"result": "recorded"}
    assert alerts.get(alert["id"])["call"]["status"] == "NO_ANSWER"
    assert db[alerts.key(alert["id"])]["task_token"] == "tok-1"  # token kept for a later confirmation

    event["Details"]["Parameters"]["action"] = "confirm"
    assert call_response.handler(event, None) == {"result": "confirmed"}
    stored = alerts.get(alert["id"])
    assert stored["status"] == "ACKED" and stored["confirmed_via"] == "phone" and stored["call"]["status"] == "CONFIRMED"


def test_call_response_ignores_bad_events():
    assert call_response.handler({}, None) == {"result": "ignored"}
    assert call_response.handler({"Details": {"Parameters": {"action": "drop_table"}}}, None) == {"result": "ignored"}


def test_notify_survives_a_failed_call(alert_store, monkeypatch):
    db, alert = alert_store
    monkeypatch.setattr(alert_steps, "_publish", lambda *a, **k: True)
    full = {**alert, "level": "HIGH", "text": "t", "area": {"name": {"en": "Tawang"}}, "farmer": {"id": "f-1", "name": "A", "lang": "hi", "simulated": False}}
    db[alerts.key(alert["id"])]["payload"] = json.dumps(full)
    monkeypatch.setattr(alert_steps.farmers, "get", lambda fid: {"id": fid, "phone": "+919876543210"})
    monkeypatch.setattr(alert_steps.calls, "start_call", lambda a, p: {"status": "BLOCKED", "reason": "India not allow-listed"})
    out = alert_steps.notify({"alert_id": alert["id"], "taskToken": "tok-2"}, None)
    assert out["status"] == "SENT"
    stored = alerts.get(alert["id"])
    assert stored["call"]["status"] == "BLOCKED"
    assert "+91" not in json.dumps(stored)  # the number is never stored on the (link-public) alert
    assert db[alerts.key(alert["id"])]["task_token"] == "tok-2"
