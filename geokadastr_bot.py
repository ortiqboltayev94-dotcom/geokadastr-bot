from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import importlib
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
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
    TelegramObject,
    WebAppInfo,
)
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

import geo_converter as gc
import geo_utils as gu

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("geokadastr_bot")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("USERS_DB_PATH", str(BASE_DIR / "geokadastr_users.sqlite3")))

# Muhit o'zgaruvchilari kodga yozilmaydi, faqat os.environ / os.getenv orqali o'qiladi
BOT_TOKEN: str = os.environ["BOT_TOKEN"].strip()
BASE_URL: str = os.environ["BASE_URL"].strip().rstrip("/")
WEBHOOK_SECRET: str = os.environ["WEBHOOK_SECRET"].strip()
WEBHOOK_PATH: str = "/webhook"

OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "").strip()
MINI_APP_URL: str = os.getenv(
    "MINI_APP_URL",
    "https://geokadastr-miniapp.vercel.app",
).strip()

_raw_admin_id = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID: int | None = int(_raw_admin_id) if _raw_admin_id.isdigit() else None

for mod_name in ("database", "texts"):
    try:
        importlib.import_module(mod_name)
    except Exception as exc:
        logger.warning("Ixtiyoriy modul '%s' yuklanmadi: %s", mod_name, exc)

router = Router()
_CHAT_HISTORY: dict[int, list[dict[str, str]]] = {}


# ==================== TIL VA KREATIV TANISHUV MATNLARI ====================

MENU_LABELS: dict[str, dict[str, str]] = {
    "uz": {
        "addr_to_coord": "🔍 Manzil → Koordinata",
        "coord_to_addr": "📍 Koordinata → Manzil",
        "dist": "📏 Masofa va Azimut",
        "ai": "🤖 AI Kadastr Ekspert",
        "converter": "🔄 CAD / SHP / KML Konvertor",
        "pdf": "📄 PDF Birlashtirish",
        "webapp": "🗺 GeoKadastr Pro Mini App",
        "info": "ℹ️ Ma'lumot",
        "logout": "🚪 Chiqish",
        "login_btn": "🔐 Kirish (Login)",
        "reg_btn": "📝 Ro'yxatdan o'tish",
    },
    "ru": {
        "addr_to_coord": "🔍 Адрес → Координаты",
        "coord_to_addr": "📍 Координаты → Адрес",
        "dist": "📏 Расстояние и Азимут",
        "ai": "🤖 AI Кадастр Эксперт",
        "converter": "🔄 Конвертер CAD / SHP / KML",
        "pdf": "📄 Объединить PDF",
        "webapp": "🗺 GeoKadastr Pro Mini App",
        "info": "ℹ️ Информация",
        "logout": "🚪 Выйти",
        "login_btn": "🔐 Вход (Логин)",
        "reg_btn": "📝 Регистрация",
    },
    "en": {
        "addr_to_coord": "🔍 Address → Coordinates",
        "coord_to_addr": "📍 Coordinates → Address",
        "dist": "📏 Distance & Bearing",
        "ai": "🤖 AI Cadastre Expert",
        "converter": "🔄 CAD / SHP / KML Converter",
        "pdf": "📄 Merge PDF",
        "webapp": "🗺 GeoKadastr Pro Mini App",
        "info": "ℹ️ Info",
        "logout": "🚪 Logout",
        "login_btn": "🔐 Login",
        "reg_btn": "📝 Register",
    },
}

ALL_LOGIN_BTNS = {v["login_btn"] for v in MENU_LABELS.values()}
ALL_REG_BTNS = {v["reg_btn"] for v in MENU_LABELS.values()}
ALL_LOGOUT_BTNS = {v["logout"] for v in MENU_LABELS.values()}
ALL_ADDR_TO_COORD_BTNS = {v["addr_to_coord"] for v in MENU_LABELS.values()}
ALL_COORD_TO_ADDR_BTNS = {v["coord_to_addr"] for v in MENU_LABELS.values()}
ALL_DIST_BTNS = {v["dist"] for v in MENU_LABELS.values()}
ALL_AI_BTNS = {v["ai"] for v in MENU_LABELS.values()}
ALL_CONVERTER_BTNS = {v["converter"] for v in MENU_LABELS.values()}
ALL_PDF_BTNS = {v["pdf"] for v in MENU_LABELS.values()}
ALL_INFO_BTNS = {v["info"] for v in MENU_LABELS.values()} | {"ℹ️ Ma'lumot / VIP"}

ONBOARDING_BUTTONS: dict[str, list[tuple[str, str]]] = {
    "uz": [
        ("🎓 Talaba", "onboard:student"),
        ("📐 Kadastr / Geodeziya", "onboard:cadastre"),
        ("🛰 GIS / Kosmik tahlil", "onboard:gis"),
        ("🏢 Tadbirkor / Yer egasi", "onboard:business"),
        ("🧭 Shunchaki mehmon", "onboard:guest"),
    ],
    "ru": [
        ("🎓 Студент", "onboard:student"),
        ("📐 Кадастр / Геодезия", "onboard:cadastre"),
        ("🛰 ГИС / ДЗЗ", "onboard:gis"),
        ("🏢 Предприниматель", "onboard:business"),
        ("🧭 Просто гость", "onboard:guest"),
    ],
    "en": [
        ("🎓 Student", "onboard:student"),
        ("📐 Cadastre / Geodesy", "onboard:cadastre"),
        ("🛰 GIS / Remote Sensing", "onboard:gis"),
        ("🏢 Business / Landowner", "onboard:business"),
        ("🧭 Just visiting", "onboard:guest"),
    ],
}

