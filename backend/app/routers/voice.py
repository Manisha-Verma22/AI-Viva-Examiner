"""ELYSIAN's voice for the browser, a status page, and a voice lab to try voices."""

from html import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..config import settings
from ..deps import get_current_user
from ..models import User
from ..speech import stt, tts
from ..speech.pronounce import prepare_for_speech

router = APIRouter(prefix="/api", tags=["voice"])


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=700)


@router.post("/tts")
async def text_to_speech(payload: SpeechIn, _user: User = Depends(get_current_user)):
    try:
        audio, media_type = await tts.synthesize(payload.text)
    except tts.SpeechUnavailable:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No server voice is available."
        )

    return Response(
        content=audio,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/voice/status")
def voice_status():
    """Shows which speech engines this server can use (open in a browser to check)."""
    speaking = tts.providers()
    listening = stt.providers()

    return {
        "speaking": {
            "engines": speaking or ["browser voice only"],
            "voice": tts.voice_for(speaking[0]) if speaking else "browser",
            "hint": None
            if speaking
            else "pip install edge-tts   (or set ELEVENLABS_API_KEY / OPENAI_API_KEY)",
        },
        "listening": {
            "engines": listening or ["browser captions only"],
            "hint": None
            if listening
            else "Set GROQ_API_KEY in backend/.env, or pip install faster-whisper",
        },
    }


# ----------------------------- Voice lab (local use only) -----------------------------


def _local_only(request: Request) -> None:
    host = request.client.host if request.client else ""

    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Voice lab is for local use only.")


@router.get("/voice/prepare")
def voice_prepare(request: Request, text: str = Query(default="", max_length=300)):
    """Shows how a sentence is rewritten before it is spoken."""
    _local_only(request)

    return {"spoken": prepare_for_speech(text)}


@router.get("/voice/sample")
async def voice_sample(
    request: Request,
    provider: str = "edge",
    voice: str = "",
    text: str = Query(default="", max_length=300),
):
    _local_only(request)

    allowed = {code for code, _ in tts.EDGE_VOICE_CHOICES}

    if provider not in ("edge", "elevenlabs", "openai", "google") or (
        provider == "edge" and voice not in allowed
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown voice.")

    if not tts.available().get(provider):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "That voice is not set up.")

    try:
        audio, media = await tts.synthesize_with(
            provider,
            text.strip() or tts.SAMPLE_TEXT,
            voice if provider == "edge" else None,
        )
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Voice failed: {error}")

    return Response(content=audio, media_type=media)


@router.get("/voice/lab", response_class=HTMLResponse)
def voice_lab(request: Request):
    """A page to listen to ELYSIAN's possible voices, with your own sentences."""
    _local_only(request)

    ready = tts.available()
    rows = []

    if ready["elevenlabs"]:
        rows.append(("elevenlabs", "", "ElevenLabs (your configured voice)", "premium"))

    if ready["openai"]:
        rows.append(("openai", "", f"OpenAI ({settings.openai_tts_voice})", "premium"))

    if ready["google"]:
        rows.append(("google", "", f"Google ({settings.google_tts_voice})", "Indian English"))

    if ready["edge"]:
        for code, name in tts.EDGE_VOICE_CHOICES:
            rows.append(("edge", code, name, f"TTS_VOICE={code}"))

    body = "".join(
        f"<tr><td><b>{escape(name)}</b><br><small>{escape(hint)}</small></td>"
        f'<td><button data-provider="{provider}" data-voice="{escape(code)}">Play</button> '
        f'<span class="state"></span></td></tr>'
        for provider, code, name, hint in rows
    ) or "<tr><td>No voices are set up. Run: pip install edge-tts</td></tr>"

    default_text = escape(tts.SAMPLE_TEXT)

    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>ELYSIAN voice lab</title>"
        "<style>body{font-family:Segoe UI,Arial,sans-serif;max-width:820px;margin:30px auto;padding:0 16px;color:#111}"
        "td{padding:10px 8px;border-bottom:1px solid #ddd;vertical-align:middle}small{color:#555}"
        "textarea{width:100%;height:90px;font:inherit;padding:8px}"
        "button{padding:6px 14px;border:1px solid #609fd5;background:#eaf4fc;border-radius:8px;cursor:pointer}"
        "#spoken{background:#f4f9fd;border-left:4px solid #609fd5;padding:8px 10px;margin:8px 0;font-size:14px}"
        ".state{color:#555;font-size:13px}</style>"
        "<h2>ELYSIAN voice lab</h2>"
        "<p>Type any sentence (use real viva words), then press Play on a voice. "
        "If a word sounds wrong, add it to <code>backend/pronunciations.txt</code>.</p>"
        f'<textarea id="text">{default_text}</textarea>'
        '<div id="spoken">Spoken form appears here.</div>'
        f"<table>{body}</table>"
        "<script>"
        "const box=document.getElementById('text'),spoken=document.getElementById('spoken');"
        "async function prep(){const r=await fetch('/api/voice/prepare?text='+encodeURIComponent(box.value));"
        "spoken.textContent='Spoken as: '+(await r.json()).spoken}"
        "box.addEventListener('input',()=>{clearTimeout(window.t);window.t=setTimeout(prep,400)});prep();"
        "let current=null;"
        "document.querySelectorAll('button[data-provider]').forEach(b=>b.addEventListener('click',()=>{"
        "const s=b.parentElement.querySelector('.state');s.textContent='generating...';"
        "if(current){current.pause()}"
        "const u='/api/voice/sample?provider='+b.dataset.provider+'&voice='+encodeURIComponent(b.dataset.voice)+'&text='+encodeURIComponent(box.value);"
        "const a=new Audio(u);current=a;a.onplaying=()=>s.textContent='playing';a.onended=()=>s.textContent='';"
        "a.onerror=()=>s.textContent='failed (check the backend window)';a.play().catch(()=>s.textContent='failed')}));"
        "</script>"
    )
