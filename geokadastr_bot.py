def _call_ai_expert(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
    lang: str = "uz",
) -> str:
    gem_ans, _gem_err = _call_gemini_api(
        user_text, image_bytes=image_bytes, history=history, lang=lang
    )
    if gem_ans:
        return gem_ans

    oa_ans, _oa_err = _call_openai_api(
        user_text, image_bytes=image_bytes, history=history, lang=lang
    )
    if oa_ans:
        return oa_ans

    if lang == "ru":
        return "🤖 AI-эксперт скоро будет добавлен."
    if lang == "en":
        return "🤖 AI Expert will be added soon."
    return "🤖 AI Kadastr Ekspert tez orada qo‘shiladi."