ONBOARDING_REPLIES: dict[str, dict[str, str]] = {
    "uz": {
        "student": (
            "🎓 <b>Keling, talaba do‘stim — sessiya va kurs ishlari yaqinlashganda eng kerakli hamroh topildi!</b>\n"
            "Koordinata, azimut, DXF/SHP/KML konvertatsiya yoki AI tushuntirish kerak bo‘lsa, "
            "xuddi yaqin kursdoshdek yordam beraman. Qaysi vazifadan boshlaymiz?"
        ),
        "cadastre": (
            "📐 <b>Keling, dala va kamera ustasi — RTK, kompas va kadastr tili bilan gaplashamiz!</b>\n"
            "Maydon, chegara, koordinata, CAD/SHP/KML almashinuvi va kadastr masalalarida "
            "aniq hisob-kitob bilan xizmatdaman."
        ),
        "gis": (
            "🛰 <b>Keling, fazoviy tahlilchi — sun’iy yo‘ldosh va vektor qatlamlar olamiga xush kelibsiz!</b>\n"
            "GeoJSON, SHP, KML konvertatsiya, fazoviy tahlil va AI maslahatlar bo‘yicha birga ishlaymiz."
        ),
        "business": (
            "🏢 <b>Keling, ishbilarmon — vaqt oltin, ortiqcha ovoragarchiliksiz aniq natijaga o‘tamiz!</b>\n"
            "Joy koordinatasi, manzil tekshiruvi, PDF hujjat birlashtirish yoki tezkor tahlil uchun tayyorman."
        ),
        "guest": (
            "🧭 <b>Keling, qadrdon mehmon — xaritada adashmasdan to‘g‘ri manzilga keldingiz!</b>\n"
            "Pastdagi menyudan xohlagan bo‘limni tanlab, imkoniyatlarni sinab ko‘ring."
        ),
    },
    "ru": {
        "student": (
            "🎓 <b>Добро пожаловать, студент — лучший помощник для курсовых, диплома и практики уже здесь!</b>\n"
            "Координаты, азимут, конвертация DXF/SHP/KML и AI-эксперт всегда под рукой."
        ),
        "cadastre": (
            "📐 <b>Приветствую, мастер поля и камералки — говорим на языке RTK, координат и кадастра!</b>\n"
            "Готов помочь с расчетами, границами и конвертацией геоданных."
        ),
        "gis": (
            "🛰 <b>Добро пожаловать, ГИС-аналитик — мир спутников и векторных слоев открыт!</b>\n"
            "Конвертация форматов, координаты и AI-поддержка к вашим услугам."
        ),
        "business": (
            "🏢 <b>Добро пожаловать — экономим время и сразу переходим к точному результату!</b>\n"
            "Проверка координат, объединение PDF и быстрый анализ готовы к работе."
        ),
        "guest": (
            "🧭 <b>Добро пожаловать, гость — вы попали точно по координатам!</b>\n"
            "Выберите любой раздел в меню ниже и протестируйте возможности бота."
        ),
    },
    "en": {
        "student": (
            "🎓 <b>Welcome, student — your ultimate companion for coursework, thesis, and fieldwork is ready!</b>\n"
            "Coordinates, azimuth, DXF/SHP/KML conversion, and AI guidance are right here."
        ),
        "cadastre": (
            "📐 <b>Welcome, field & office specialist — speaking the language of RTK, boundaries, and cadastre!</b>\n"
            "Ready for precise geodetic calculations and format conversions."
        ),
        "gis": (
            "🛰 <b>Welcome, spatial analyst — step into satellite imagery and vector layers!</b>\n"
            "Format conversions, coordinate lookups, and AI workflows are at your service."
        ),
        "business": (
            "🏢 <b>Welcome — time is valuable, let's get straight to accurate results!</b>\n"
            "Location checks, PDF merging, and quick spatial tools are ready."
        ),
        "guest": (
            "🧭 <b>Welcome, guest — you landed on the exact coordinates!</b>\n"
            "Explore any tool from the menu below."
        ),
    },
}


# ==================== PAROL XAVFSIZLIGI VA SQLITE BAZA ====================

def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", 1)
    return secrets.compare_digest(_hash_password(password, salt), stored_hash)


def _init_db() -> None:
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
                last_seen TEXT NOT NULL,
                lang TEXT NOT NULL DEFAULT 'uz'
            )
            """
        )
        cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        if "lang" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN lang TEXT NOT NULL DEFAULT 'uz'")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                login TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                telegram_user_id INTEGER,
                created_at TEXT NOT NULL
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
                INSERT INTO users (user_id, first_name, username, starts_count, first_seen, last_seen, lang)
                VALUES (?, ?, ?, 1, ?, ?, 'uz')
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


def _get_user_lang(user_id: int) -> str:
    if not user_id:
        return "uz"
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT lang FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return str(row[0]) if row and row[0] in ("uz", "ru", "en") else "uz"


def _set_user_lang(user_id: int, lang: str) -> None:
    if not user_id or lang not in ("uz", "ru", "en"):
        return
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang, user_id))
        conn.commit()


def _get_logged_in_login(user_id: int) -> str | None:
    if not user_id:
        return None
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT login FROM accounts WHERE telegram_user_id = ?",
            (user_id,),
        ).fetchone()
    return str(row[0]) if row else None


def _get_recent_users(limit: int = 50) -> tuple[int, list[tuple[Any, ...]]]:
    with sqlite3.connect(DB_PATH) as conn:
        total_row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        total = int(total_row[0]) if total_row else 0
        rows = conn.execute(
            """
            SELECT u.user_id, u.first_name, u.username, u.starts_count, u.last_seen, a.login, u.lang
            FROM users u
            LEFT JOIN accounts a ON a.telegram_user_id = u.user_id
            ORDER BY u.last_seen DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return total, rows


