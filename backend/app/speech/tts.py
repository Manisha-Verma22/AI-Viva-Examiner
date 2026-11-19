"""ELYSIAN's voice (text to speech).

Providers, best first (TTS_PROVIDER=auto uses the first one that is set up):
  1. elevenlabs - ElevenLabs. Most human-sounding (needs ELEVENLABS_API_KEY).
  2. openai     - OpenAI gpt-4o-mini-tts. Very natural, can be told the accent and
                  style, and fixes pronunciation well (needs OPENAI_API_KEY).
  3. google     - Google Cloud Text-to-Speech, Indian English voices with exact
                  pronunciation control and a generous free tier (GOOGLE_TTS_API_KEY).
  4. edge       - Microsoft neural voices via the `edge-tts` package. Free, no key.
  5. groq       - Groq text-to-speech (only if GROQ_TTS_MODEL and GROQ_TTS_VOICE are set).

Every text is first rewritten into clean spoken English (pronounce.py), so
"DBMS", "TCP/IP", "3NF" and "viva" are said correctly by every provider.
If none works, the browser falls back to its own built-in voice.

Generated audio is cached on disk, so repeated phrases are instant and free.
"""

import asyncio
import base64
import hashlib
import importlib.util
import json
import logging
import re
import tempfile
import urllib.request
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from ..config import settings
from .pronounce import prepare_for_speech

log = logging.getLogger("elysian.speech")

ORDER = ("elevenlabs", "openai", "google", "edge", "groq")

# Voices offered in the voice lab (all free, via edge-tts)
EDGE_VOICE_CHOICES = [
    ("en-US-AvaMultilingualNeural", "Ava (US, very natural)"),
    ("en-US-EmmaMultilingualNeural", "Emma (US, warm)"),
    ("en-US-AndrewMultilingualNeural", "Andrew (US, male)"),
    ("en-US-BrianMultilingualNeural", "Brian (US, male)"),
    ("en-US-JennyNeural", "Jenny (US)"),
    ("en-US-AriaNeural", "Aria (US)"),
    ("en-GB-SoniaNeural", "Sonia (UK)"),
    ("en-GB-LibbyNeural", "Libby (UK)"),
    ("en-IN-NeerjaNeural", "Neerja (Indian English)"),
    ("en-IN-NeerjaExpressiveNeural", "Neerja Expressive (Indian English)"),
    ("en-AU-NatashaNeural", "Natasha (Australian)"),
]

SAMPLE_TEXT = (
    "Good day. I am ELYSIAN, your AI viva examiner. "
    "Today's viva is on DBMS. "
    "Please explain the difference between 2NF and 3NF, "
    "and tell me how the TCP/IP model compares with the OSI model."
)

def openai_style() -> str:
    return (
        "Speak as ELYSIAN, a courteous, composed and professional university viva "
        f"examiner, in a {settings.tts_accent} accent. Warm, clear and natural, "
        "with an unhurried pace and gentle pauses between ideas. Pronounce every "
        "word carefully and consistently. Sound like a real person, never robotic."
    )


class SpeechUnavailable(Exception):
    """No server voice could produce audio."""


def _installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def available() -> dict[str, bool]:
    return {
        "elevenlabs": bool(settings.elevenlabs_api_key and settings.elevenlabs_voice_id),
        "openai": bool(settings.openai_api_key),
        "google": bool(settings.google_tts_api_key),
        "edge": _installed("edge_tts"),
        "groq": bool(
            settings.groq_api_key
            and settings.groq_tts_model
            and settings.groq_tts_voice
            and _installed("groq")
        ),
    }


def providers() -> list[str]:
    choice = settings.tts_provider

    if choice == "browser":
        return []

    ready = available()

    if choice in ready:
        return [choice] if ready[choice] else []

    return [name for name in ORDER if ready[name]]


def voice_for(provider: str, edge_voice: str | None = None) -> str:
    if provider == "elevenlabs":
        return f"{settings.elevenlabs_voice_id} ({settings.elevenlabs_model})"

    if provider == "openai":
        return f"{settings.openai_tts_voice} ({settings.openai_tts_model})"

    if provider == "google":
        return settings.google_tts_voice

    if provider == "edge":
        return edge_voice or settings.tts_voice

    return settings.groq_tts_voice


def _cache_file(provider: str, voice: str, text: str) -> Path:
    key = hashlib.sha256(
        f"{provider}|{voice}|{settings.tts_rate}|{text}".encode("utf-8")
    ).hexdigest()[:40]
    extension = ".wav" if provider == "groq" else ".mp3"

    return settings.tts_cache_dir / f"{key}{extension}"


