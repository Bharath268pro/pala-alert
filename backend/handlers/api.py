"""Public API for the Pala Alert web app (API Gateway REST proxy).

Routes (an optional /api prefix is stripped):
  GET  /areas                          demo areas and registered farmers (no contact details)
  GET  /night?date=YYYY-MM-DD          frost risk per demo area (LIVE tonight, or REPLAY of a past night)
  GET  /places?q=                      village search (Amazon Location Service)
  GET  /point?lat&lon&name&date        frost risk for any point in India
  POST /speak                          {area | lat,lon,name ; date?, lang}            -> alert audio URL
  POST /ask                            {area | lat,lon,name ; date?, lang, question}  -> answer from facts only
  POST /voice                          {lang}                         -> {id, upload_url} for a recording
  POST /voice/{id}/start               {lang}                         -> start Transcribe job
  GET  /voice/{id}?(area|lat,lon,name)&date&lang   transcription status; answer once complete
  GET  /alerts/{id}                    one alert (text, audio, status)
  POST /alerts/{id}/ack                farmer confirms they will irrigate
  GET  /alerts/{id}/record             frost record for an alert (snapshot of what the system knew)
  GET  /record?(area|lat,lon,name)&date  frost record for a place and night
  GET  /states/history                 frost-risk nights per state per winter (archive, precomputed)
  GET  /states/tonight?date            risk for every state and UT tonight (or a replay night)
"""

from __future__ import annotations

import json
import os
import re
import uuid

import boto3

import time

from pala import alerts, assessments, farmers, frost, leadtime, metrics, places, speech, statewide
from pala.answer import answer
from pala.frost import Assessment
from pala.messages import LANGS, render
from pala.open_meteo import OpenMeteoError
from pala.villages import AREAS, AREAS_BY_ID

TRANSCRIBE_LANG = {"hi": "hi-IN", "pa": "pa-IN", "en": "en-IN"}
ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_s3 = boto3.client("s3")
_transcribe = boto3.client("transcribe")
_sfn = boto3.client("stepfunctions")


class BadRequest(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def respond(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": os.environ.get("ALLOWED_ORIGIN", "*"),
            "Vary": "Origin",
        },
        "body": json.dumps(body, ensure_ascii=False),
    }


# ---------- input helpers ----------

def _lang(value) -> str:
    if value not in LANGS:
        raise BadRequest("lang must be one of hi, pa, en")
    return value


def _area(value) -> dict:
    if value not in AREAS_BY_ID:
        raise BadRequest("unknown area")
    return AREAS_BY_ID[value]


def _date(value) -> str | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        raise BadRequest("date must be YYYY-MM-DD")
    return value


def _id(value) -> str:
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise BadRequest("invalid id")
    return value


def _coords(params: dict) -> tuple[float, float]:
    try:
        lat, lon = float(params.get("lat")), float(params.get("lon"))
    except (TypeError, ValueError):
        raise BadRequest("lat and lon must be numbers")
    if not places.in_india(lat, lon):
        raise BadRequest("location must be in India")
    return lat, lon


def _weather(fn, *args):
    try:
        return fn(*args)
    except ValueError as e:
        raise BadRequest(str(e))
    except OpenMeteoError:
        raise BadRequest("weather data is unavailable right now, try again shortly", 503)


def _target(params: dict) -> tuple[dict, Assessment, str, str]:
    """Resolve {area} or {lat, lon, name} plus optional date into (area-like, assessment, mode, night)."""
    date_value = _date(params.get("date"))
    if params.get("area"):
        area = _area(params.get("area"))
        night = _weather(assessments.for_night, date_value)
        return area, Assessment(**night["areas"][area["id"]]), night["mode"], night["night"]
    lat, lon = _coords(params)
    name = places.short_name(str(params.get("name") or "")) or "your village"
    payload = _weather(assessments.for_point, lat, lon, date_value)
    area = {"id": None, "name": {lang: name for lang in LANGS}}
    return area, Assessment(**payload["assessment"]), payload["mode"], payload["night"]


# ---------- routes ----------

