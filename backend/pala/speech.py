"""Polly text-to-speech, cached in S3, served by presigned URL.

Polly has no Punjabi voice. Kajal (neural) reads Hindi and Indian English, so
Punjabi alerts are spoken from the Hindi text and shown in Gurmukhi.
"""

from __future__ import annotations

import hashlib
import os

import boto3

VOICE_ID = "Kajal"
POLLY_LANG = {"hi": "hi-IN", "en": "en-IN"}
URL_TTL_SECONDS = 3600
MAX_CHARS = 600

_polly = boto3.client("polly")
_s3 = boto3.client("s3")


def bucket() -> str:
    return os.environ["MEDIA_BUCKET"]


def presign(key: str) -> str:
    return _s3.generate_presigned_url(
        "get_object", Params={"Bucket": bucket(), "Key": key}, ExpiresIn=URL_TTL_SECONDS
    )


def speak(text: str, lang: str) -> str | None:
    """Return a presigned MP3 URL for `text`, or None if the language has no voice."""
    key = synthesize(text, lang)
    return presign(key) if key else None


def synthesize(text: str, lang: str) -> str | None:
    """Synthesize `text` once and return its S3 key, or None if the language has no voice."""
    polly_lang = POLLY_LANG.get(lang)
    if not polly_lang or not text:
        return None
    text = text[:MAX_CHARS]
    digest = hashlib.sha256(f"{VOICE_ID}|{polly_lang}|{text}".encode("utf-8")).hexdigest()[:32]
    key = f"audio/{digest}.mp3"
    try:
        _s3.head_object(Bucket=bucket(), Key=key)
    except _s3.exceptions.ClientError:
        audio = _polly.synthesize_speech(
            Text=text, VoiceId=VOICE_ID, Engine="neural", LanguageCode=polly_lang, OutputFormat="mp3"
        )
        _s3.put_object(
            Bucket=bucket(), Key=key, Body=audio["AudioStream"].read(), ContentType="audio/mpeg"
        )
    return key


def audio_text_lang(lang: str) -> str:
    """Language whose text is spoken aloud: Punjabi alerts are voiced in Hindi."""
    return "hi" if lang == "pa" else lang