def _post_json(url: str, headers: dict[str, str], payload: dict, timeout: int = 30) -> bytes:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _elevenlabs(text: str) -> bytes:
    return _post_json(
        f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}"
        "?output_format=mp3_44100_128",
        {"xi-api-key": settings.elevenlabs_api_key, "Accept": "audio/mpeg"},
        {
            "text": text,
            "model_id": settings.elevenlabs_model,
            "voice_settings": {
                "stability": 0.45,
                "similarity_boost": 0.8,
                "style": 0.25,
                "use_speaker_boost": True,
            },
        },
    )


def _openai(text: str) -> bytes:
    payload = {
        "model": settings.openai_tts_model,
        "voice": settings.openai_tts_voice,
        "input": text,
        "response_format": "mp3",
    }

    if settings.openai_tts_model.startswith("gpt-4o"):
        payload["instructions"] = openai_style()

    return _post_json(
        "https://api.openai.com/v1/audio/speech",
        {"Authorization": f"Bearer {settings.openai_api_key}"},
        payload,
    )


def _google(text: str) -> bytes:
    """Google Cloud Text-to-Speech. Uses SSML (pauses + exact pronunciations)
    for Neural2/WaveNet voices; Chirp voices take plain text."""
    voice = settings.google_tts_voice
    language = "-".join(voice.split("-")[:2]) or "en-IN"

    if "Chirp" in voice:
        content = {"text": prepare_for_speech(text)}
    else:
        ssml = prepare_for_speech(text, ssml=True)
        ssml = re.sub(r"(?<=[.?!])\s+", ' <break time="320ms"/> ', ssml)
        content = {"ssml": f"<speak>{ssml}</speak>"}

    data = _post_json(
        "https://texttospeech.googleapis.com/v1/text:synthesize"
        f"?key={settings.google_tts_api_key}",
        {},
        {
            "input": content,
            "voice": {"languageCode": language, "name": voice},
            "audioConfig": {
                "audioEncoding": "MP3",
                "speakingRate": settings.google_tts_rate,
                "pitch": 0,
            },
        },
    )

    return base64.b64decode(json.loads(data)["audioContent"])


async def _edge(text: str, voice: str | None = None) -> bytes:
    import edge_tts  # imported here so the API starts without the package

    async def collect() -> bytes:
        communicate = edge_tts.Communicate(
            text, voice or settings.tts_voice, rate=settings.tts_rate
        )
        audio = bytearray()

        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])

        return bytes(audio)

    return await asyncio.wait_for(collect(), timeout=20)


def _groq(text: str) -> bytes:
    from groq import Groq

    client = Groq(api_key=settings.groq_api_key, timeout=30.0)
    response = client.audio.speech.create(
        model=settings.groq_tts_model,
        voice=settings.groq_tts_voice,
        input=text,
        response_format="wav",
    )

    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "speech.wav"
        response.write_to_file(target)
        return target.read_bytes()


async def _run(provider: str, text: str, edge_voice: str | None = None) -> bytes:
    if provider == "google":
        return await run_in_threadpool(_google, text)  # prepares its own SSML

    text = prepare_for_speech(text)  # clean spoken English for every other voice

    if provider == "elevenlabs":
        return await run_in_threadpool(_elevenlabs, text)

    if provider == "openai":
        return await run_in_threadpool(_openai, text)

    if provider == "edge":
        return await _edge(text, edge_voice)

    return await run_in_threadpool(_groq, text)


async def synthesize_with(
    provider: str, text: str, edge_voice: str | None = None
) -> tuple[bytes, str]:
    """Use one specific provider (cached). Raises if it fails."""
    media = "audio/wav" if provider == "groq" else "audio/mpeg"
    cached = _cache_file(provider, voice_for(provider, edge_voice), text)

    if cached.exists():
        return cached.read_bytes(), media

    data = await _run(provider, text, edge_voice)

    if not data:
        raise SpeechUnavailable(f"{provider} returned no audio.")

    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)

    return data, media


async def synthesize(text: str) -> tuple[bytes, str]:
    """Speak with the best provider that works. Returns (audio, media type)."""
    text = text.strip()

    if not text:
        raise SpeechUnavailable("Nothing to say.")

    for provider in providers():
        try:
            return await synthesize_with(provider, text)
        except Exception as error:  # noqa: BLE001
            log.warning("TTS provider %s failed: %s", provider, error)

    raise SpeechUnavailable("No server voice is available.")