def get_areas(_query, _body):
    # Real farmers' names and villages stay private: only SIMULATED demo records are ever public.
    roster = [farmers.public_view(f) for f in farmers.list_all() if f.get("simulated")]
    return 200, {"areas": AREAS, "farmers": roster}


def get_night(query, _body):
    night = _weather(assessments.for_night, _date(query.get("date")))
    areas = {}
    for area in AREAS:
        a = Assessment(**night["areas"][area["id"]])
        areas[area["id"]] = {
            "assessment": night["areas"][area["id"]],
            "messages": {lang: render(a, area, lang) for lang in LANGS},
        }
    return 200, {k: night[k] for k in ("mode", "night", "fetched_at", "source")} | {"areas": areas}


def get_places(query, _body):
    q = str(query.get("q") or "").strip()
    if len(q) < 2:
        raise BadRequest("search needs at least 2 characters")
    return 200, {"results": places.search(q)}


def get_point(query, _body):
    area, a, mode, night = _target(query)
    return 200, {
        "mode": mode,
        "night": night,
        "name": area["name"]["en"],
        "assessment": a.to_dict(),
        "messages": {lang: render(a, area, lang) for lang in LANGS},
    }


def post_speak(_query, body):
    lang = _lang(body.get("lang"))
    area, a, _mode, _night = _target(body)
    voice_lang = speech.audio_text_lang(lang)
    text = render(a, area, voice_lang)
    return 200, {"audio_url": speech.speak(text, voice_lang), "spoken_lang": voice_lang, "text": text}


def _answer_payload(question: str, params: dict, lang: str) -> dict:
    area, a, mode, night = _target(params)
    full_area = {"state": "", "crop": "", **area}
    result = answer(question, full_area, a, mode, lang)
    if result["answered_by"] == "rules_template":
        metrics.emit(AnswersFallback=1)
    else:
        metrics.emit(AnswersBedrock=1)
    audio_url = speech.speak(result["answer"], lang) if lang in speech.POLLY_LANG else None
    return result | {"question": question, "mode": mode, "night": night, "audio_url": audio_url}


def post_ask(_query, body):
    lang = _lang(body.get("lang"))
    question = body.get("question")
    if not isinstance(question, str) or not question.strip():
        raise BadRequest("question is required")
    return 200, _answer_payload(question, body, lang)


def post_voice(_query, body):
    _lang(body.get("lang"))
    voice_id = uuid.uuid4().hex
    url = _s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": speech.bucket(), "Key": f"voice/{voice_id}.webm", "ContentType": "audio/webm"},
        ExpiresIn=300,
    )
    return 200, {"id": voice_id, "upload_url": url}


def post_voice_start(voice_id, body):
    lang = _lang(body.get("lang"))
    _transcribe.start_transcription_job(
        TranscriptionJobName=f"pala-{voice_id}",
        LanguageCode=TRANSCRIBE_LANG[lang],
        MediaFormat="webm",
        Media={"MediaFileUri": f"s3://{speech.bucket()}/voice/{voice_id}.webm"},
        OutputBucketName=speech.bucket(),
        OutputKey=f"transcripts/{voice_id}.json",
    )
    return 202, {"id": voice_id, "status": "IN_PROGRESS"}


def get_voice(voice_id, query):
    lang = _lang(query.get("lang"))
    try:
        job = _transcribe.get_transcription_job(TranscriptionJobName=f"pala-{voice_id}")["TranscriptionJob"]
    except _transcribe.exceptions.BadRequestException:
        raise BadRequest("no such recording", 404)
    status = job["TranscriptionJobStatus"]
    if status == "FAILED":
        return 200, {"status": "FAILED", "reason": job.get("FailureReason", "")}
    if status != "COMPLETED":
        return 200, {"status": status}

    obj = _s3.get_object(Bucket=speech.bucket(), Key=f"transcripts/{voice_id}.json")
    transcripts = json.loads(obj["Body"].read())["results"]["transcripts"]
    question = " ".join(t["transcript"] for t in transcripts).strip()
    if not question:
        return 200, {"status": "COMPLETED", "question": "", "answer": None}
    return 200, {"status": "COMPLETED"} | _answer_payload(question, query, lang)


