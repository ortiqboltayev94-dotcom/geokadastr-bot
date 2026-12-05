import asyncio
import logging
import os
import sys
from typing import Any

from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

from agent_core import CadastreAIAgent, NormativeRAG
import database as db
import geo_converter
import geo_utils
import texts
from feature_handlers import router as feature_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("geokadastr_bot")

# =========================================================
# MUHIT O'ZGARUVCHILARI VA SOZLAMALAR
# =========================================================
BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
if not BOT_TOKEN:
    logger.error("BOT_TOKEN muhit o'zgaruvchisi topilmadi!")
    sys.exit(1)

ADMIN_IDS: set[int] = {
    int(x.strip())
    for x in (os.getenv("ADMIN_IDS") or os.getenv("ADMIN_ID") or "").split(",")
    if x.strip().isdigit()
}

REQUIRED_CHANNEL = (os.getenv("REQUIRED_CHANNEL") or "@geokadastr_uz").strip()
REQUIRED_CHANNEL_URL = (
    os.getenv("REQUIRED_CHANNEL_URL")
    or f"https://t.me/{REQUIRED_CHANNEL.lstrip('@')}"
).strip()

WEBHOOK_BASE_URL = (
    os.getenv("WEBHOOK_URL")
    or os.getenv("RENDER_EXTERNAL_URL")
    or "https://geokadastr-bot.onrender.com"
).rstrip("/")
WEBHOOK_PATH = "/webhook"
WEBHOOK_URL = f"{WEBHOOK_BASE_URL}{WEBHOOK_PATH}"

WEB_HOST = "0.0.0.0"
WEB_PORT = int(os.getenv("PORT") or "10000")

# =========================================================
# BAZA VA AI AGENT INITSIALIZATSIYASI
# =========================================================
_rag_instance: NormativeRAG | None = None
_ai_agent_instance: CadastreAIAgent | None = None


def _init_database_safe() -> None:
    for fn_name in ("init_db", "create_tables", "setup_db"):
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                fn()
                return
            except Exception as exc:
                logger.warning("Database %s xatosi: %s", fn_name, exc)


def _get_ai_agent() -> CadastreAIAgent | None:
    global _rag_instance, _ai_agent_instance
    if _ai_agent_instance is not None:
        return _ai_agent_instance
    try:
        if _rag_instance is None:
            _rag_instance = NormativeRAG(
                db_path=os.getenv("CADASTRE_DB_PATH", "cadastre_bot.db")
            )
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


def _save_history_safe(user_id: int, role: str, text: str) -> None:
    for fn_name in ("add_message", "save_message", "insert_history", "log_message"):
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                fn(user_id, role, text)
                return
            except TypeError:
                try:
                    fn(user_id=user_id, role=role, text=text)
                    return
                except Exception:
                    pass
            except Exception as exc:
                logger.warning("History saqlashda xato (%s): %s", fn_name, exc)


def _get_history_safe(user_id: int, limit: int = 8) -> list[dict[str, str]]:
    for fn_name in ("get_history", "get_messages", "get_chat_history", "fetch_history"):
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rows = fn(user_id, limit)
                if isinstance(rows, list):
                    normalized: list[dict[str, str]] = []
                    for r in rows[-limit:]:
                        if isinstance(r, dict):
                            normalized.append(
                                {
                                    "role": str(r.get("role") or "user"),
                                    "text": str(r.get("text") or r.get("content") or ""),
                                }
                            )
                        elif isinstance(r, (list, tuple)) and len(r) >= 2:
                            normalized.append({"role": str(r[0]), "text": str(r[1])})
                    return normalized
            except Exception as exc:
                logger.warning("History o'qishda xato (%s): %s", fn_name, exc)
    return []


def _is_vip_safe(user_id: int) -> bool:
    if user_id in ADMIN_IDS:
        return True
    for fn_name in ("is_vip", "check_vip", "get_vip_status"):
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                return bool(fn(user_id))
            except Exception as exc:
                logger.warning("VIP tekshiruvida xato (%s): %s", fn_name, exc)
    return False


