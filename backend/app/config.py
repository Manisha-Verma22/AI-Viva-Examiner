"""Application settings, read from environment variables or backend/.env"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file() -> None:
    env_path = BASE_DIR / ".env"

    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file()

DEFAULT_SECRET = "dev-only-secret-change-me-before-deploying"


class Settings:
    secret_key: str = os.getenv("SECRET_KEY", DEFAULT_SECRET)
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./elysian.db")
    access_token_minutes: int = int(os.getenv("ACCESS_TOKEN_MINUTES", "480"))
    cors_origins: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    viva_question_limit: int = int(os.getenv("VIVA_QUESTION_LIMIT", "5"))
    # "native" runs the agent graphs with the built-in runner;
    # "langgraph" runs the same graphs with LangGraph (pip install langgraph)
    viva_engine: str = os.getenv("VIVA_ENGINE", "native").lower()
    # --- ELYSIAN's voice (text to speech) ---
    # auto = best voice available: elevenlabs, openai, google, edge (free), groq, then the browser's own
    tts_provider: str = os.getenv("TTS_PROVIDER", "auto").lower()
    tts_voice: str = os.getenv("TTS_VOICE", "en-US-AvaMultilingualNeural")  # edge voice
    tts_rate: str = os.getenv("TTS_RATE", "+0%")
    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "")
    elevenlabs_voice_id: str = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
    elevenlabs_model: str = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_tts_model: str = os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    openai_tts_voice: str = os.getenv("OPENAI_TTS_VOICE", "coral")
    google_tts_api_key: str = os.getenv("GOOGLE_TTS_API_KEY", "")
    google_tts_voice: str = os.getenv("GOOGLE_TTS_VOICE", "en-IN-Neural2-A")
    google_tts_rate: float = float(os.getenv("GOOGLE_TTS_RATE", "0.97"))
    tts_accent: str = os.getenv("TTS_ACCENT", "clear, neutral Indian English")
    groq_tts_model: str = os.getenv("GROQ_TTS_MODEL", "")
    groq_tts_voice: str = os.getenv("GROQ_TTS_VOICE", "")
    # --- Understanding the student (speech to text) ---
    # auto = Groq Whisper if a key is set, else local faster-whisper if installed
    stt_provider: str = os.getenv("STT_PROVIDER", "auto").lower()
    stt_model: str = os.getenv("STT_MODEL", "whisper-large-v3-turbo")
    local_whisper_model: str = os.getenv("LOCAL_WHISPER_MODEL", "base.en")
    upload_dir: Path = BASE_DIR / "uploads"
    tts_cache_dir: Path = BASE_DIR / "uploads" / "tts_cache"
    max_upload_bytes: int = 10 * 1024 * 1024
    allowed_upload_extensions: set[str] = {".pdf", ".doc", ".docx", ".txt"}


settings = Settings()
