"""Phone-call alerts (Amazon Connect).

The call speaks the same rules-based alert text as the email, in the neural Polly voice Kajal
(bilingual Hindi / Indian English), then asks the farmer to press 1 if they will irrigate.
No language model speaks on the call. The key press confirms the alert in the Step Functions
workflow (handlers/call_response.py).

Calling Indian numbers needs the Connect instance's country allow-list to include India (+91),
which is an AWS Support request. Until then StartOutboundVoiceContact is refused and the call
is recorded as BLOCKED; email and volunteer escalation still run.
"""

from __future__ import annotations

import os
import re
from xml.sax.saxutils import escape

INDIA_MOBILE = re.compile(r"^[6-9]\d{9}$")
E164 = re.compile(r"^\+[1-9]\d{7,14}$")

PROMPTS = {
    "hi": {
        "intro": "नमस्ते। पाला अलर्ट की ओर से ज़रूरी संदेश।",
        "ask": "अगर आप आज रात सिंचाई करेंगे, तो 1 दबाएँ। संदेश फिर से सुनने के लिए 2 दबाएँ।",
        "thanks": "धन्यवाद। आपकी पुष्टि दर्ज हो गई है। अपनी फ़सल का ध्यान रखें।",
        "bye": "हमें आपका जवाब नहीं मिला। आपके गाँव के स्वयंसेवक को बताया जाएगा।",
    },
    "en": {
        "intro": "Hello. This is an important message from Pala Alert.",
        "ask": "If you will irrigate tonight, press 1. To hear this message again, press 2.",
        "thanks": "Thank you. Your confirmation is recorded. Take care of your crop.",
        "bye": "We did not get your answer. Your village volunteer will be told.",
    },
}


class PhoneError(ValueError):
    pass


def normalise_phone(raw: str | None) -> str | None:
    """Indian mobile numbers (with or without +91 / 0) to E.164; other countries must already be E.164."""
    if raw is None or not str(raw).strip():
        return None
    digits = re.sub(r"[\s\-().]", "", str(raw))
    if digits.startswith("+"):
        if digits.startswith("+91") and not INDIA_MOBILE.match(digits[3:]):
            raise PhoneError("Indian mobile numbers have 10 digits starting with 6, 7, 8 or 9")
        if not E164.match(digits):
            raise PhoneError("phone must be an Indian mobile number or +<country code><number>")
        return digits
    if digits.startswith("0091"):
        digits = digits[4:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if not INDIA_MOBILE.match(digits):
        raise PhoneError("Indian mobile numbers have 10 digits starting with 6, 7, 8 or 9")
    return "+91" + digits


def mask(phone: str | None) -> str | None:
    return None if not phone else phone[:3] + " ••••• " + phone[-4:]


def call_lang(farmer_lang: str) -> str:
    """Polly has no Punjabi voice: Punjabi farmers hear Hindi, as on the web and in the audio file."""
    return "en" if farmer_lang == "en" else "hi"


def _ssml(*parts: str) -> str:
    return "<speak>" + '<break time="400ms"/>'.join(escape(p) for p in parts if p) + "</speak>"


def call_script(alert: dict) -> dict:
    """Contact attributes for the flow: everything the call says, prepared here and spoken by Connect."""
    lang = call_lang(alert["farmer"]["lang"])
    p = PROMPTS[lang]
    message = alert.get("spoken_text") or alert["text"]
    return {
        "alert_id": alert["id"],
        "lang": lang,
        "script": _ssml(p["intro"], message, p["ask"]),
        "repeat": _ssml(message, p["ask"]),
        "thanks": _ssml(p["thanks"]),
        "bye": _ssml(p["bye"]),
    }


def _connect():
    import boto3

    return boto3.client("connect")


def enabled() -> bool:
    return all(os.environ.get(k) for k in ("CONNECT_INSTANCE_ID", "CONNECT_FLOW_ID", "CONNECT_SOURCE_NUMBER"))


def start_call(alert: dict, phone: str, client=None) -> dict:
    """Start the outbound call. Never raises: the result says STARTED, BLOCKED or FAILED."""
    if not enabled():
        return {"status": "DISABLED", "reason": "phone calls are not configured"}
    client = client or _connect()
    try:
        result = client.start_outbound_voice_contact(
            DestinationPhoneNumber=phone,
            ContactFlowId=os.environ["CONNECT_FLOW_ID"],
            InstanceId=os.environ["CONNECT_INSTANCE_ID"],
            SourcePhoneNumber=os.environ["CONNECT_SOURCE_NUMBER"],
            Attributes=call_script(alert),
            ClientToken=alert["id"][:32] + "-call",
        )
        return {"status": "STARTED", "contact_id": result.get("ContactId")}
    except Exception as e:  # noqa: BLE001 - every failure is recorded, none may stop the alert
        name = type(e).__name__
        text = str(e)
        blocked = name == "DestinationNotAllowedException" or "not allowed" in text.lower() or "allowlist" in text.lower()
        reason = "India (+91) is not yet allow-listed for this Amazon Connect instance" if blocked and phone.startswith("+91") else text[:300]
        return {"status": "BLOCKED" if blocked else "FAILED", "reason": reason, "error": name}
