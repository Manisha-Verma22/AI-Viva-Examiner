"""One shared helper for talking to Groq. Every agent calls this inside a
try/except and falls back to its rule-based version, so a viva never breaks."""

import json

from ..config import settings


def llm_enabled() -> bool:
    return bool(settings.groq_api_key)


def chat_json(
    system: str,
    user: str,
    max_tokens: int = 600,
    temperature: float = 0.3,
) -> dict:
    from groq import Groq  # imported here so the app starts without the package

    client = Groq(api_key=settings.groq_api_key, timeout=20.0)

    response = client.chat.completions.create(
        model=settings.groq_model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )

    return json.loads(response.choices[0].message.content or "{}")