# ==================== FSM VA KLAVIATURALAR ====================

class AuthStates(StatesGroup):
    reg_login = State()
    reg_password = State()
    login_username = State()
    login_password = State()


class BotStates(StatesGroup):
    waiting_address_to_coord = State()
    waiting_coord_to_address = State()
    waiting_distance_points = State()
    waiting_ai_question = State()
    waiting_pdf_merge = State()
    waiting_converter_file = State()


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="set_lang:uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang:ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang:en"),
            ]
        ]
    )


def onboarding_keyboard(lang: str = "uz") -> InlineKeyboardMarkup:
    items = ONBOARDING_BUTTONS.get(lang, ONBOARDING_BUTTONS["uz"])
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(items), 2):
        pair = items[i : i + 2]
        rows.append([InlineKeyboardButton(text=t, callback_data=cb) for t, cb in pair])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def auth_keyboard(lang: str = "uz") -> ReplyKeyboardMarkup:
    L = MENU_LABELS.get(lang, MENU_LABELS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=L["login_btn"]), KeyboardButton(text=L["reg_btn"])]],
        resize_keyboard=True,
    )


def main_menu_keyboard(lang: str = "uz") -> ReplyKeyboardMarkup:
    L = MENU_LABELS.get(lang, MENU_LABELS["uz"])
    rows: list[list[KeyboardButton]] = [
        [KeyboardButton(text=L["addr_to_coord"]), KeyboardButton(text=L["coord_to_addr"])],
        [KeyboardButton(text=L["dist"]), KeyboardButton(text=L["ai"])],
        [KeyboardButton(text=L["converter"]), KeyboardButton(text=L["pdf"])],
        [KeyboardButton(text=L["info"]), KeyboardButton(text=L["logout"])],
    ]
    if MINI_APP_URL.startswith("https://"):
        rows.insert(3, [KeyboardButton(text=L["webapp"], web_app=WebAppInfo(url=MINI_APP_URL))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_inline_keyboard(lang: str = "uz") -> InlineKeyboardMarkup:
    label = "❌ Отмена" if lang == "ru" else "❌ Cancel" if lang == "en" else "❌ Bekor qilish"
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, callback_data="cancel_action")]]
    )


def converter_format_keyboard(src_crs: str = "wgs84", lang: str = "uz") -> InlineKeyboardMarkup:
    wgs_mark = "✅ " if src_crs != "utm" else ""
    utm_mark = "✅ " if src_crs == "utm" else ""
    cancel_lbl = "❌ Отмена" if lang == "ru" else "❌ Cancel" if lang == "en" else "❌ Bekor qilish"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📦 SHP (.zip)", callback_data="conv_out:shp"),
                InlineKeyboardButton(text="🌍 KML", callback_data="conv_out:kml"),
                InlineKeyboardButton(text="🌐 KMZ", callback_data="conv_out:kmz"),
            ],
            [
                InlineKeyboardButton(text="📐 DXF (CAD)", callback_data="conv_out:dxf"),
                InlineKeyboardButton(text="🗺 GeoJSON", callback_data="conv_out:geojson"),
                InlineKeyboardButton(text="📊 CSV + WKT", callback_data="conv_out:csv"),
            ],
            [
                InlineKeyboardButton(text=f"{wgs_mark}WGS84", callback_data="conv_src:wgs84"),
                InlineKeyboardButton(text=f"{utm_mark}UTM 42N", callback_data="conv_src:utm"),
            ],
            [
                InlineKeyboardButton(text=cancel_lbl, callback_data="cancel_action"),
            ],
        ]
    )


# ==================== LOGIN TEKSHIRUVCHI MIDDLEWARE ====================