def get_alert(alert_id, _body):
    alert = alerts.get(alert_id)
    if not alert:
        raise BadRequest("alert not found", 404)
    alert["audio_url"] = speech.presign(alert["audio_key"]) if alert.get("audio_key") else None
    return 200, alert


def post_ack(alert_id, _body):
    item = alerts.get_raw(alert_id)
    if not item:
        raise BadRequest("alert not found", 404)
    alert = json.loads(item["payload"])
    if alert["status"] == "ACKED":
        return 200, alert
    if alert["status"] == "ESCALATED":
        raise BadRequest("this alert was already passed to the village volunteer", 410)
    token = item.get("task_token")
    if not token:
        raise BadRequest("alert is not waiting for a reply yet, try again in a moment", 409)
    try:
        _sfn.send_task_success(taskToken=token, output=json.dumps({"acked": True}))
    except (_sfn.exceptions.TaskTimedOut, _sfn.exceptions.TaskDoesNotExist, _sfn.exceptions.InvalidToken):
        raise BadRequest("this alert has expired", 410)
    now = assessments.now_ist()
    alert["status"] = "ACKED"
    alert["acked_at"] = now.isoformat(timespec="seconds")
    if alert.get("mode") == "LIVE" and alert.get("assessment"):
        alert["lead_hours_confirmed"] = leadtime.lead_hours(leadtime.first_risk_time(alert["assessment"]), now)
        metrics.emit_value("ConfirmLeadHours", alert["lead_hours_confirmed"])
    alerts.save(alert)
    return 200, alert


# ---------- frost records ----------

THRESHOLDS = {
    "frost_prone_hour": f"2 m air at or below {frost.FROST_AIR_TEMP_C} °C, cloud at or below "
                        f"{frost.CLEAR_SKY_MAX_CLOUD_PCT:g} %, wind at or below {frost.CALM_MAX_WIND_KMH:g} km/h",
    "high": f"lowest air at or below {frost.SEVERE_AIR_TEMP_C} °C with at least {frost.HIGH_RISK_MIN_HOURS} frost-prone hours",
    "moderate": f"lowest air at or below {frost.FROST_AIR_TEMP_C} °C with a frost-prone hour, or at or below {frost.SEVERE_AIR_TEMP_C} °C",
    "night_window": "18:00 to 08:00 IST",
}
NOTICE = ("This record shows forecast or reanalysis weather data for the place and night, assessed with Pala Alert's "
          "frost rules. It is not an official document, an insurance claim or proof of crop damage. "
          "Check PMFBY / RWBCIS terms with your insurer or agriculture office.")


def _record(place: dict, assessment: dict, mode: str, night: str, source: str, fetched_at: str, alert: dict | None = None):
    record = {
        "kind": "alert" if alert else "place",
        "generated_at": assessments.now_ist().isoformat(timespec="minutes"),
        "place": place, "night": night, "mode": mode, "source": source, "fetched_at": fetched_at,
        "assessment": assessment, "thresholds": THRESHOLDS, "notice": NOTICE,
        "first_risk_time": (lambda t: t.isoformat(timespec="minutes") if t else None)(leadtime.first_risk_time(assessment)),
    }
    if alert:
        record["alert"] = {k: alert.get(k) for k in (
            "id", "status", "created_at", "sent_at", "acked_at", "escalated_at", "lead_hours_sent",
            "lead_hours_confirmed", "planned_lead_hours", "pump_requested", "pump_until", "sensor")}
        record["farmer"] = {k: alert["farmer"][k] for k in ("name", "simulated")}
    return record


def get_alert_record(alert_id, _query):
    alert = alerts.get(alert_id)
    if not alert:
        raise BadRequest("alert not found", 404)
    place = {"name": alert["area"]["name"]["en"], **{k: alert.get("place", {}).get(k) for k in ("title", "lat", "lon")}}
    if alert.get("assessment"):
        return 200, _record(place, alert["assessment"], alert["mode"], alert["night"],
                            alert.get("source", ""), alert.get("fetched_at", ""), alert)
    # Older alerts (before snapshots): recompute from the archive or forecast.
    payload = _weather(assessments.for_point, place["lat"], place["lon"], alert["night"] if alert["mode"] == "REPLAY" else None)
    return 200, _record(place, payload["assessment"], payload["mode"], payload["night"],
                        payload["source"], payload["fetched_at"], alert)