def _set_vip_safe(user_id: int, days: int = 30) -> bool:
    for fn_name in ("set_vip", "grant_vip", "add_vip"):
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                fn(user_id, days)
                return True
            except TypeError:
                try:
                    fn(user_id)
                    return True
                except Exception:
                    pass
            except Exception as exc:
                logger.warning("VIP berishda xato (%s): %s", fn_name, exc)
    return False


# =========================================================
# ASOSIY _call_ai_expert FUNKSIYASI (ATKAЗ BERMAYDIGAN)
# =========================================================
def _call_ai_expert(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
    lang: str = "uz",
) -> str:
    clean_text = (user_text or "").strip()
    agent = _get_ai_agent()

    if clean_text and image_bytes is None and agent is not None:
        try:
            agent_ans = agent.run(user_message=clean_text, history=history)
            if agent_ans and agent_ans.strip():
                return agent_ans.strip()
        except Exception as exc:
            logger.warning("CadastreAIAgent.run xatosi, fallbackga o'tilmoqda: %s", exc)

    if "_call_gemini_api" in globals() and callable(globals()["_call_gemini_api"]):
        try:
            gem_ans, gem_err = globals()["_call_gemini_api"](
                clean_text, image_bytes=image_bytes, history=history, lang=lang
            )
            if gem_err:
                logger.warning("Gemini API xatosi: %s", gem_err)
            if gem_ans and gem_ans.strip():
                return gem_ans.strip()
        except Exception as exc:
            logger.warning("_call_gemini_api istisnosi: %s", exc)

    if "_call_openai_api" in globals() and callable(globals()["_call_openai_api"]):
        try:
            oa_ans, oa_err = globals()["_call_openai_api"](
                clean_text, image_bytes=image_bytes, history=history, lang=lang
            )
            if oa_err:
                logger.warning("OpenAI API xatosi: %s", oa_err)
            if oa_ans and oa_ans.strip():
                return oa_ans.strip()
        except Exception as exc:
            logger.warning("_call_openai_api istisnosi: %s", exc)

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


# =========================================================
# KANAL OBUNASINI TEKSHIRISH VA MENYU
# =========================================================
async def _is_subscribed(bot: Bot, user_id: int) -> bool:
    if user_id in ADMIN_IDS or not REQUIRED_CHANNEL:
        return True
    try:
        member = await bot.get_chat_member(chat_id=REQUIRED_CHANNEL, user_id=user_id)
        return member.status in {
            ChatMemberStatus.CREATOR,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.MEMBER,
        }
    except Exception as exc:
        logger.warning("Kanal obunasini tekshirishda xato: %s", exc)
        return True


def _subscription_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Kanalga a'zo bo'lish", url=REQUIRED_CHANNEL_URL)],
            [InlineKeyboardButton(text="✅ A'zo bo'ldim (Tekshirish)", callback_data="check_sub")],
        ]
    )


def _main_menu_text(user_id: int) -> str:
    vip_badge = "💎 VIP faol" if _is_vip_safe(user_id) else "🆓 Standart"
    custom_welcome = getattr(texts, "MAIN_MENU_TEXT", None)
    if isinstance(custom_welcome, str) and custom_welcome.strip():
        return f"{custom_welcome.strip()}\n\nHolat: {vip_badge}"
    return (
        f"**GeoKadastr Pro — AI Kadastr Ekspert** ({vip_badge})\n\n"
        "Menga quyidagilar bo‘yicha murojaat qilishingiz mumkin:\n"
        "• Kadastr, yer munosabatlari va normativ hujjatlar bo‘yicha savollar;\n"
        "• Muhofaza zonalari, poligon maydoni/bo‘lish va RTK konvertatsiya;\n"
        "• PDF hujjatlarni birlashtirish yoki sahifalarini o‘chirish.\n\n"
        "Saqlangan obyektlar: /favorites | Qidiruv tarixi: /history\n"
        "Kadastr izohi: /note <raqam> | <izoh>\n"
        "Bildirishnoma kuzatuvi: /watch region <hudud> yoki /watch object <raqam>\n\n"
        "Savolingizni yozing yoki kerakli faylni yuboring."
    )


