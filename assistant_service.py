"""One selected provider per request. Never forward uploads or alternate providers."""

import os
import httpx
import re


def settings():
    provider = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
    options = {
        "anthropic": ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", "claude-sonnet-4-5"),
        "gemini": ("GEMINI_API_KEY", "GEMINI_MODEL", "gemini-2.5-flash"),
        "openai": ("OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
    }
    if provider not in options:
        return None
    key, model, default = options[provider]
    secret = os.getenv(key, "").strip()
    model_id = os.getenv(model, "").strip() or default
    if secret and re.fullmatch(r"[A-Za-z0-9._-]+", model_id):
        return provider, secret, model_id


async def answer(question, lang, provider_settings, transport=None):
    provider, key, model = provider_settings
    system = (
        "You are GeoKadastr, a GIS and surveying assistant. Answer concisely in "
        + {"uz": "Uzbek Latin", "ru": "Russian", "en": "English"}[lang]
        + ". Do not invent legal citations, claim access to cadastral registers or certify boundaries. "
        "For calculations refer to the bot's GIS tools. Do not request confidential data."
    )
    messages = [dict(role="user", content=question)]
    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        body = dict(model=model, system=system, max_tokens=1200, messages=messages)
    elif provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": question}]}],
            "generationConfig": {"maxOutputTokens": 1200},
        }
    else:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": "Bearer " + key}
        body = dict(
            model=model,
            messages=[dict(role="system", content=system), *messages],
            max_completion_tokens=1200,
        )
    async with httpx.AsyncClient(timeout=25, transport=transport) as client:
        result = await client.post(url, headers=headers, json=body)
        result.raise_for_status()
        data = result.json()
    if provider == "anthropic":
        text = "\n".join(p.get("text", "") for p in data["content"])
    elif provider == "gemini":
        text = "\n".join(
            p.get("text", "") for p in data["candidates"][0]["content"]["parts"]
        )
    else:
        text = data["choices"][0]["message"]["content"]
    if not text or not text.strip():
        raise ValueError("empty")
    return text.strip()
