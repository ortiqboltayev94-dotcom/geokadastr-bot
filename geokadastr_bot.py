from __future__ import annotations

import asyncio
import base64
import html
import importlib
import io
import json
import logging
import os
import re
import sqlite3
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

import geo_utils as gu

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("geokadastr_bot")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("USERS_DB_PATH", str(BASE_DIR / "geokadastr_users.sqlite3")))

# Muhit o'zgaruvchilari (Render Environment)
BOT_TOKEN: str = (
    os.getenv("BOT_TOKEN")
    or os.getenv("TELEGRAM_BOT_TOKEN")
    or os.getenv("TOKEN")
    or ""
).strip()
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "").strip()
MINI_APP_URL: str = os.getenv(
    "MINI_APP_URL",
    "https://geokadastr-miniapp.vercel.app",
).strip()

_raw_admin_id = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID: int | None = int(_raw_admin_id) if _raw_admin_id.isdigit() else None

# Ixtiyoriy modullarni xavfsiz ulash
db_module: Any | None = None
texts_module: Any | None = None
for mod_name in ("database", "texts"):
    try:
        loaded = importlib.import_module(mod_name)
        if mod_name == "database":
            db_module = loaded
        elif mod_name == "texts":
            texts_module = loaded
    except Exception as exc:
        logger.warning("Ixtiyoriy modul '%s' yuklanmadi: %s", mod_name, exc)

router = Router()
_CHAT_HISTORY: dict[int, list[dict[str, str]]] = {}


def _init_users_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                starts_count INTEGER NOT NULL DEFAULT 1,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _record_user_start(user_id: int, first_name: str, username: str) -> tuple[bool, int]:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT starts_count FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO users (user_id, first_name, username, starts_count, first_seen, last_seen)
                VALUES (?, ?, ?, 1, ?, ?)
                """,
                (user_id, first_name, username, now_str, now_str),
            )
            conn.commit()
            return True, 1

        new_count = int(row[0]) + 1
        conn.execute(
            """
            UPDATE users
            SET first_name = ?, username = ?, starts_count = ?, last_seen = ?
            WHERE user_id = ?
            """,
            (first_name, username, new_count, now_str, user_id),
        )
        conn.commit()
        return False, new_count


def _get_recent_users(limit: int = 25) -> tuple[int, list[tuple[Any, ...]]]:
    with sqlite3.connect(DB_PATH) as conn:
        total_row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        total = int(total_row[0]) if total_row else 0
        rows = conn.execute(
            """
            SELECT user_id, first_name, username, starts_count, last_seen
            FROM users
            ORDER BY last_seen DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return total, rows


class BotStates(StatesGroup):
    waiting_address_to_coord = State()
    waiting_coord_to_address = State()
    waiting_distance_points = State()
    waiting_ai_question = State()
    waiting_pdf_merge = State()


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    rows: list[list[KeyboardButton]] = [
        [
            KeyboardButton(text="🔍 Manzil → Koordinata"),
            KeyboardButton(text="📍 Koordinata → Manzil"),
        ],
        [
            KeyboardButton(text="📏 Masofa va Azimut"),
            KeyboardButton(text="🤖 AI Kadastr Ekspert"),
        ],
        [
            KeyboardButton(text="📄 PDF Birlashtirish"),
            KeyboardButton(text="ℹ️ Ma'lumot"),
        ],
    ]
    if MINI_APP_URL.startswith("https://"):
        rows.append(
            [
                KeyboardButton(
                    text="🗺 GeoKadastr Pro Mini App",
                    web_app=WebAppInfo(url=MINI_APP_URL),
                )
            ]
        )
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_action")]
        ]
    )


def _append_history(user_id: int, role: str, content: str) -> None:
    items = _CHAT_HISTORY.setdefault(user_id, [])
    items.append({"role": role, "content": content})
    if len(items) > 12:
        del items[:-12]


def _get_history(user_id: int) -> list[dict[str, str]]:
    return list(_CHAT_HISTORY.get(user_id, []))