class AuthMiddleware(BaseMiddleware):
    ALLOWED_PUBLIC_TEXTS = {"/start"} | ALL_LOGIN_BTNS | ALL_REG_BTNS

    async def __call__(
        self,
        handler: Any,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.from_user:
            uid = event.from_user.id
            text = (event.text or "").strip()
            state: FSMContext | None = data.get("state")
            current_state = await state.get_state() if state else None
            lang = _get_user_lang(uid)

            if (
                text in self.ALLOWED_PUBLIC_TEXTS
                or (current_state and current_state.startswith("AuthStates:"))
            ):
                return await handler(event, data)

            if not _get_logged_in_login(uid):
                msg_text = (
                    "🔒 <b>Требуется вход в систему.</b>\nВойдите по логину и паролю или зарегистрируйтесь:"
                    if lang == "ru"
                    else "🔒 <b>Login required.</b>\nPlease sign in with your login & password or register:"
                    if lang == "en"
                    else "🔒 <b>Tizimga kirish talab etiladi.</b>\n"
                    "Botdan foydalanish uchun avval o‘z <b>login va parolingiz</b> bilan kiring yoki ro‘yxatdan o‘ting:"
                )
                await event.answer(msg_text, reply_markup=auth_keyboard(lang))
                return None

        return await handler(event, data)


# ==================== GEODATA VA AI YORDAMCHILARI ====================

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
    lang: str = "uz",
) -> tuple[str | None, str | None]:
    if not GEMINI_API_KEY:
        return None, "GEMINI_API_KEY kiritilmagan"

    lang_hint = (
        "Javobni rus tilida bering."
        if lang == "ru"
        else "Answer in English."
        if lang == "en"
        else "Javoblarni aniq, tushunarli va o'zbek tilida bering."
    )
    system_prompt = (
        "Siz geodeziya, kartografiya, yer kadastri va O'zbekiston yer "
        f"qonunchiligi bo'yicha tajribali AI ekspertsiz. {lang_hint}"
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
                    return "\n".join(texts), None
            last_err = f"Gemini bo'sh javob qaytardi ({model_name})"
        except urllib.error.HTTPError as exc:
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
    lang: str = "uz",
) -> tuple[str | None, str | None]:
    if not OPENAI_API_KEY:
        return None, "OPENAI_API_KEY kiritilmagan"

    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    lang_hint = (
        "Отвечайте на русском языке."
        if lang == "ru"
        else "Answer in English."
        if lang == "en"
        else "Javoblarni aniq, tushunarli va o'zbek tilida bering."
    )
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "Siz geodeziya, kartografiya, yer kadastri va O'zbekiston yer "
                f"qonunchiligi bo'yicha tajribali AI ekspertsiz. {lang_hint}"
            ),
        }
    ]
    for msg in (history or [])[-10:]:
        if msg.get("role") in ("user", "assistant") and msg.get("content"):
            messages.append({"role": msg["role"], "content": msg["content"]})

    prompt = (user_text or "").strip() or "Assalomu alaykum!"
    if image_bytes:
        prompt = f"{prompt}\n[Image attached]"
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
    lang: str = "uz",
) -> str:
    gem_ans, gem_err = _call_gemini_api(user_text, image_bytes=image_bytes, history=history, lang=lang)
    if gem_ans:
        return gem_ans

    oa_ans, oa_err = _call_openai_api(user_text, image_bytes=image_bytes, history=history, lang=lang)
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


# ==================== /START -> TIL -> LOGIN -> KREATIV TANISHUV ====================

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    uid = user.id if user else 0
    first_name = user.first_name if user and user.first_name else "Do‘stim"
    username = f"@{user.username}" if user and user.username else "username yo'q"

    is_new = False
    starts_count = 1
    if uid:
        is_new, starts_count = _record_user_start(uid, first_name, username)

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

    await message.answer(
        f"Assalomu alaykum, <b>{html.escape(first_name)}</b>!\n\n"
        "Avval tilni tanlang — shundan keyin barcha menyular tanlangan tilda ishlaydi:",
        reply_markup=language_keyboard(),
    )


@router.callback_query(F.data.startswith("set_lang:"))
async def cb_set_lang(callback: CallbackQuery) -> None:
    lang = callback.data.split(":", 1)[1]
    uid = callback.from_user.id if callback.from_user else 0
    first_name = (
        callback.from_user.first_name
        if callback.from_user and callback.from_user.first_name
        else "Do‘stim"
    )
    _set_user_lang(uid, lang)
    logged_login = _get_logged_in_login(uid)

    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass

        if not logged_login:
            auth_prompt = (
                "🔒 <b>Авторизация:</b> войдите с логином и паролем или зарегистрируйтесь:"
                if lang == "ru"
                else "🔒 <b>Sign in:</b> enter your login & password or create a new account:"
                if lang == "en"
                else "🔒 <b>Tizimga kirish:</b> login va parolingiz bilan kiring yoki yangi hisob oching:"
            )
            await callback.message.answer(auth_prompt, reply_markup=auth_keyboard(lang))
        else:
            onboard_prompt = (
                f"👋 Привет, <b>{html.escape(first_name)}</b>! Давайте познакомимся — кто вы по направлению?"
                if lang == "ru"
                else f"👋 Hi, <b>{html.escape(first_name)}</b>! Let's get acquainted — what describes you best?"
                if lang == "en"
                else f"👋 Keling, <b>{html.escape(first_name)}</b>! Tanishib olaylik — siz qaysi yo‘nalishdansiz?"
            )
            menu_ready = (
                f"✅ Язык выбран · Аккаунт: <code>{html.escape(logged_login)}</code>"
                if lang == "ru"
                else f"✅ Language saved · Account: <code>{html.escape(logged_login)}</code>"
                if lang == "en"
                else f"✅ Til tanlandi · Hisob: <code>{html.escape(logged_login)}</code>"
            )
            await callback.message.answer(onboard_prompt, reply_markup=onboarding_keyboard(lang))
            await callback.message.answer(menu_ready, reply_markup=main_menu_keyboard(lang))

    await callback.answer("OK")


@router.callback_query(F.data.startswith("onboard:"))
async def cb_onboarding(callback: CallbackQuery) -> None:
    role = callback.data.split(":", 1)[1]
    uid = callback.from_user.id if callback.from_user else 0
    lang = _get_user_lang(uid)
    reply_text = ONBOARDING_REPLIES.get(lang, ONBOARDING_REPLIES["uz"]).get(role)
    if not reply_text:
        await callback.answer("OK")
        return

    if callback.message:
        try:
            await callback.message.edit_text(reply_text)
        except Exception:
            await callback.message.answer(reply_text)
    await callback.answer("👍")


@router.message(Command("logout"))
@router.message(F.text.in_(ALL_LOGOUT_BTNS))
async def cmd_logout(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE accounts SET telegram_user_id = NULL WHERE telegram_user_id = ?",
            (uid,),
        )
        conn.commit()
    txt = (
        "Вы вышли из аккаунта. Введите логин и пароль для входа:"
        if lang == "ru"
        else "Logged out. Enter your login and password to sign in again:"
        if lang == "en"
        else "Hisobdan chiqdingiz. Qayta kirish uchun login va parolingizni kiriting:"
    )
    await message.answer(txt, reply_markup=auth_keyboard(lang))