def get_record(query, _body):
    date_value = _date(query.get("date"))
    if query.get("area"):
        area = _area(query.get("area"))
        lat, lon, name, title = area["lat"], area["lon"], area["name"]["en"], f"{area['name']['en']} (district centre), {area['state']}"
    else:
        lat, lon = _coords(query)
        name = places.short_name(str(query.get("name") or "")) or "Selected place"
        title = str(query.get("title") or name)[:200]
    payload = _weather(assessments.for_point, lat, lon, date_value)
    return 200, _record({"name": name, "title": title, "lat": lat, "lon": lon}, payload["assessment"],
                        payload["mode"], payload["night"], payload["source"], payload["fetched_at"])


# ---------- all-India ----------

_history_cache: dict = {"at": 0.0, "body": None}


def get_states_history(_query, _body):
    if _history_cache["body"] is None or time.time() - _history_cache["at"] > 600:
        try:
            obj = _s3.get_object(Bucket=speech.bucket(), Key="stats/state-frost.json")
        except _s3.exceptions.NoSuchKey:
            raise BadRequest("statistics are being prepared, try again in a few minutes", 503)
        _history_cache.update(at=time.time(), body=json.loads(obj["Body"].read()))
    return 200, _history_cache["body"]


def get_states_tonight(query, _body):
    result = _weather(statewide.tonight, _date(query.get("date")))
    return 200, result | {"state_list": statewide.state_list()}


# ---------- router ----------

def route(method: str, path: str, query: dict, body: dict):
    if path.startswith("/api/") or path == "/api":
        path = path[4:] or "/"
    parts = [p for p in path.split("/") if p]

    if method == "GET" and parts == ["areas"]:
        return get_areas(query, body)
    if method == "GET" and parts == ["night"]:
        return get_night(query, body)
    if method == "GET" and parts == ["places"]:
        return get_places(query, body)
    if method == "GET" and parts == ["point"]:
        return get_point(query, body)
    if method == "POST" and parts == ["speak"]:
        return post_speak(query, body)
    if method == "POST" and parts == ["ask"]:
        return post_ask(query, body)
    if method == "POST" and parts == ["voice"]:
        return post_voice(query, body)
    if method == "POST" and len(parts) == 3 and parts[0] == "voice" and parts[2] == "start":
        return post_voice_start(_id(parts[1]), body)
    if method == "GET" and len(parts) == 2 and parts[0] == "voice":
        return get_voice(_id(parts[1]), query)
    if method == "GET" and len(parts) == 2 and parts[0] == "alerts":
        return get_alert(_id(parts[1]), body)
    if method == "POST" and len(parts) == 3 and parts[0] == "alerts" and parts[2] == "ack":
        return post_ack(_id(parts[1]), body)
    if method == "GET" and len(parts) == 3 and parts[0] == "alerts" and parts[2] == "record":
        return get_alert_record(_id(parts[1]), query)
    if method == "GET" and parts == ["record"]:
        return get_record(query, body)
    if method == "GET" and parts == ["states", "history"]:
        return get_states_history(query, body)
    if method == "GET" and parts == ["states", "tonight"]:
        return get_states_tonight(query, body)
    raise BadRequest("route not found", 404)


def handler(event, _context):
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return respond(204, {})
    try:
        body = json.loads(event["body"]) if event.get("body") else {}
        if not isinstance(body, dict):
            raise BadRequest("body must be a JSON object")
        status, payload = route(method, event.get("path", "/"), event.get("queryStringParameters") or {}, body)
        return respond(status, payload)
    except BadRequest as e:
        return respond(e.status, {"error": str(e)})
    except json.JSONDecodeError:
        return respond(400, {"error": "body must be valid JSON"})
    except Exception as e:  # log and hide internals
        print(json.dumps({"level": "ERROR", "error": repr(e), "path": event.get("path")}))
        return respond(500, {"error": "internal error"})