def _reverse_geocode_nominatim(lat: float, lon: float) -> dict[str, Any] | None:
    url = (
        f"https://nominatim.openstreetmap.org/reverse"
        f"?lat={urllib.parse.quote(str(lat))}&lon={urllib.parse.quote(str(lon))}"
        f"&format=json&addressdetails=1"
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": getattr(gu, "USER_AGENT", "GeoKadastrProBot/1.0"),
            "Accept-Language": "uz,ru,en",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict) or not data.get("display_name"):
            return None
        region = (
            gu.find_admin_region(lat, lon)
            if callable(getattr(gu, "find_admin_region", None))
            else "Aniqlanmadi"
        )
        return {
            "display_name": data.get("display_name"),
            "region": region,
            "lat": lat,
            "lon": lon,
        }
    except Exception as exc:
        logger.warning("Reverse geocode xatosi: %s", exc)
        return None


def _render_location_map_png(lat: float, lon: float, title: str = "Lokatsiya") -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    delta = 0.015

    ax.set_facecolor("#0f172a")
    fig.patch.set_facecolor("#0b1220")

    ax.set_xlim(lon - delta, lon + delta)
    ax.set_ylim(lat - delta, lat + delta)

    ax.grid(True, linestyle="--", linewidth=0.6, color="#334155", alpha=0.8)
    ax.scatter([lon], [lat], s=140, color="#10d982", edgecolors="#ffffff", linewidth=1.8, zorder=5)
    ax.annotate(
        f"{title}\n{lat:.6f}, {lon:.6f}",
        xy=(lon, lat),
        xytext=(0, 14),
        textcoords="offset points",
        ha="center",
        color="#f8fafc",
        fontsize=9,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#1e293b", edgecolor="#10d982", alpha=0.92),
        zorder=6,
    )

    ax.set_xlabel("Uzunlik (Lon)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Kenglik (Lat)", color="#cbd5e1", fontsize=9)
    ax.set_title("GeoKadastr Pro — Lokatsiya sxemasi", color="#e2e8f0", fontsize=11, pad=10)
    ax.tick_params(colors="#94a3b8", labelsize=8)

    buf = io.BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _call_gemini_api(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
) -> tuple[str | None, str | None]:
    if not GEMINI_API_KEY:
        return None, "GEMINI_API_KEY kiritilmagan"

    system_prompt = (
        "Siz geodeziya, kartografiya, yer kadastri va O'zbekiston yer "
        "qonunchiligi bo'yicha tajribali AI ekspertsiz. Javoblarni aniq, "
        "tushunarli va o'zbek tilida bering."
    )
    contents: list[dict[str, Any]] = []
    for msg in (history or [])[-10:]:
        role = msg.get("role")
        content = (msg.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            gem_role = "model" if role == "assistant" else "user"
            contents.append({"role": gem_role, "parts": [{"text": content}]})

    parts: list[dict[str, Any]] = [{"text": (user_text or "").strip() or "Assalomu alaykum!"}]
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    contents.append({"role": "user", "parts": parts})

    payload = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3},
        }
    ).encode("utf-8")

    candidates_models: list[str] = []
    for m in (
        GEMINI_MODEL,
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-flash-latest",
    ):
        clean_m = m.removeprefix("models/").strip()
        if clean_m and clean_m not in candidates_models:
            candidates_models.append(clean_m)

    last_err: str | None = None
    for model_name in candidates_models:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(model_name)}:generateContent"
            f"?key={urllib.parse.quote(GEMINI_API_KEY)}"
        )
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            candidates = body.get("candidates") or []
            if candidates:
                c_parts = ((candidates[0].get("content") or {}).get("parts") or [])
                texts = [str(p.get("text") or "").strip() for p in c_parts if p.get("text")]
                if texts:
                    logger.info("Gemini javob berdi (model=%s)", model_name)
                    return "\n".join(texts), None
            last_err = f"Gemini bo'sh javob qaytardi ({model_name})"
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="ignore")[:250]
            except Exception:
                pass
            logger.warning("Gemini API HTTP %s (%s): %s", exc.code, model_name, err_body)
            last_err = f"Gemini HTTP {exc.code} ({model_name})"
            if exc.code == 404:
                continue
            break
        except Exception as exc:
            logger.warning("Gemini API so'rov xatosi (%s): %s", model_name, exc)
            last_err = f"Gemini ulanish xatosi ({model_name})"
            break

    return None, last_err