# =========================================================
# ROUTER VA HANDLERLAR
# =========================================================
router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    user_id = message.from_user.id if message.from_user else 0
    if not await _is_subscribed(bot, user_id):
        await message.answer(
            f"Botdan to‘liq foydalanish uchun avval {REQUIRED_CHANNEL} kanaliga obuna bo‘ling:",
            reply_markup=_subscription_keyboard(),
        )
        return
    if message.from_user:
        db.register_user(user_id, message.from_user.full_name, message.from_user.username)
    await message.answer(_main_menu_text(user_id), parse_mode=ParseMode.MARKDOWN)


@router.callback_query(F.data == "check_sub")
async def cb_check_sub(callback: CallbackQuery, bot: Bot) -> None:
    user_id = callback.from_user.id if callback.from_user else 0
    if await _is_subscribed(bot, user_id):
        await callback.message.edit_text(
            "✅ Obuna tasdiqlandi!\n\n" + _main_menu_text(user_id),
            parse_mode=ParseMode.MARKDOWN,
        )
    else:
        await callback.answer(
            f"Hali {REQUIRED_CHANNEL} kanaliga obuna bo'lmagansiz.",
            show_alert=True,
        )


@router.message(Command("vip"))
async def cmd_vip(message: Message) -> None:
    sender_id = message.from_user.id if message.from_user else 0
    if sender_id not in ADMIN_IDS:
        await message.answer(
            "💎 VIP status holati: " + ("Faol" if _is_vip_safe(sender_id) else "Faol emas")
        )
        return

    parts = (message.text or "").strip().split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: `/vip <telegram_id> [kunlar_soni]`", parse_mode=ParseMode.MARKDOWN)
        return

    target_id = int(parts[1])
    days = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 30
    if _set_vip_safe(target_id, days):
        await message.answer(f"✅ `{target_id}` foydalanuvchiga {days} kunga VIP berildi.", parse_mode=ParseMode.MARKDOWN)
    else:
        await message.answer("⚠️ VIP bazaga yozilmadi — `database.py`dagi VIP funksiyasini tekshiring.")


@router.message(F.text)
async def handle_text_message(message: Message, bot: Bot) -> None:
    user_id = message.from_user.id if message.from_user else 0
    text = (message.text or "").strip()
    if not text:
        return

    if not await _is_subscribed(bot, user_id):
        await message.answer(
            f"Davom etish uchun {REQUIRED_CHANNEL} kanaliga a'zo bo‘ling:",
            reply_markup=_subscription_keyboard(),
        )
        return

    history = _get_history_safe(user_id, limit=8)
    _save_history_safe(user_id, "user", text)
    try:
        db.add_search_history(user_id, text)
        db.log_activity(user_id, "message")
    except Exception as exc:
        logger.warning("Faollik/qidiruv tarixini saqlashda xato: %s", exc)

    reply = await asyncio.to_thread(
        _call_ai_expert,
        user_text=text,
        image_bytes=None,
        history=history,
        lang="uz",
    )

    _save_history_safe(user_id, "assistant", reply)
    try:
        await message.answer(reply, parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await message.answer(reply, parse_mode=None)


# =========================================================
# WEBHOOK SERVER VA LIFECYCLE (RENDER)
# =========================================================
async def on_startup(bot: Bot) -> None:
    _init_database_safe()
    _get_ai_agent()
    try:
        await bot.set_webhook(url=WEBHOOK_URL, drop_pending_updates=False)
        logger.info("Webhook o'rnatildi: %s", WEBHOOK_URL)
    except Exception as exc:
        logger.error("Webhook o'rnatishda xato: %s", exc)


async def on_shutdown(bot: Bot) -> None:
    try:
        await bot.session.close()
    except Exception as exc:
        logger.warning("Bot sessiyasini yopishda ogohlantirish: %s", exc)


async def healthcheck(_request: web.Request) -> web.Response:
    return web.Response(text="OK")


def main() -> None:
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )
    dp = Dispatcher()
    # Register command-specific feature handlers before the catch-all F.text handler.
    dp.include_router(feature_router)
    dp.include_router(router)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    app = web.Application()
    app.router.add_get("/", healthcheck)
    app.router.add_head("/", healthcheck)

    webhook_requests_handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
    webhook_requests_handler.register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    logger.info("GeoKadastr Pro webhook server %s:%s da ishga tushmoqda...", WEB_HOST, WEB_PORT)
    web.run_app(app, host=WEB_HOST, port=WEB_PORT)


if __name__ == "__main__":
    main()
