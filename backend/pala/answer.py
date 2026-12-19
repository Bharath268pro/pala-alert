"""Answer a farmer's follow-up question from the night's facts only.

Bedrock (Nova Micro, behind a Guardrail) may only reword facts. Any number in
its reply must appear in the facts, otherwise we fall back to the fixed alert
text. If Bedrock is unavailable or blocks the request, the fallback is used too.
"""

from __future__ import annotations

import json
import os
import re

from pala.frost import Assessment
from pala.messages import render

MAX_QUESTION_CHARS = 500
LANG_NAMES = {"hi": "Hindi (Devanagari script)", "pa": "Punjabi (Gurmukhi script)", "en": "simple English"}

FALLBACK_SUFFIX = {
    "hi": " दूसरे सवालों के लिए अपने कृषि विज्ञान केंद्र से संपर्क करें।",
    "pa": " ਹੋਰ ਸਵਾਲਾਂ ਲਈ ਆਪਣੇ ਕ੍ਰਿਸ਼ੀ ਵਿਗਿਆਨ ਕੇਂਦਰ ਨਾਲ ਸੰਪਰਕ ਕਰੋ।",
    "en": " For other questions, contact your Krishi Vigyan Kendra.",
}

SYSTEM_PROMPT = (
    "You help a farmer understand tonight's frost risk for their field. "
    "Answer ONLY using the FACTS JSON you are given. "
    "If the question cannot be answered from the facts, say you can only help with the frost "
    "forecast and suggest contacting the local Krishi Vigyan Kendra. "
    "Never give pesticide, fertiliser, medical, loan or price advice. "
    "Never invent or change numbers; copy them exactly from the facts. "
    "Reply in {lang} in at most three short sentences."
)

_DIGITS = str.maketrans("०१२३४५६७८९੦੧੨੩੪੫੬੭੮੯", "01234567890123456789")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
# A number followed by a degree word is a temperature and must match a temperature fact.
_TEMPERATURE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:°|degrees?\b|deg\b|डिग्री|ਡਿਗਰੀ|C\b)", re.IGNORECASE)
_TEMPERATURE_FACTS = ("lowest_air_temp_c", "lowest_dew_point_c")


def facts_for(area: dict, assessment: Assessment, mode: str) -> dict:
    return {
        "area": area["name"]["en"],
        "state": area["state"],
        "crop": area["crop"],
        "night_of": assessment.night,
        "data": "historical replay" if mode == "REPLAY" else "latest forecast",
        "frost_risk": assessment.level,
        "lowest_air_temp_c": assessment.min_temp_c,
        "lowest_temp_time": assessment.min_temp_time,
        "lowest_dew_point_c": assessment.min_dew_point_c,
        "frost_prone_hours": assessment.frost_hours,
        "irrigate_by": assessment.irrigate_by or "not needed",
        "advice": "light irrigation in the evening keeps the field warmer overnight"
        if assessment.irrigate_by
        else "no action needed",
    }


def _allowed_numbers(facts: dict) -> set[str]:
    allowed: set[str] = set()

    def add_number(x: float) -> None:
        allowed.update({f"{x:g}", str(round(x)), str(int(x)), str(abs(round(x))), f"{abs(x):g}"})

    def walk(value) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            add_number(float(value))
        elif isinstance(value, str):
            for m in re.finditer(r"(\d{1,2}):(\d{2})", value):
                hour, minute = int(m.group(1)), int(m.group(2))
                allowed.update({str(hour), str(hour % 12 or 12), f"{hour:02d}", str(minute), f"{minute:02d}"})
            for m in _NUMBER.finditer(value):
                add_number(float(m.group()))
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)

    walk(facts)
    return allowed


def _temperature_numbers(facts: dict) -> set[str]:
    temps: set[str] = set()
    for key in _TEMPERATURE_FACTS:
        value = facts.get(key)
        if isinstance(value, (int, float)):
            temps.update({f"{value:g}", str(round(value)), f"{abs(value):g}", str(abs(round(value)))})
    return temps


def numbers_are_grounded(text: str, facts: dict) -> bool:
    text = text.translate(_DIGITS)
    temps = _temperature_numbers(facts)
    for m in _TEMPERATURE.finditer(text):
        if m.group(1) not in temps and m.group(1).lstrip("-") not in temps:
            return False
    allowed = _allowed_numbers(facts)
    for m in _NUMBER.finditer(text):
        token = m.group()
        if token not in allowed and token.lstrip("-") not in allowed:
            return False
    return True


def fallback(area: dict, assessment: Assessment, lang: str, reason: str) -> dict:
    return {
        "answer": render(assessment, area, lang) + FALLBACK_SUFFIX.get(lang, FALLBACK_SUFFIX["en"]),
        "answered_by": "rules_template",
        "reason": reason,
    }


def answer(question: str, area: dict, assessment: Assessment, mode: str, lang: str, bedrock=None) -> dict:
    question = (question or "").strip()[:MAX_QUESTION_CHARS]
    if not question:
        return fallback(area, assessment, lang, "empty_question")

    facts = facts_for(area, assessment, mode)
    request = {
        "modelId": os.environ.get("MODEL_ID", "amazon.nova-micro-v1:0"),
        "system": [{"text": SYSTEM_PROMPT.format(lang=LANG_NAMES.get(lang, LANG_NAMES["en"]))}],
        "messages": [{
            "role": "user",
            "content": [{"text": f"FACTS:\n{json.dumps(facts, ensure_ascii=False)}\n\nQUESTION:\n{question}"}],
        }],
        "inferenceConfig": {"maxTokens": 300, "temperature": 0.2},
    }
    guardrail_id = os.environ.get("GUARDRAIL_ID")
    if guardrail_id:
        request["guardrailConfig"] = {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": os.environ.get("GUARDRAIL_VERSION", "DRAFT"),
        }

    try:
        if bedrock is None:
            import boto3

            bedrock = boto3.client("bedrock-runtime")
        response = bedrock.converse(**request)
    except Exception as e:  # access not granted, throttling, network
        return fallback(area, assessment, lang, f"bedrock_unavailable: {type(e).__name__}")

    if response.get("stopReason") == "guardrail_intervened":
        return fallback(area, assessment, lang, "guardrail_blocked")
    text = "".join(
        part.get("text", "") for part in response["output"]["message"]["content"]
    ).strip()
    if not text:
        return fallback(area, assessment, lang, "empty_model_reply")
    if not numbers_are_grounded(text, facts):
        return fallback(area, assessment, lang, "ungrounded_number")
    return {"answer": text, "answered_by": "bedrock_nova_micro", "reason": "ok"}