def _call_openai_api(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
) -> tuple[str | None, str | None]:
    if not OPENAI_API_KEY:
        return None, "OPENAI_API_KEY kiritilmagan"

    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Siz geodeziya, kartografiya, yer kadastri va O'zbekiston yer "
                "qonunchiligi bo'yicha tajribali AI ekspertsiz. Javoblarni aniq, "
                "tushunarli va o'zbek tilida bering."
            ),
        }
    ]
    for msg in (history or [])[-10:]:
        if msg.get("role") in ("user", "assistant") and msg.get("content"):
            messages.append({"role": msg["role"], "content": msg["content"]})

    prompt = (user_text or "").strip() or "Assalomu alaykum!"
    if image_bytes:
        prompt = f"{prompt}\n[Foydalanuvchi rasm yubordi]"
    messages.append({"role": "user", "content": prompt})

    payload = json.dumps(
        {"model": model, "temperature": 0.3, "messages": messages}
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_API_KEY}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        choices = body.get("choices") or []
        if choices:
            text = ((choices[0].get("message") or {}).get("content") or "").strip()
            if text:
                return text, None
        return None, "OpenAI bo'sh javob qaytardi"
    except urllib.error.HTTPError as exc:
        return None, f"OpenAI HTTP {exc.code}"
    except Exception as exc:
        logger.warning("OpenAI so'rov xatosi: %s", exc)
        return None, "OpenAI ulanish xatosi"


def _call_ai_expert(
    user_text: str,
    image_bytes: bytes | None = None,
    history: list[dict[str, str]] | None = None,
) -> str:
    # 1. Avval Gemini API (sizning shaxsiy kalitingiz bilan)
    gem_ans, gem_err = _call_gemini_api(user_text, image_bytes=image_bytes, history=history)
    if gem_ans:
        return gem_ans

    # 2. Zaxira sifatida OpenAI API
    oa_ans, oa_err = _call_openai_api(user_text, image_bytes=image_bytes, history=history)
    if oa_ans:
        return oa_ans

    details = " | ".join(x for x in (gem_err, oa_err) if x)
    return f"AI javobini olib bo'lmadi ({details})."


def _merge_pdfs_bytes(pdf_chunks: list[bytes]) -> bytes:
    from pypdf import PdfMerger, PdfReader, PdfWriter

    try:
        writer = PdfWriter()
        for chunk in pdf_chunks:
            reader = PdfReader(io.BytesIO(chunk))
            for page in reader.pages:
                writer.add_page(page)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception:
        merger = PdfMerger()
        for chunk in pdf_chunks:
            merger.append(io.BytesIO(chunk))
        out = io.BytesIO()
        merger.write(out)
        merger.close()
        return out.getvalue()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    uid = user.id if user else 0
    first_name = user.first_name if user and user.first_name else "Foydalanuvchi"
    username = f"@{user.username}" if user and user.username else "username yo'q"

    is_new = False
    starts_count = 1
    if uid:
        is_new, starts_count = _record_user_start(uid, first_name, username)

    logger.info(
        "/start -> id=%s | name=%s | username=%s | new=%s | count=%s",
        uid,
        first_name,
        username,
        is_new,
        starts_count,
    )

    if ADMIN_ID and uid and uid != ADMIN_ID:
        try:
            holat = "Yangi foydalanuvchi" if is_new else f"Qayta kirish ({starts_count}-marta)"
            await message.bot.send_message(
                ADMIN_ID,
                f"<b>👤 Botga /start: {holat}</b>\n"
                f"• Ism: <b>{html.escape(first_name)}</b>\n"
                f"• Username: <code>{html.escape(username)}</code>\n"
                f"• ID: <code>{uid}</code>",
            )
        except Exception as exc:
            logger.warning("Adminga /start xabarini yuborishda xato: %s", exc)

    safe_name = html.escape(first_name)
    await message.answer(
        f"Assalomu alaykum, <b>{safe_name}</b>!\n\n"
        "<b>GeoKadastr Pro</b> botiga xush kelibsiz.\n"
        "Kerakli bo'limni pastdagi menyudan tanlang:",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("users"))
