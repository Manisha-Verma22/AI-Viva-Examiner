"""Understanding the student's spoken answer (speech to text).

The browser records the answer; this turns the recording into text far more
accurately than live browser captions. Providers, tried in order
(STT_PROVIDER=auto):
  1. groq  - Whisper on Groq (needs GROQ_API_KEY). Fast and very accurate.
  2. local - faster-whisper running on this computer (pip install faster-whisper).
             No key needed; the first use downloads the model.
If neither is available the browser's own live transcript is used.
"""

import importlib.util
import logging
import threading
import time
from pathlib import Path

from ..config import settings

log = logging.getLogger("elysian.speech")

_local_model = None
_local_lock = threading.Lock()


def _installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def groq_available() -> bool:
    return bool(settings.groq_api_key and _installed("groq"))


def local_available() -> bool:
    return _installed("faster_whisper")


def providers() -> list[str]:
    choice = settings.stt_provider

    if choice == "browser":
        return []

    if choice == "groq":
        return ["groq"] if groq_available() else []

    if choice == "local":
        return ["local"] if local_available() else []

    found = []

    if groq_available():
        found.append("groq")

    if local_available():
        found.append("local")

    return found


def _groq(path: Path, prompt: str) -> str:
    from groq import Groq

    client = Groq(api_key=settings.groq_api_key, timeout=60.0)

    result = client.audio.transcriptions.create(
        file=(path.name, path.read_bytes()),
        model=settings.stt_model,
        language="en",
        temperature=0.0,
        prompt=prompt[:600] or None,
    )

    return (getattr(result, "text", "") or "").strip()


def _local(path: Path, prompt: str) -> str:
    global _local_model

    from faster_whisper import WhisperModel

    with _local_lock:
        if _local_model is None:
            _local_model = WhisperModel(
                settings.local_whisper_model, device="cpu", compute_type="int8"
            )

    segments, _info = _local_model.transcribe(
        str(path),
        language="en",
        initial_prompt=prompt[:400] or None,
        vad_filter=True,
        beam_size=1,
    )

    return " ".join(segment.text.strip() for segment in segments).strip()


def transcribe(path: Path, prompt: str = "") -> tuple[str, str, int]:
    """Returns (text, provider used, milliseconds). Text is "" if none worked."""
    for provider in providers():
        started = time.perf_counter()

        try:
            text = _groq(path, prompt) if provider == "groq" else _local(path, prompt)
            elapsed = int((time.perf_counter() - started) * 1000)

            if text:
                return text, provider, elapsed
        except Exception as error:  # noqa: BLE001
            log.warning("STT provider %s failed: %s", provider, error)

    return "", "", 0