@router.message(F.text.in_(ALL_REG_BTNS))
async def start_register(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(AuthStates.reg_login)
    txt = (
        "Введите новый <b>логин</b> (4–24 символа: латиница, цифры или <code>_</code>):"
        if lang == "ru"
        else "Enter a new <b>login</b> (4–24 chars: letters, numbers, or <code>_</code>):"
        if lang == "en"
        else "Yangi <b>login</b> kiriting (4–24 ta lotin harfi, raqam yoki <code>_</code>, masalan: <code>ortiq_geo</code>):"
    )
    await message.answer(txt, reply_markup=cancel_inline_keyboard(lang))


@router.message(AuthStates.reg_login)
async def process_reg_login(message: Message, state: FSMContext) -> None:
    login = (message.text or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{4,24}", login):
        await message.answer("Login: 4–24 ta belgi (<code>a-z</code>, <code>0-9</code>, <code>_</code>).")
        return

    with sqlite3.connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM accounts WHERE login = ?", (login,)).fetchone()
    if exists:
        await message.answer("Bu login band. Boshqa login kiriting:")
        return

    await state.update_data(reg_login=login)
    await state.set_state(AuthStates.reg_password)
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    txt = (
        "Теперь введите <b>пароль</b> (минимум 4 символа):"
        if lang == "ru"
        else "Now enter a <b>password</b> (at least 4 characters):"
        if lang == "en"
        else "Endi <b>parol</b> kiriting (kamida 4 ta belgi):"
    )
    await message.answer(txt)


@router.message(AuthStates.reg_password)
async def process_reg_password(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    first_name = (
        message.from_user.first_name
        if message.from_user and message.from_user.first_name
        else "Do‘stim"
    )
    password = (message.text or "").strip()
    if len(password) < 4:
        await message.answer("Parol kamida 4 ta belgidan iborat bo‘lsin:")
        return

    data = await state.get_data()
    login = data["reg_login"]
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE accounts SET telegram_user_id = NULL WHERE telegram_user_id = ?", (uid,))
        conn.execute(
            "INSERT INTO accounts (login, password_hash, telegram_user_id, created_at) VALUES (?, ?, ?, ?)",
            (login, _hash_password(password), uid, now_str),
        )
        conn.commit()

    try:
        await message.delete()
    except Exception:
        pass

    await state.clear()
    await message.answer(
        f"✅ Ro‘yxatdan o‘tish yakunlandi (<code>{html.escape(login)}</code>)!\n"
        f"Keling, <b>{html.escape(first_name)}</b>, tanishib olaylik — siz kim sifatida kirdingiz?",
        reply_markup=onboarding_keyboard(lang),
    )
    await message.answer(
        "Asosiy menyu tayyor:",
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_LOGIN_BTNS))
async def start_login(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(AuthStates.login_username)
    txt = (
        "Введите ваш <b>логин</b>:"
        if lang == "ru"
        else "Enter your <b>login</b>:"
        if lang == "en"
        else "Loginingizni kiriting:"
    )
    await message.answer(txt, reply_markup=cancel_inline_keyboard(lang))


@router.message(AuthStates.login_username)
async def process_login_username(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    login = (message.text or "").strip().lower()
    await state.update_data(login_username=login)
    await state.set_state(AuthStates.login_password)
    txt = (
        "Введите <b>пароль</b>:"
        if lang == "ru"
        else "Enter your <b>password</b>:"
        if lang == "en"
        else "Parolingizni kiriting:"
    )
    await message.answer(txt)


@router.message(AuthStates.login_password)
async def process_login_password(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    first_name = (
        message.from_user.first_name
        if message.from_user and message.from_user.first_name
        else "Do‘stim"
    )
    password = (message.text or "").strip()
    data = await state.get_data()
    login = data.get("login_username", "")

    try:
        await message.delete()
    except Exception:
        pass

    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT password_hash FROM accounts WHERE login = ?",
            (login,),
        ).fetchone()
        if not row or not _verify_password(password, str(row[0])):
            await state.clear()
            await message.answer(
                "❌ Login yoki parol noto‘g‘ri. Qaytadan kirish tugmasini bosing.",
                reply_markup=auth_keyboard(lang),
            )
            return

        conn.execute("UPDATE accounts SET telegram_user_id = NULL WHERE telegram_user_id = ?", (uid,))
        conn.execute("UPDATE accounts SET telegram_user_id = ? WHERE login = ?", (uid, login))
        conn.commit()

    await state.clear()
    await message.answer(
        f"✅ Xush kelibsiz, <b>{html.escape(first_name)}</b> (<code>{html.escape(login)}</code>)!\n"
        "Tanishib olaylik — qaysi yo‘nalish bo‘yicha kirdingiz?",
        reply_markup=onboarding_keyboard(lang),
    )
    await message.answer(
        "Asosiy menyu:",
        reply_markup=main_menu_keyboard(lang),
    )


# ==================== ADMIN BUYRUQLARI ====================

@router.message(Command("adduser"))
async def cmd_adduser(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    if ADMIN_ID is None or uid != ADMIN_ID:
        await message.answer("Bu buyruq faqat administrator uchun.")
        return

    parts = (message.text or "").split()
    if len(parts) < 3:
        await message.answer("Foydalanish: <code>/adduser login parol</code>")
        return

    login = parts[1].strip().lower()
    password = parts[2].strip()
    if not re.fullmatch(r"[a-z0-9_]{4,24}", login) or len(password) < 4:
        await message.answer("Login (4–24 belgi, a-z0-9_) va parol (kamida 4 belgi) talab qilinadi.")
        return

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO accounts (login, password_hash, telegram_user_id, created_at)
            VALUES (?, ?, NULL, ?)
            ON CONFLICT(login) DO UPDATE SET password_hash = excluded.password_hash
            """,
            (login, _hash_password(password), now_str),
        )
        conn.commit()

    await message.answer(
        f"✅ Hisob saqlandi:\n• Login: <code>{html.escape(login)}</code>\n• Parol: <code>{html.escape(password)}</code>"
    )


@router.message(Command("users"))
async def cmd_users(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    if ADMIN_ID is None or uid != ADMIN_ID:
        await message.answer("Bu buyruq faqat administrator uchun.")
        return

    total, rows = _get_recent_users(limit=50)
    if not rows:
        await message.answer("Hozircha foydalanuvchilar ro'yxati bo'sh.")
        return

    lines = [f"<b>👥 Foydalanuvchilar (jami: {total} ta, oxirgi {len(rows)} ta):</b>\n"]
    for idx, (u_id, f_name, u_name, cnt, last_seen, acc_login, u_lang) in enumerate(rows, start=1):
        login_tag = f" · Login: <code>{html.escape(str(acc_login))}</code>" if acc_login else ""
        lines.append(
            f"{idx}. <b>{html.escape(str(f_name or '-'))}</b> "
            f"(<code>{html.escape(str(u_name or '-'))}</code>) · ID: <code>{u_id}</code>"
            f"{login_tag} · [{html.escape(str(u_lang or 'uz'))}] · <b>{cnt}</b>x · <i>{html.escape(str(last_seen))}</i>"
        )

    text_out = "\n".join(lines)
    for start_idx in range(0, len(text_out), 3900):
        await message.answer(text_out[start_idx : start_idx + 3900])


# ==================== CAD / SHP / KML KONVERTOR ====================

@router.message(F.text.in_(ALL_CONVERTER_BTNS))
async def start_converter(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_converter_file)
    await state.update_data(conv_src_crs="wgs84")
    await message.answer(
        "<b>🔄 Professional Geokonvertor</b>\n\n"
        "Fayl yuboring: <code>.dxf</code> (CAD), <code>.zip</code> (SHP), "
        "<code>.kml</code>, <code>.kmz</code> yoki <code>.geojson</code>.\n"
        "Agar kiruvchi fayl metrik/UTM koordinatada bo‘lsa, pastdan avval "
        "<b>UTM 42N</b> ni belgilang:",
        reply_markup=converter_format_keyboard("wgs84", lang),
    )


@router.callback_query(F.data.startswith("conv_src:"))
async def cb_conv_src(callback: CallbackQuery, state: FSMContext) -> None:
    src = callback.data.split(":", 1)[1]
    uid = callback.from_user.id if callback.from_user else 0
    lang = _get_user_lang(uid)
    await state.update_data(conv_src_crs=src)
    label = "UTM 42N (metr)" if src == "utm" else "WGS84 (gradus)"
    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=converter_format_keyboard(src, lang))
        except Exception:
            pass
    await callback.answer(f"CRS: {label}")


@router.callback_query(F.data.startswith("conv_out:"))
async def cb_conv_out(callback: CallbackQuery, state: FSMContext) -> None:
    target_fmt = callback.data.split(":", 1)[1]
    uid = callback.from_user.id if callback.from_user else 0
    lang = _get_user_lang(uid)
    data = await state.get_data()
    file_bytes: bytes | None = data.get("conv_file_bytes")
    file_name: str = data.get("conv_file_name") or "converted"
    src_crs: str = data.get("conv_src_crs") or "wgs84"

    if not file_bytes:
        await callback.answer("Avval fayl yuboring!", show_alert=True)
        return

    await callback.answer("Konvertatsiya qilinmoqda...")
    loop = asyncio.get_running_loop()

    try:
        feats = await loop.run_in_executor(None, gc.parse_uploaded_file, file_name, file_bytes)
        base_stem = re.sub(r"\.[^.]+$", "", file_name) or "geokadastr_output"
        out_bytes, out_name, _mime = await loop.run_in_executor(
            None,
            lambda: gc.convert_features(
                feats,
                target_fmt=target_fmt,
                source_crs=src_crs,
                target_crs="utm" if target_fmt == "dxf" and src_crs == "utm" else "wgs84",
                utm_zone=42,
                utm_north=True,
                base_name=base_stem,
            ),
        )
    except Exception as exc:
        if callback.message:
            await callback.message.answer(
                f"❌ Konvertatsiya xatosi: <code>{html.escape(str(exc))}</code>",
                reply_markup=main_menu_keyboard(lang),
            )
        return

    await state.clear()
    doc_file = BufferedInputFile(out_bytes, filename=out_name)
    if callback.message:
        await callback.message.answer_document(
            document=doc_file,
            caption=(
                f"✅ Tayyor: <b>{html.escape(out_name)}</b>\n"
                f"• Obyektlar soni: <b>{len(feats)}</b> ta\n"
                f"• Format: <code>{html.escape(target_fmt.upper())}</code>"
            ),
            reply_markup=main_menu_keyboard(lang),
        )


@router.message(BotStates.waiting_converter_file, F.document)
async def collect_converter_file(message: Message, state: FSMContext) -> None:
    doc = message.document
    if not doc:
        return
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    fname = doc.file_name or "input.dat"
    buf = io.BytesIO()
    await message.bot.download(doc, destination=buf)
    data = await state.get_data()
    src_crs = data.get("conv_src_crs") or "wgs84"
    await state.update_data(conv_file_bytes=buf.getvalue(), conv_file_name=fname)
    await message.answer(
        f"📥 <b>{html.escape(fname)}</b> qabul qilindi.\n"
        "Endi qaysi formatga o‘tkazishni tanlang:",
        reply_markup=converter_format_keyboard(src_crs, lang),
    )


# ==================== QOLGAN ASOSIY BO'LIMLAR ====================

@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await message.answer(
        "<b>GeoKadastr Pro — Buyruqlar va bo'limlar:</b>\n"
        "• <code>/start</code> — til tanlash, tanishuv va menyuni yangilash\n"
        "• <code>/logout</code> — hisobdan chiqish\n"
        "• <code>/status</code> — tizim holati",
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    logged_login = _get_logged_in_login(uid) or "-"
    has_geo_fn = callable(getattr(gu, "geocode_text_address", None))
    await message.answer(
        "<b>Bot holati:</b>\n"
        f"• Faol login: <code>{html.escape(logged_login)}</code> (<code>{html.escape(lang)}</code>)\n"
        f"• Rejim: <b>Webhook (<code>{html.escape(WEBHOOK_PATH)}</code>)</b>\n"
        f"• <code>BOT_TOKEN</code>: ✅ mavjud\n"
        f"• <code>BASE_URL</code>: ✅ {html.escape(BASE_URL)}\n"
        f"• <code>WEBHOOK_SECRET</code>: ✅ mavjud\n"
        f"• <code>ADMIN_ID</code>: {'✅ ' + str(ADMIN_ID) if ADMIN_ID else '⚠️ kiritilmagan'}\n"
        f"• <code>GEMINI_API_KEY</code>: {'✅ mavjud' if GEMINI_API_KEY else '⚠️ kiritilmagan'}\n"
        f"• <code>OPENAI_API_KEY</code>: {'✅ mavjud' if OPENAI_API_KEY else '⚠️ kiritilmagan'}\n"
        f"• <code>MINI_APP_URL</code>: <code>{html.escape(MINI_APP_URL)}</code>\n"
        f"• <code>geocode_text_address</code>: {'✅ tayyor' if has_geo_fn else '❌ yo‘q'}",
        reply_markup=main_menu_keyboard(lang),
    )


@router.callback_query(F.data == "cancel_action")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    # Faqat joriy amal holatini bekor qilamiz, til va akkaunt holatini saqlaymiz
    await state.clear()
    uid = callback.from_user.id if callback.from_user else 0
    lang = _get_user_lang(uid)
    kb = main_menu_keyboard(lang) if _get_logged_in_login(uid) else auth_keyboard(lang)
    msg = (
        "Действие отменено. Выберите пункт меню:"
        if lang == "ru"
        else "Action cancelled. Choose a menu item:"
        if lang == "en"
        else "Amal bekor qilindi. Asosiy menyudasiz:"
    )
    if callback.message:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.message.answer(msg, reply_markup=kb)
    await callback.answer("Bekor qilindi")


@router.message(F.location)
async def handle_user_location(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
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
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_ADDR_TO_COORD_BTNS))
async def ask_address_for_coord(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_address_to_coord)
    await message.answer(
        "Hudud yoki manzil nomini yuboring.\n"
        "Masalan: <code>Yakkabog' tumani</code>",
        reply_markup=cancel_inline_keyboard(lang),
    )


@router.message(BotStates.waiting_address_to_coord)
async def handle_address_to_coord(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    query = (message.text or "").strip()
    if not query:
        await message.answer("Iltimos, manzil matnini yuboring.")
        return

    if not callable(getattr(gu, "geocode_text_address", None)):
        await state.clear()
        await message.answer(
            "<code>geo_utils.py</code> ichida <code>geocode_text_address</code> topilmadi.",
            reply_markup=main_menu_keyboard(lang),
        )
        return

    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, gu.geocode_text_address, query)
    await state.clear()

    if not result:
        await message.answer(
            f"«<b>{html.escape(query)}</b>» bo'yicha koordinatalar topilmadi.",
            reply_markup=main_menu_keyboard(lang),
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
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_COORD_TO_ADDR_BTNS))
async def ask_coord_for_address(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_coord_to_address)
    await message.answer(
        "Koordinatalarni <code>lat, lon</code> ko'rinishida yuboring.\n"
        "Masalan: <code>38.9400, 66.7100</code>",
        reply_markup=cancel_inline_keyboard(lang),
    )


@router.message(BotStates.waiting_coord_to_address)
async def handle_coord_to_address(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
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
            reply_markup=main_menu_keyboard(lang),
        )
        return

    await message.answer(
        "<b>🗺 Manzil ma'lumoti:</b>\n"
        f"• Koordinata: <code>{lat:.6f}, {lon:.6f}</code>\n"
        f"• Hudud: <b>{html.escape(str(info.get('region') or 'Aniqlanmadi'))}</b>\n"
        f"• Manzil: {html.escape(str(info.get('display_name') or ''))}",
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_DIST_BTNS))
async def ask_distance_points(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_distance_points)
    await message.answer(
        "4 ta son yuboring: <code>lat1, lon1, lat2, lon2</code>",
        reply_markup=cancel_inline_keyboard(lang),
    )


@router.message(BotStates.waiting_distance_points)
async def handle_distance_points(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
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
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_AI_BTNS))
async def ask_ai_question(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_ai_question)
    await message.answer(
        "Kadastr, geodeziya yoki yer masalalari bo'yicha savolingizni yozing:",
        reply_markup=cancel_inline_keyboard(lang),
    )


@router.message(BotStates.waiting_ai_question)
async def handle_ai_question(message: Message, state: FSMContext) -> None:
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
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
    history = _get_history(uid)

    loop = asyncio.get_running_loop()
    answer_text = await loop.run_in_executor(
        None, _call_ai_expert, user_text, image_bytes, history, lang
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
            reply_markup=main_menu_keyboard(lang),
        )


@router.message(F.text.in_(ALL_PDF_BTNS))
async def ask_pdf_files(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    await state.set_state(BotStates.waiting_pdf_merge)
    await state.update_data(pdfs=[])
    await message.answer(
        "Kamida 2 ta <b>PDF</b> fayl yuboring, keyin <code>/merge</code> deb yozing.",
        reply_markup=cancel_inline_keyboard(lang),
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
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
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
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.text.in_(ALL_INFO_BTNS))
async def show_info(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    logged_login = _get_logged_in_login(uid) or "-"
    await message.answer(
        "<b>GeoKadastr Pro — Ma'lumot</b>\n"
        f"• Faol hisob: <code>{html.escape(logged_login)}</code> · Til: <code>{html.escape(lang)}</code>\n"
        "• Manzil va koordinata aniqlash\n"
        "• Masofa, azimut va maydon hisoblash\n"
        "• Lokatsiya yuborilganda xarita sxemasi\n"
        "• CAD / SHP / KML / KMZ / GeoJSON / CSV konvertor\n"
        "• PDF hujjatlarni birlashtirish\n"
        "• AI Kadastr Ekspert va Mini App xaritasi\n"
        "• Buyruqlar: <code>/start</code>, <code>/help</code>, <code>/status</code>, <code>/logout</code>",
        reply_markup=main_menu_keyboard(lang),
    )


@router.message(F.web_app_data)
async def handle_webapp_data(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id if message.from_user else 0
    lang = _get_user_lang(uid)
    raw = message.web_app_data.data if message.web_app_data else ""
    try:
        parsed = json.loads(raw)
    except Exception:
        await message.answer(
            f"<b>📡 Mini App ma'lumoti:</b>\n<code>{html.escape(raw[:3500])}</code>",
            reply_markup=main_menu_keyboard(lang),
        )
        return

    if isinstance(parsed, dict):
        if parsed.get("action") == "ai_expert" and parsed.get("query"):
            q = str(parsed["query"]).strip()
            wait_msg = await message.answer("🧠 Mini App so'rovi bo'yicha AI javob tayyorlamoqda...")
            loop = asyncio.get_running_loop()
            ans = await loop.run_in_executor(None, _call_ai_expert, q, None, _get_history(uid), lang)
            _append_history(uid, "user", q)
            _append_history(uid, "assistant", ans)
            try:
                await wait_msg.delete()
            except Exception:
                pass
            safe_ans = html.escape(ans)
            for chunk_start in range(0, len(safe_ans), 3900):
                await message.answer(
                    safe_ans[chunk_start : chunk_start + 3900],
                    reply_markup=main_menu_keyboard(lang),
                )
            return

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
        await message.answer(summary, reply_markup=main_menu_keyboard(lang))
    else:
        pretty = html.escape(json.dumps(parsed, ensure_ascii=False, indent=2))
        await message.answer(
            f"<b>📡 Mini App JSON:</b>\n<pre>{pretty[:3500]}</pre>",
            reply_markup=main_menu_keyboard(lang),
        )


# ==================== WEBHOOK (AIOHTTP) ISHGA TUSHIRISH ====================

async def _healthcheck(_request: web.Request) -> web.Response:
    # Hosting health-check so'rovlari uchun tezkor 200 OK javob
    return web.Response(text="OK")


def _build_storage() -> Any:
    # Bir nechta replika ishlaganda REDIS_URL orqali umumiy FSM holatini saqlash
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        from aiogram.fsm.storage.redis import RedisStorage

        return RedisStorage.from_url(redis_url)
    return MemoryStorage()


async def on_startup(bot: Bot) -> None:
    # Bot ishga tushganda maxfiy token bilan webhook o'rnatish va kutilayotgan update'larni tozalash
    webhook_url = f"{BASE_URL}{WEBHOOK_PATH}"
    await bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET,
        drop_pending_updates=True,
    )
    logger.info("Webhook o'rnatildi: %s", webhook_url)


def main() -> None:
    # Bazani tayyorlash, Bot va Dispatcher'ni webhook rejimida sozlash
    _init_db()
    with tempfile.TemporaryDirectory():
        pass

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=_build_storage())
    dp.message.middleware(AuthMiddleware())
    dp.include_router(router)
    dp.startup.register(on_startup)

    app = web.Application()
    app.router.add_get("/", _healthcheck)
    app.router.add_get("/health", _healthcheck)

    # Telegram webhook so'rovlarini secret_token orqali tekshirib qabul qilish
    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET,
    ).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    # PORT o'zgaruvchisini muhitdan o'qib, aiohttp web serverni ishga tushirish
    port = int(os.environ.get("PORT", 8080))
    logger.info("GeoKadastr Pro webhook server 0.0.0.0:%s da ishga tushmoqda...", port)
    web.run_app(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