async def cmd_users(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    if ADMIN_ID is None or uid != ADMIN_ID:
        await message.answer("Bu buyruq faqat administrator uchun.")
        return

    total, rows = _get_recent_users(limit=25)
    if not rows:
        await message.answer("Hozircha foydalanuvchilar ro'yxati bo'sh.")
        return

    lines = [f"<b>👥 Foydalanuvchilar (jami: {total} ta, oxirgi {len(rows)} ta):</b>\n"]
    for idx, (u_id, f_name, u_name, cnt, last_seen) in enumerate(rows, start=1):
        lines.append(
            f"{idx}. <b>{html.escape(str(f_name or '-'))}</b> "
            f"(<code>{html.escape(str(u_name or '-'))}</code>) · ID: <code>{u_id}</code> · "
            f"<b>{cnt}</b>x · <i>{html.escape(str(last_seen))}</i>"
        )

    text_out = "\n".join(lines)
    for start_idx in range(0, len(text_out), 3900):
        await message.answer(text_out[start_idx : start_idx + 3900])


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "<b>Mavjud bo'limlar:</b>\n"
        "• <b>🔍 Manzil → Koordinata</b> — hudud yoki manzil nomidan lat/lon topish\n"
        "• <b>📍 Koordinata → Manzil</b> — <code>lat, lon</code> bo'yicha hududni aniqlash\n"
        "• <b>📏 Masofa va Azimut</b> — ikki nuqta orasidagi masofa va azimut\n"
        "• <b>🤖 AI Kadastr Ekspert</b> — kadastr, geodeziya va yer masalalari bo'yicha AI\n"
        "• <b>📄 PDF Birlashtirish</b> — bir nechta PDF faylni bitta hujjatga birlashtirish\n"
        "• <b>📍 Lokatsiya yuborish</b> — xarita sxemasi va hududni avtomatik olish\n"
        "• <b>🗺 GeoKadastr Pro Mini App</b> — interaktiv xarita va o'lchov vositasi",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    has_geo_fn = callable(getattr(gu, "geocode_text_address", None))
    await message.answer(
        "<b>Bot holati:</b>\n"
        f"• <code>BOT_TOKEN</code>: {'✅ mavjud' if BOT_TOKEN else '❌ yo‘q'}\n"
        f"• <code>ADMIN_ID</code>: {'✅ ' + str(ADMIN_ID) if ADMIN_ID else '⚠️ kiritilmagan'}\n"
        f"• <code>GEMINI_API_KEY</code>: {'✅ mavjud' if GEMINI_API_KEY else '⚠️ kiritilmagan'}\n"
        f"• <code>GEMINI_MODEL</code>: <code>{html.escape(GEMINI_MODEL or 'auto (2.5-flash / 2.0-flash)')}</code>\n"
        f"• <code>OPENAI_API_KEY</code>: {'✅ mavjud' if OPENAI_API_KEY else '⚠️ kiritilmagan'}\n"
        f"• <code>MINI_APP_URL</code>: <code>{html.escape(MINI_APP_URL)}</code>\n"
        f"• <code>geocode_text_address</code>: {'✅ tayyor' if has_geo_fn else '❌ yo‘q'}",
        reply_markup=main_menu_keyboard(),
    )


@router.callback_query(F.data == "cancel_action")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("Amal bekor qilindi.", reply_markup=main_menu_keyboard())
    await callback.answer()


@router.message(F.location)
async def handle_user_location(message: Message, state: FSMContext) -> None:
    await state.clear()
    loc = message.location
    if not loc:
        return

    lat = float(loc.latitude)
    lon = float(loc.longitude)
    loop = asyncio.get_running_loop()

    info = await loop.run_in_executor(None, _reverse_geocode_nominatim, lat, lon)
    region = (
        str(info.get("region"))
        if info and info.get("region")
        else (
            str(gu.find_admin_region(lat, lon))
            if callable(getattr(gu, "find_admin_region", None))
            else "Aniqlanmadi"
        )
    )
    png_bytes = await loop.run_in_executor(None, _render_location_map_png, lat, lon, region)

    caption_lines = [
        "<b>📍 Lokatsiya qabul qilindi</b>",
        f"• Hudud: <b>{html.escape(region)}</b>",
        f"• Koordinata: <code>{lat:.6f}, {lon:.6f}</code>",
    ]
    if info and info.get("display_name"):
        caption_lines.append(f"• Manzil: {html.escape(str(info['display_name']))}")

    photo_file = BufferedInputFile(png_bytes, filename="location_map.png")
    await message.answer_photo(
        photo=photo_file,
        caption="\n".join(caption_lines),
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == "🔍 Manzil → Koordinata")
async def ask_address_for_coord(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BotStates.waiting_address_to_coord)
    await message.answer(
        "Hudud yoki manzil nomini yuboring.\n"
        "Masalan: <code>Yakkabog' tumani</code>",
        reply_markup=cancel_inline_keyboard(),
    )


@router.message(BotStates.waiting_address_to_coord)
async def handle_address_to_coord(message: Message, state: FSMContext) -> None:
    query = (message.text or "").strip()
    if not query:
        await message.answer("Iltimos, manzil matnini yuboring.")
        return

    if not callable(getattr(gu, "geocode_text_address", None)):
        await state.clear()
        await message.answer(
            "<code>geo_utils.py</code> ichida <code>geocode_text_address</code> topilmadi.",
            reply_markup=main_menu_keyboard(),
        )
        return

    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, gu.geocode_text_address, query)
    await state.clear()

    if not result:
        await message.answer(
            f"«<b>{html.escape(query)}</b>» bo'yicha koordinatalar topilmadi.",
            reply_markup=main_menu_keyboard(),
        )
        return

    lat = float(result["lat"])
    lon = float(result["lon"])
    disp = html.escape(str(result.get("display_name") or query))
    region = html.escape(str(result.get("region") or "Aniqlanmadi"))

    await message.answer(
        "<b>📍 Koordinatalar aniqlandi:</b>\n"
        f"• So'rov: <b>{html.escape(query)}</b>\n"
        f"• Hudud: <b>{region}</b>\n"
        f"• Kenglik (Lat): <code>{lat:.6f}</code>\n"
        f"• Uzunlik (Lon): <code>{lon:.6f}</code>\n"
        f"• Manzil: {disp}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == "📍 Koordinata → Manzil")
async def ask_coord_for_address(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BotStates.waiting_coord_to_address)
    await message.answer(
        "Koordinatalarni <code>lat, lon</code> ko'rinishida yuboring.\n"
        "Masalan: <code>38.9400, 66.7100</code>",
        reply_markup=cancel_inline_keyboard(),
    )


@router.message(BotStates.waiting_coord_to_address)
async def handle_coord_to_address(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    coords = gu.parse_coordinates(raw) if callable(getattr(gu, "parse_coordinates", None)) else []
    if not coords:
        await message.answer("Noto'g'ri format. Masalan: <code>38.9400, 66.7100</code>")
        return

    lat, lon = coords[0]
    loop = asyncio.get_running_loop()
    info = await loop.run_in_executor(None, _reverse_geocode_nominatim, lat, lon)
    await state.clear()

    if not info:
        region = (
            gu.find_admin_region(lat, lon)
            if callable(getattr(gu, "find_admin_region", None))
            else "Aniqlanmadi"
        )
        await message.answer(
            f"Koordinata: <code>{lat:.6f}, {lon:.6f}</code>\n"
            f"Hudud: <b>{html.escape(str(region))}</b>",
            reply_markup=main_menu_keyboard(),
        )
        return

    await message.answer(
        "<b>🗺 Manzil ma'lumoti:</b>\n"
        f"• Koordinata: <code>{lat:.6f}, {lon:.6f}</code>\n"
        f"• Hudud: <b>{html.escape(str(info.get('region') or 'Aniqlanmadi'))}</b>\n"
        f"• Manzil: {html.escape(str(info.get('display_name') or ''))}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == "📏 Masofa va Azimut")
async def ask_distance_points(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BotStates.waiting_distance_points)
    await message.answer(
        "4 ta son yuboring: <code>lat1, lon1, lat2, lon2</code>",
        reply_markup=cancel_inline_keyboard(),
    )


@router.message(BotStates.waiting_distance_points)
async def handle_distance_points(message: Message, state: FSMContext) -> None:
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", message.text or "")]
    if len(nums) < 4:
        await message.answer("Kamida 4 ta son kiriting: <code>lat1, lon1, lat2, lon2</code>")
        return

    lat1, lon1, lat2, lon2 = nums[0], nums[1], nums[2], nums[3]
    dist_m = gu.haversine_distance_m(lat1, lon1, lat2, lon2)
    bearing = gu.calculate_bearing_deg(lat1, lon1, lat2, lon2)
    await state.clear()

    await message.answer(
        "<b>📏 Hisob-kitob natijasi:</b>\n"
        f"• Masofa: <b>{dist_m:,.2f} m</b> ({dist_m / 1000.0:,.3f} km)\n"
        f"• Azimut: <b>{bearing:.2f}°</b>",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == "🤖 AI Kadastr Ekspert")
async def ask_ai_question(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BotStates.waiting_ai_question)
    await message.answer(
        "Kadastr, geodeziya yoki yer masalalari bo'yicha savolingizni yozing:",
        reply_markup=cancel_inline_keyboard(),
    )


@router.message(BotStates.waiting_ai_question)
async def handle_ai_question(message: Message, state: FSMContext) -> None:
    user_text = (message.text or message.caption or "").strip()
    image_bytes: bytes | None = None

    if message.photo:
        photo = message.photo[-1]
        buf = io.BytesIO()
        await message.bot.download(photo, destination=buf)
        image_bytes = buf.getvalue()

    if not user_text and not image_bytes:
        await message.answer("Iltimos, matn yoki rasm yuboring.")
        return

    wait_msg = await message.answer("🧠 AI javob tayyorlamoqda...")
    uid = message.from_user.id if message.from_user else 0
    history = _get_history(uid)

    loop = asyncio.get_running_loop()
    answer_text = await loop.run_in_executor(
        None, _call_ai_expert, user_text, image_bytes, history
    )

    _append_history(uid, "user", user_text or "[rasm]")
    _append_history(uid, "assistant", answer_text)
    await state.clear()

    try:
        await wait_msg.delete()
    except Exception:
        pass

    safe_text = html.escape(answer_text)
    for chunk_start in range(0, len(safe_text), 3900):
        await message.answer(
            safe_text[chunk_start : chunk_start + 3900],
            reply_markup=main_menu_keyboard(),
        )


@router.message(F.text == "📄 PDF Birlashtirish")
async def ask_pdf_files(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BotStates.waiting_pdf_merge)
    await state.update_data(pdfs=[])
    await message.answer(
        "Kamida 2 ta <b>PDF</b> fayl yuboring, keyin <code>/merge</code> deb yozing.",
        reply_markup=cancel_inline_keyboard(),
    )


@router.message(BotStates.waiting_pdf_merge, F.document)
async def collect_pdf_file(message: Message, state: FSMContext) -> None:
    doc = message.document
    if not doc or not (doc.file_name or "").lower().endswith(".pdf"):
        await message.answer("Faqat <b>.pdf</b> fayl yuboring.")
        return

    buf = io.BytesIO()
    await message.bot.download(doc, destination=buf)
    data = await state.get_data()
    pdfs: list[dict[str, Any]] = list(data.get("pdfs") or [])
    pdfs.append({"name": doc.file_name, "bytes": buf.getvalue()})
    await state.update_data(pdfs=pdfs)

    await message.answer(
        f"✅ <b>{html.escape(doc.file_name or 'fayl.pdf')}</b> qabul qilindi "
        f"(jami: <b>{len(pdfs)}</b> ta)."
    )


@router.message(BotStates.waiting_pdf_merge, Command("merge"))
async def run_pdf_merge(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    pdfs: list[dict[str, Any]] = list(data.get("pdfs") or [])
    if len(pdfs) < 2:
        await message.answer("Kamida <b>2 ta</b> PDF fayl yuboring.")
        return

    await state.clear()
    loop = asyncio.get_running_loop()
    merged_bytes = await loop.run_in_executor(
        None, _merge_pdfs_bytes, [item["bytes"] for item in pdfs]
    )

    out_file = BufferedInputFile(merged_bytes, filename="birlashgan_hujjat.pdf")
    await message.answer_document(
        document=out_file,
        caption=f"✅ {len(pdfs)} ta PDF fayl birlashtirildi.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text.in_({"ℹ️ Ma'lumot", "ℹ️ Ma'lumot / VIP"}))
async def show_info(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "<b>GeoKadastr Pro — Ma'lumot</b>\n"
        "• Manzil va koordinata aniqlash\n"
        "• Masofa, azimut va maydon hisoblash\n"
        "• Lokatsiya yuborilganda xarita sxemasi\n"
        "• PDF hujjatlarni birlashtirish\n"
        "• AI Kadastr Ekspert va Mini App xaritasi\n"
        "• Buyruqlar: <code>/start</code>, <code>/help</code>, <code>/status</code>",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.web_app_data)
async def handle_webapp_data(message: Message, state: FSMContext) -> None:
    await state.clear()
    raw = message.web_app_data.data if message.web_app_data else ""
    try:
        parsed = json.loads(raw)
    except Exception:
        await message.answer(
            f"<b>📡 Mini App ma'lumoti:</b>\n<code>{html.escape(raw[:3500])}</code>",
            reply_markup=main_menu_keyboard(),
        )
        return

    if isinstance(parsed, dict):
        summary = (
            "<b>📡 Mini App ma'lumoti qabul qilindi</b>\n"
            f"• Amal: <b>{html.escape(str(parsed.get('action') or '-'))}</b>\n"
            f"• Hudud: <b>{html.escape(str(parsed.get('region') or '-'))}</b>\n"
            f"• Yer toifasi: <code>{html.escape(str(parsed.get('land_category') or '-'))}</code>\n"
            f"• Koordinata: <code>{html.escape(str(parsed.get('lat')))} , {html.escape(str(parsed.get('lon')))}</code>\n"
            f"• Masofa / Maydon: <b>{html.escape(str(parsed.get('distance_m') or 0))} m</b> / "
            f"<b>{html.escape(str(parsed.get('area_m2') or 0))} m²</b>\n"
            f"• Izoh: {html.escape(str(parsed.get('note') or '-'))}"
        )
        await message.answer(summary, reply_markup=main_menu_keyboard())
    else:
        pretty = html.escape(json.dumps(parsed, ensure_ascii=False, indent=2))
        await message.answer(
            f"<b>📡 Mini App JSON:</b>\n<pre>{pretty[:3500]}</pre>",
            reply_markup=main_menu_keyboard(),
        )


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN muhit o'zgaruvchisi (Environment Variable) kiritilmagan!"
        )

    _init_users_db()
    with tempfile.TemporaryDirectory():
        pass

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    logger.info("GeoKadastr Pro bot polling ishga tushmoqda...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
