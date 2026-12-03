import asyncio
import logging
import os
import sys
from typing import Any

from agent_core import CadastreAIAgent, NormativeRAG

logger = logging.getLogger("geokadastr_bot")

# =========================================================
# RAG VA AI AGENTNI XAVFSIZ INITSIALIZATSIYA QILISH
# =========================================================
_rag_instance: NormativeRAG | None = None
_ai_agent_instance: CadastreAIAgent | None = None


def _get_ai_agent() -> CadastreAIAgent | None:
    global _rag_instance, _ai_agent_instance
    if _ai_agent_instance is not None:
        return _ai_agent_instance
    try:
        if _rag_instance is None:
            _rag_instance = NormativeRAG(db_path=os.getenv("CADASTRE_DB_PATH", "cadastre_bot.db"))
        _ai_agent_instance = CadastreAIAgent(
            rag=_rag_instance,
            primary_model=os.getenv("GEMINI_PRIMARY_MODEL", "gemini-2.5-flash"),
            fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.0-flash"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        )
        return _ai_agent_instance
    except Exception as exc:
        logger.warning("CadastreAIAgent initsializatsiyasida ogohlantirish: %s", exc)
        return None


# =========================================================
# ASOSIY _call_ai_expert FUNKSIYASI (TO'LIQ)
# =========================================================
def _call_ai_expert(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
    lang: str = "uz",
) -> str:
    clean_text = (user_text or "").strip()
    agent = _get_ai_agent()

    # 1. Rasm bo'lmasa, avval Agent + RAG + Tools orqali javob olamiz
    if clean_text and image_bytes is None and agent is not None:
        try:
            agent_ans = agent.run(user_message=clean_text, history=history)
            if agent_ans and agent_ans.strip():
                return agent_ans.strip()
        except Exception as exc:
            logger.warning("CadastreAIAgent.run xatosi, fallbackga o'tilmoqda: %s", exc)

    # 2. Mavjud Gemini chaqiruvi (rasm ham, matn ham)
    if "_call_gemini_api" in globals() and callable(globals()["_call_gemini_api"]):
        try:
            gem_ans, gem_err = _call_gemini_api(
                clean_text, image_bytes=image_bytes, history=history, lang=lang
            )
            if gem_err:
                logger.warning("Gemini API xatosi: %s", gem_err)
            if gem_ans and gem_ans.strip():
                return gem_ans.strip()
        except Exception as exc:
            logger.warning("_call_gemini_api istisnosi: %s", exc)

    # 3. Mavjud OpenAI chaqiruvi
    if "_call_openai_api" in globals() and callable(globals()["_call_openai_api"]):
        try:
            oa_ans, oa_err = _call_openai_api(
                clean_text, image_bytes=image_bytes, history=history, lang=lang
            )
            if oa_err:
                logger.warning("OpenAI API xatosi: %s", oa_err)
            if oa_ans and oa_ans.strip():
                return oa_ans.strip()
        except Exception as exc:
            logger.warning("_call_openai_api istisnosi: %s", exc)

    # 4. Tashqi APIlar ishlamasa ham bazadagi RAG + yo'riqnoma bilan javob berish
    if agent is not None:
        try:
            local_ans = agent._local_non_failing_answer(clean_text or "kadastr")
            if local_ans and local_ans.strip():
                return local_ans.strip()
        except Exception as exc:
            logger.warning("_local_non_failing_answer xatosi: %s", exc)

    if lang == "ru":
        return "⚠️ Сервис временно перегружен. Повторите запрос через несколько секунд."
    if lang == "en":
        return "⚠️ Service is temporarily busy. Please try again in a few seconds."
    return "⚠️ Xizmat vaqtincha yuklama ostida. Savolni birozdan so‘ng yoki aniqroq kalit so‘z bilan qayta yuboring."
