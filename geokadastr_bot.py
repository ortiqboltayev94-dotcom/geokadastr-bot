import os
import re
import time
import random
import shutil
import asyncio
import tempfile
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    BufferedInputFile,
)

import database as db
import geo_utils as gu

# --- ASOSIY SOZLAMALAR ---
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("9290322468:AAErFsd1UmnkBxBCYLQgYfZfBIzQ2Q47CFI")
ADMIN_ID = int(os.getenv("ADMIN", "727858064"))
CARD_NUMBER = os.getenv("CARD_NUMBER", "9860 3501 4615 8315")
CARD_HOLDER = os.getenv("CARD_HOLDER", "ORTIQ BOLTAYEV")
BASE_VIP_PRICE = int(os.getenv("BASE_VIP_PRICE", "29000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "geo_kadastr_2026")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

PENDING_PAYMENTS = {}
USER_LAST_COORDS = {}
USER_PDF_FILES = {}
USER_AI_HISTORY = {}


class GeoStates(StatesGroup):
    waiting_coord = State()
    waiting_polygon = State()
    waiting_distance = State()
    waiting_buffer = State()
    waiting_address = State()
    waiting_spatial_file = State()
    waiting_cad_num = State()
    waiting_split = State()
    waiting_geotag_loc = State()
    waiting_geotag_photo = State()
    waiting_ai = State()
    waiting_pdf_merge = State()
    waiting_lex = State()


TEXTS = {
    "uz": {
        "welcome": (
            "🌍 **GeoKadastr Pro (@kadastr_geo_bot)** tizimiga xush kelibsiz!\n\n"
            "Barcha kadastr, geodeziya va sun'iy intellekt vositalari bir joyda:\n"
            "• 🛰 Lokatsiya tahlili + Yer toifasi + Qizil chiziq tekshiruvi\n"
            "• 🤖 AI Kadastr Ekspert (Suhbat xotirasi + hujjat/rasm tahlili)\n"
            "• 📚 Lex.uz Qonun / Qarorlar (Jonli qidiruv + AI RAG tahlil)\n"
            "• 🏢 Kadastr raqami bo'yicha qidiruv\n"
            "• 📡 GNSS/RTK (.csv/.txt/.dat) ➔ AutoCAD DXF\n"
            "• ✂️ Uchastkani teng bo'laklarga bo'lish\n"
            "• 📸 GeoTag GPS foto shtamp\n"
            "• 📑 PDF birlashtirish & varaq o'chirish\n\n"
            "👇 Kerakli bo'limni tanlang yoki to'g'ridan-to'g'ri **Lokatsiya** yuboring:"
        ),
        "btn_loc": "📍 Lokatsiya (Tahlil + Qizil chiziq)",
        "btn_ai": "🤖 AI Kadastr Ekspert",
        "btn_lex": "📚 Lex.uz Qonun / Qaror",
        "btn_cad": "🏢 Kadastr raqami",
        "btn_coord": "🔄 Koordinata konvertor",
        "btn_poly": "📐 Poligon & DXF / Vedomost",
        "btn_split": "✂️ Uchastkani bo'lish",
        "btn_rtk": "📡 GNSS/RTK & GIS fayllar",
        "btn_geotag": "📸 GeoTag Foto shtamp",
        "btn_dist": "📏 Masofa va Azimut",
        "btn_buf": "⭕ Bufer zonasi",
        "btn_addr": "🔎 Manzil ➔ Koordinata",
        "btn_pdf": "📑 PDF birlashtirish",
        "btn_vip": "Profil",
        "btn_lang": "🌐 Til / Язык",
        "limit_reached": (
            "⚠️ **Kunlik bepul limit (5/5) tugadi!**\n\n"
            "Cheksiz foydalanish uchun **💎 VIP / Profil** bo'limidan VIP obunani faollashtiring."
        ),
    },
    "ru": {
        "welcome": (
            "🌍 Добро пожаловать в **GeoKadastr Pro (@kadastr_geo_bot)**!\n\n"
            "👇 Выберите раздел или отправьте **Геолокацию**:"
        ),
        "btn_loc": "📍 Локация (Анализ + Красная линия)",
        "btn_ai": "🤖 AI Кадастр Эксперт",
        "btn_lex": "📚 Lex.uz Законы / Решения",
        "btn_cad": "🏢 Кадастровый номер",
        "btn_coord": "🔄 Конвертер координат",
        "btn_poly": "📐 Полигон & DXF / Ведомость",
        "btn_split": "✂️ Раздел участка",
        "btn_rtk": "📡 GNSS/RTK & GIS файлы",
        "btn_geotag": "📸 GeoTag Фото штамп",
        "btn_dist": "📏 Расстояние и Азимут",
        "btn_buf": "⭕ Буферная зона",
        "btn_addr": "🔎 Адрес ➔ Координаты",
        "btn_pdf": "📑 Объединить PDF",
        "btn_vip": "Профиль",
        "btn_lang": "🌐 Til / Язык",
        "limit_reached": "⚠️ **Дневной бесплатный лимит (5/5) исчерпан!**\n\nАктивируйте **💎 VIP / Профиль**.",
    },
}


def t_user(uid: int):
    u = db.get_user(uid)
    lang = u.get("lang", "uz")
    if lang not in TEXTS:
        lang = "uz"
    return TEXTS[lang], u


def main_menu(lang: str = "uz") -> ReplyKeyboardMarkup:
    t = TEXTS.get(lang, TEXTS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t["btn_loc"], request_location=True)],
            [KeyboardButton(text=t["btn_ai"]), KeyboardButton(text=t["btn_lex"])],
            [KeyboardButton(text=t["btn_cad"]), KeyboardButton(text=t["btn_coord"])],
            [KeyboardButton(text=t["btn_poly"]), KeyboardButton(text=t["btn_split"])],
            [KeyboardButton(text=t["btn_rtk"]), KeyboardButton(text=t["btn_geotag"])],
            [KeyboardButton(text=t["btn_dist"]), KeyboardButton(text=t["btn_buf"])],
            [KeyboardButton(text=t["btn_addr"]), KeyboardButton(text=t["btn_pdf"])],
            [KeyboardButton(text=t["btn_vip"]), KeyboardButton(text=t["btn_lang"])],
        ],
        resize_keyboard=True,
    )


FREE_MODE = True  # True = hamma uchun bepul | False = kunlik 5 ta limit va VIP pullik tizim yoqiladi

FREE_MODE = True

def check_access(uid: int) -> bool:
    if FREE_MODE or uid == ADMIN_ID:
        return True
    u = db.get_user(uid)
    if u["is_vip"] == 1:
        return True
    return u["daily_count"] < 5


def generate_unique_amount(uid: int) -> int:
    now = time.time()
    expired = [amt for amt, info in PENDING_PAYMENTS.items() if info["expires"] < now]
    for amt in expired:
        del PENDING_PAYMENTS[amt]

    for amt, info in PENDING_PAYMENTS.items():
        if info["uid"] == uid:
            return amt

    for _ in range(100):
        candidate = BASE_VIP_PRICE + random.randint(1, 999)
        if candidate not in PENDING_PAYMENTS:
            PENDING_PAYMENTS[candidate] = {"uid": uid, "expires": now + 900}
            return candidate
    return BASE_VIP_PRICE + (uid % 900) + 1


# --- START, TIL VA ADMIN ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    t, u = t_user(uid)
    await message.answer(t["welcome"], reply_markup=main_menu(u["lang"]), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_lang"], TEXTS["ru"]["btn_lang"]]))
async def cmd_lang(message: types.Message, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
            ]
        ]
    )
    await message.answer("Tilni tanlang / Выберите язык:", reply_markup=kb)


@dp.callback_query(F.data.startswith("lang_"))
async def cb_lang(callback: types.CallbackQuery):
    lang = callback.data.split("_")[1]
    db.set_lang(callback.from_user.id, lang)
    t = TEXTS[lang]
    await callback.message.delete()
    await callback.message.answer(t["welcome"], reply_markup=main_menu(lang), parse_mode="Markdown")


@dp.message(Command("vip"))
async def cmd_admin_vip(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: `/vip 123456789`", parse_mode="Markdown")
        return
    target_id = int(parts[1])
    db.set_vip(target_id, 1)
    await message.answer(f"✅ Foydalanuvchi `{target_id}` ga VIP berildi!", parse_mode="Markdown")
    try:
        await bot.send_message(target_id, "🎉 Sizga **VIP** obuna faollashtirildi!", parse_mode="Markdown")
    except Exception:
        pass


@dp.message(Command("stats"))
async def cmd_admin_stats(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    s = db.get_stats()
    await message.answer(
        f"📊 **Bot statistikasi:**\n• Jami: **{s['total_users']}**\n• VIP: **{s['vip_users']}**\n• So'rovlar: **{s['total_requests']}**",
        parse_mode="Markdown",
    )


# --- BARCHA MENYU TUGMALARI (FSM HOLATLARIDAN OLDIN TURISHI SHART) ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"], "💎 VIP Obuna / Profil"]))
@dp.message(F.text.in_([TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"], "💎 VIP / Profil", "💎 VIP Obuna / Profil"]))
async def show_vip(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    u = db.get_user(uid)

    if FREE_MODE:
        await message.answer(
            f"👤 **Foydalanuvchi profili**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 **ID raqam:** `{uid}`\n"
            f"📊 **Jami so'rovlar:** `{u.get('total_requests', 0)}` ta\n"
            f"🛰 **Tizim holati:** Faol (@kadastr_geo_bot)",
            parse_mode="Markdown",
        )
        return

    status = "💎 VIP (Cheksiz)" if (u["is_vip"] == 1 or uid == ADMIN_ID) else f"🆓 Bepul ({u['daily_count']}/5)"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="💳 VIP sotib olish (Avtomatik)", callback_data="buy_vip_auto")]]
    )
    await message.answer(
        f"👤 **Profil ID:** `{uid}`\n"
        f"📊 **Tarif:** {status}\n\n"
        f"💎 **VIP imkoniyatlari:**\n"
        f"• Kunlik 5 ta cheklov olib tashlanadi (Cheksiz)\n"
        f"• AI Kadastr Ekspert, Lex.uz RAG, DXF, RTK, Uchastka bo'lish, GeoTag va PDF\n"
        f"• To'lovdan so'ng 5 soniyada avtomatik faollashadi!",
        reply_markup=kb,
        parse_mode="Markdown",
    )
    await message.answer(
        f"👤 **Profil ID:** `{uid}`\n"
        f"📊 **Tarif:** {status}\n\n"
        f"💎 **VIP imkoniyatlari:**\n"
        f"• Kunlik 5 ta cheklov olib tashlanadi (Cheksiz)\n"
        f"• AI Kadastr Ekspert, Lex.uz RAG, DXF, RTK, Uchastka bo'lish, GeoTag va PDF\n"
        f"• To'lovdan so'ng 5 soniyada avtomatik faollashadi!",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "buy_vip_auto")
async def process_buy_vip(callback: types.CallbackQuery):
    uid = callback.from_user.id
    unique_sum = generate_unique_amount(uid)
    formatted_sum = f"{unique_sum:,}".replace(",", " ")
    await callback.message.edit_text(
        f"💳 **VIP obuna uchun avtomatik to'lov**\n\n"
        f"💰 Summa: `{formatted_sum}` so'm\n"
        f"💳 Karta: `{CARD_NUMBER}`\n"
        f"👤 Egasi: **{CARD_HOLDER}**\n\n"
        f"⚠️ **Muhim:** Summani aniq (`{unique_sum}`) kiriting! To'lov o'tishi bilan **5 soniyada VIP avtomatik yoqiladi** (15 daqiqa amal qiladi).",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_ai"], TEXTS["ru"]["btn_ai"]]))
async def ask_ai_mode(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_ai)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🧹 Suhbat tarixini tozalash", callback_data="clear_ai_history")]]
    )
    await message.answer(
        "🤖 **AI Kadastr va Geodeziya Eksperti ishga tushdi!**\n\n"
        "Men suhbat davomida oldingi savollaringizni eslab qolaman. Istalgan savol yozing yoki **kadastr hujjati / yer uchastkasi rasmini** yuboring:\n"
        "• *Assalomu alaykum!*\n"
        "• *Qishloq xo'jaligi yerini toifasini o'zgartirish tartibi qanday?*\n"
        "• *O'RQ-937 bo'yicha o'zboshimchalik bilan qurilgan uyni rasmiylashtirish*",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "clear_ai_history")
async def cb_clear_ai_history(callback: types.CallbackQuery):
    USER_AI_HISTORY[callback.from_user.id] = []
    await callback.answer("🧹 Suhbat tarixi tozalandi! Yangi mavzudan boshlashingiz mumkin.", show_alert=True)


# --- LEX.UZ QIDIRUV + RAG TUGMASI ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_lex"], TEXTS["ru"]["btn_lex"]]))
async def ask_lex_mode(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_lex)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📜 O'RQ-937", callback_data="lex_q:O'RQ-937"),
                InlineKeyboardButton(text="🛰 VMQ-192", callback_data="lex_q:VMQ-192"),
            ],
            [
                InlineKeyboardButton(text="📗 Yer kodeksi", callback_data="lex_q:Yer kodeksi"),
                InlineKeyboardButton(text="📐 O'RQ-649", callback_data="lex_q:O'RQ-649"),
            ],
            [
                InlineKeyboardButton(text="🪪 Kadastr pasporti (VMQ-463)", callback_data="lex_q:VMQ-463 kadastr pasporti"),
            ],
        ]
    )
    await message.answer(
        "📚 **Lex.uz Qonun va Qarorlar (Jonli Qidiruv + AI RAG Tahlil)**\n\n"
        "Quyidagi tezkor hujjatlardan birini tanlang yoki **istalgan qonun/qaror raqami yoxud kalit so‘zni yozing** "
        "(masalan: `O'RQ-937`, `yer toifasini o'zgartirish`, `qizil chiziq`):",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data.startswith("lex_q:"))
async def cb_lex_quick(callback: types.CallbackQuery, state: FSMContext):
    query = callback.data.split(":", 1)[1]
    await callback.answer("🔍 Lex.uz dan qidirilmoqda...")
    await run_lex_rag_search(callback.message, callback.from_user.id, query)


@dp.message(GeoStates.waiting_lex)
async def process_lex_text(message: types.Message, state: FSMContext):
    await run_lex_rag_search(message, message.from_user.id, message.text.strip())


async def run_lex_rag_search(target_msg: types.Message, uid: int, query: str):
    t, _ = t_user(uid)
    if not check_access(uid):
        await target_msg.answer(t["limit_reached"], parse_mode="Markdown")
        return

    wait_msg = await target_msg.answer(f"🔎 **Lex.uz** bazasidan «`{query}`» qidirilmoqda va AI tahlil tayyorlanmoqda...", parse_mode="Markdown")
    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, gu.search_lex_uz_and_rag, query)

    docs_lines = []
    for idx, d in enumerate(res["docs"], start=1):
        docs_lines.append(f"{idx}. [{d['title']}]({d['url']})")
    docs_block = "\n".join(docs_lines)

    reply_text = (
        f"📚 **LEX.UZ NORMATIV HUJJATLAR:**\n"
        f"{docs_block}\n\n"
        f"🤖 **AI HUQUQIY-AMALIY TAHLIL:**\n"
        f"{res['ai_analysis']}"
    )
    await wait_msg.delete()
    await target_msg.answer(reply_text, parse_mode="Markdown", disable_web_page_preview=True)
    db.increment_usage(uid)


@dp.message(F.text.in_([TEXTS["uz"]["btn_cad"], TEXTS["ru"]["btn_cad"]]))
async def ask_cad(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_cad_num)
    await message.answer(
        "🏢 **O'zbekiston kadastr raqamini kiriting:**\n\n"
        "Misol: `18:14:00:01:02:0123` yoki `01:04:02:03:01:0045`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_coord"], TEXTS["ru"]["btn_coord"]]))
async def ask_coord(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_coord)
    await message.answer(
        "🔄 **Koordinata kiriting:**\n"
        "• **WGS84:** `38.97845, 66.86312`\n"
        "• **DMS:** `38°58'42.4\"N 66°51'47.2\"E`\n"
        "• **UTM:** `utm 42 314850.5 4316420.1`\n"
        "• **SK-42:** `sk42 42 4316310.2 12314920.4`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_poly"], TEXTS["ru"]["btn_poly"]]))
async def ask_polygon(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_polygon)
    await message.answer(
        "📐 **Uchastka burchak nuqtalarini** kamida 3 ta qator qilib yuboring (`Lat, Lon`):\n\n"
        "`38.97810, 66.86300`\n"
        "`38.97850, 66.86300`\n"
        "`38.97850, 66.86360`\n"
        "`38.97810, 66.86360`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_split"], TEXTS["ru"]["btn_split"]]))
async def ask_split(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_split)
    await message.answer(
        "✂️ **Uchastkani teng bo'laklarga bo'lish:**\n\n"
        "Birinchi qatorga bo'laklar sonini (`2`, `3`, `4`...), keyingi qatorlarga burchak koordinatalarini yozing:\n\n"
        "Misol:\n"
        "`2`\n"
        "`38.97810, 66.86300`\n"
        "`38.97850, 66.86300`\n"
        "`38.97850, 66.86360`\n"
        "`38.97810, 66.86360`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_rtk"], TEXTS["ru"]["btn_rtk"]]))
async def ask_file(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_spatial_file)
    await message.answer(
        "📡 **GNSS / RTK yoki GIS faylni yuboring:**\n"
        "• **LandStar / Trimble / Leica (`.csv`, `.txt`, `.dat`):** `Nuqta, Lat/X, Lon/Y, Z, Kod` katalogini qatlamli **AutoCAD (.dxf)** va **Excel** ga o'giradi.\n"
        "• **Excel (`.xlsx`):** `Lat` va `Lon` ustunlarini UTM / SK-42 ga o'giradi.\n"
        "• **GIS fayllar (`.zip` SHP, `.geojson`, `.kml`, `.gpx`):** Maydon, DXF va Word Vedomost yaratadi.",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_geotag"], TEXTS["ru"]["btn_geotag"]]))
async def ask_geotag(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_geotag_loc)
    await message.answer(
        "📸 **GeoTag GPS Foto shtamp:**\n\n"
        "1️⃣ Avval rasm olingan joyning **Lokatsiyasini** yuboring (yoki koordinata yozing: `38.9784, 66.8631`).\n"
        "2️⃣ Keyin o'sha joyning **rasmini** tashlaysiz — bot burchagiga rasmiy kadastr koordinata shtampi tushirib beradi!",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_dist"], TEXTS["ru"]["btn_dist"]]))
async def ask_distance(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_distance)
    await message.answer(
        "📏 **2 ta nuqta koordinatasini** 2 qatorda yoki bitta qatorda yuboring:\n\n"
        "`38.97810, 66.86300`\n"
        "`38.98250, 66.86910`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_buf"], TEXTS["ru"]["btn_buf"]]))
async def ask_buffer(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_buffer)
    await message.answer(
        "⭕ **Nuqta koordinatasi va radius (metrda)** ni yuboring:\n"
        "Misol: `38.97845, 66.86312, 50`",
        parse_mode="Markdown",
    )


@dp.message(F.text.in_([TEXTS["uz"]["btn_addr"], TEXTS["ru"]["btn_addr"]]))
async def ask_address(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(GeoStates.waiting_address)
    await message.answer("🔎 Qidirilayotgan joy nomini yozing (masalan: `Yakkabog' tumani`):", parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_pdf"], TEXTS["ru"]["btn_pdf"]]))
async def ask_pdf_merge(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    for item in USER_PDF_FILES.get(uid, []):
        try:
            os.remove(item["path"])
        except Exception:
            pass
    USER_PDF_FILES[uid] = []
    await state.set_state(GeoStates.waiting_pdf_merge)
    await message.answer(
        "📑 **PDF fayllarni birlashtirish rejimi!**\n\n"
        "1️⃣ Birlashtirmoqchi bo'lgan `.pdf` fayllaringizni **ketma-ket yuboring**.\n"
        "2️⃣ Agar oxirgi yuborilgan PDF da **keraksiz varaqlar** bo'lsa, o'chirish uchun ularning raqamini yozing (masalan: `2` yoki `3, 5-6`).\n"
        "3️⃣ Barchasi tayyor bo'lgach, **✅ Birlashtirish** tugmasini bosing:",
        parse_mode="Markdown",
    )


# --- PDF BIRLASHTIRISH HANDLERLARI ---
@dp.message(GeoStates.waiting_pdf_merge, F.document)
async def process_pdf_merge_doc(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    doc = message.document
    if not doc.file_name.lower().endswith(".pdf"):
        await message.answer("❌ Faqat `.pdf` formatidagi fayllarni yuboring!")
        return

    tmp_path = os.path.join(tempfile.gettempdir(), f"merge_{uid}_{int(time.time()*1000)}_{doc.file_name}")
    file_obj = await bot.get_file(doc.file_id)
    await bot.download_file(file_obj.file_path, tmp_path)

    page_cnt = gu.get_pdf_page_count(tmp_path)
    USER_PDF_FILES.setdefault(uid, []).append({
        "path": tmp_path,
        "name": doc.file_name,
        "total": page_cnt,
        "skip_pages": set()
    })
    cnt = len(USER_PDF_FILES[uid])

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Birlashtirish ({cnt} ta PDF)", callback_data="do_merge_pdf")],
            [InlineKeyboardButton(text="🗑 Bekor qilish", callback_data="cancel_merge_pdf")],
        ]
    )
    await message.answer(
        f"📥 **{cnt}-fayl qabul qilindi:** `{doc.file_name}` (**{page_cnt}** bet)\n\n"
        f"✂️ *Keraksiz sahifalarni o'chirish uchun raqamini yozing (masalan: `2` yoki `2, 4-5`), "
        f"yoki keyingi PDF faylni yuboring:*",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.message(GeoStates.waiting_pdf_merge, F.text)
async def process_pdf_skip_pages(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    items = USER_PDF_FILES.get(uid, [])
    if not items:
        await message.answer("📥 Avval kamida bitta `.pdf` fayl yuboring.")
        return

    last_item = items[-1]
    skip_set = gu.parse_page_numbers(message.text, last_item["total"])
    if not skip_set:
        await message.answer(
            f"❌ Noto'g'ri sahifa raqami! Ushbu faylda **1** dan **{last_item['total']}** gacha sahifa bor.\n"
            f"Misol: `2` yoki `1, 4-5`",
            parse_mode="Markdown",
        )
        return

    last_item["skip_pages"] = skip_set
    removed_human = ", ".join(str(p + 1) for p in sorted(skip_set))
    remained = last_item["total"] - len(skip_set)

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Birlashtirish ({len(items)} ta PDF)", callback_data="do_merge_pdf")],
            [InlineKeyboardButton(text="🗑 Bekor qilish", callback_data="cancel_merge_pdf")],
        ]
    )
    await message.answer(
        f"✂️ `{last_item['name']}` faylidan **{removed_human}**-sahifa(lar) o'chirildi (qoldi: **{remained}** bet).\n\n"
        f"Yana PDF yuboring yoki **✅ Birlashtirish** tugmasini bosing:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.callback_query(F.data == "do_merge_pdf")
async def cb_do_merge_pdf(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await callback.message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    items = USER_PDF_FILES.get(uid, [])
    if len(items) < 1:
        await callback.answer("⚠️ Avval PDF fayl yuboring!", show_alert=True)
        return

    await callback.message.edit_text("⏳ PDF fayllar qayta ishlanmoqda...")
    out_pdf = os.path.join(tempfile.gettempdir(), f"birlashtirilgan_{uid}_{int(time.time())}.pdf")
    try:
        loop = asyncio.get_running_loop()
        total_pages = await loop.run_in_executor(None, gu.merge_pdf_files, items, out_pdf)
        await callback.message.answer_document(
            FSInputFile(out_pdf),
            caption=f"✅ **Tayyor!** ({len(items)} ta fayldan jami **{total_pages}** bet yig'ildi)",
            parse_mode="Markdown",
        )
        db.increment_usage(uid)
    except Exception as e:
        await callback.message.answer(f"❌ PDF birlashtirishda xatolik: {e}")
    finally:
        for item in items:
            try:
                os.remove(item["path"])
            except Exception:
                pass
        try:
            os.remove(out_pdf)
        except Exception:
            pass
        USER_PDF_FILES[uid] = []
        await state.clear()


@dp.callback_query(F.data == "cancel_merge_pdf")
async def cb_cancel_merge_pdf(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    for item in USER_PDF_FILES.get(uid, []):
        try:
            os.remove(item["path"])
        except Exception:
            pass
    USER_PDF_FILES[uid] = []
    await state.clear()
    await callback.message.edit_text("🗑 PDF birlashtirish bekor qilindi.")


# --- AI EKSPERT HANDLERLARI (SUHBAT XOTIRASI BILAN RASM VA MATN) ---
@dp.message(GeoStates.waiting_ai, F.photo)
async def process_ai_photo(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    wait_msg = await message.answer("🧠 AI rasmni tahlil qilmoqda...")
    photo = message.photo[-1]
    file_obj = await bot.get_file(photo.file_id)
    bio = await bot.download_file(file_obj.file_path)
    user_prompt = message.caption or "Ushbu rasmni kadastr va geodeziya nuqtai nazaridan batafsil tahlil qilib ber."
    history = USER_AI_HISTORY.setdefault(uid, [])

    loop = asyncio.get_running_loop()
    reply = await loop.run_in_executor(None, gu.ask_gemini_kadastr, user_prompt, bio.read(), history)

    history.append({"role": "user", "text": f"[Rasm yuborildi] {user_prompt}"})
    history.append({"role": "model", "text": reply})
    USER_AI_HISTORY[uid] = history[-8:]

    await wait_msg.delete()
    await message.answer(reply)
    db.increment_usage(uid)


@dp.message(GeoStates.waiting_ai)
async def process_ai_text(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    user_text = message.text.strip()
    history = USER_AI_HISTORY.setdefault(uid, [])
    wait_msg = await message.answer("🧠 AI javob tayyorlamoqda...")

    loop = asyncio.get_running_loop()
    reply = await loop.run_in_executor(None, gu.ask_gemini_kadastr, user_text, None, history)

    history.append({"role": "user", "text": user_text})
    history.append({"role": "model", "text": reply})
    USER_AI_HISTORY[uid] = history[-8:]

    await wait_msg.delete()
    await message.answer(reply)
    db.increment_usage(uid)


# --- 1. LOKATSIYA TAHLILI (+ YER TOIFASI + QIZIL CHIZIQ MUHOFAZA ZONALARI) ---
@dp.message(F.location)
async def handle_location(message: types.Message, state: FSMContext):
    cur_state = await state.get_state()
    uid = message.from_user.id
    lat = message.location.latitude
    lon = message.location.longitude
    USER_LAST_COORDS[uid] = (lat, lon)

    if cur_state == GeoStates.waiting_geotag_loc.state:
        await state.set_state(GeoStates.waiting_geotag_photo)
        await message.answer(
            f"✅ Koordinata saqlandi: `{lat:.6f}, {lon:.6f}`\n\n📸 Endi **rasmni** yuboring!",
            parse_mode="Markdown",
        )
        return

    await state.clear()
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    wait_msg = await message.answer("🛰 Kosmik surat, yer fondi toifasi va muhofaza zonalari tekshirilmoqda...")
    loop = asyncio.get_running_loop()
    conv = gu.convert_wgs_to_all(lat, lon)
    dms_lat = gu.dd_to_dms(lat, True)
    dms_lon = gu.dd_to_dms(lon, False)

    addr_elev, land_info, prot_info, img_bio = await asyncio.gather(
        loop.run_in_executor(None, gu.get_address_and_elevation, lat, lon),
        loop.run_in_executor(None, gu.detect_land_category, lat, lon),
        loop.run_in_executor(None, gu.check_protection_zones, lat, lon),
        loop.run_in_executor(None, gu.render_satellite_map, lat, lon, None),
    )

    elev_str = f"{addr_elev['elevation_m']} m" if addr_elev["elevation_m"] is not None else "Aniqlanmadi"
    admin_block = f"\n{land_info['details']}" if land_info.get("details") else ""

    if prot_info["has_warnings"]:
        prot_block = "\n⚠️ **MUHOFAZA ZONALARI / CHEKLOVLAR:**\n" + "\n".join(prot_info["warnings"])
    else:
        prot_block = "\n✅ **Muhofaza zonalari:** 100 m radiusda LEP/quvur/daryo cheklovi aniqlanmadi."

    caption = (
        f"📍 **KADASTR VA GEODEZIK TAHLIL**\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 **Yer toifasi:** {land_info['category']}\n"
        f"📌 **Turi:** {land_info['sub_type']}{admin_block}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n"
        f"🧭 **DMS:** `{dms_lat}  {dms_lon}`\n"
        f"📐 **{conv['utm_name']}:** `X={conv['utm_x']:.2f} | Y={conv['utm_y']:.2f}`\n"
        f"🗺 **{conv['sk42_name']}:** `X={conv['sk42_x']:.2f} | Y={conv['sk42_y']:.2f}`\n"
        f"⛰ **Balandlik:** `{elev_str}`\n"
        f"🏠 **Manzil:** {addr_elev['address']}\n"
        f"━━━━━━━━━━━━━━━━━━━━"
        f"{prot_block}"
    )

    await wait_msg.delete()
    photo = BufferedInputFile(img_bio.getvalue(), filename="satellite_kadastr.png")
    await message.answer_photo(photo=photo, caption=caption, parse_mode="Markdown")
    db.increment_usage(uid)


# --- GEOTAG LOKATSIYA MATN KO'RINISHIDA ---
@dp.message(GeoStates.waiting_geotag_loc)
async def process_geotag_loc_text(message: types.Message, state: FSMContext):
    try:
        lat, lon = gu.parse_dms_or_dd(message.text.strip())
        USER_LAST_COORDS[message.from_user.id] = (lat, lon)
        await state.set_state(GeoStates.waiting_geotag_photo)
        await message.answer(
            f"✅ Koordinata saqlandi: `{lat:.6f}, {lon:.6f}`\n\n📸 Endi **rasmni** yuboring!",
            parse_mode="Markdown",
        )
    except Exception as e:
        await message.answer(f"❌ Lokatsiya tugmasini bosing yoki `38.9784, 66.8631` ko'rinishida yozing: {e}")


# --- GEOTAG FOTO QABUL QILISH ---
@dp.message(F.photo)
async def handle_photo_geotag(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    coords = USER_LAST_COORDS.get(uid)
    if not coords:
        await state.set_state(GeoStates.waiting_geotag_loc)
        await message.answer("📍 Avval ushbu rasmning **Lokatsiyasini** (yoki koordinatasini) yuboring!")
        return

    lat, lon = coords
    photo = message.photo[-1]
    file_obj = await bot.get_file(photo.file_id)
    bio = await bot.download_file(file_obj.file_path)

    loop = asyncio.get_running_loop()
    stamped_bio = await loop.run_in_executor(None, gu.stamp_geotag_photo, bio.read(), lat, lon)

    await message.answer_photo(
        photo=BufferedInputFile(stamped_bio.getvalue(), filename="geotag_kadastr.jpg"),
        caption=f"📸 **GeoTag Kadastr Shtampi tayyor!** (`{lat:.6f}, {lon:.6f}`)",
        parse_mode="Markdown",
    )
    db.increment_usage(uid)
    await state.clear()


# --- KADASTR RAQAMI BO'YICHA QIDIRUV ---
@dp.message(GeoStates.waiting_cad_num)
async def process_cad_num(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    try:
        res = gu.lookup_cadastre_number(message.text.strip())
        if res["found_polygon"] and len(res["pts"]) >= 3:
            pts = res["pts"]
            tmp_dir = tempfile.mkdtemp()
            dxf_path = os.path.join(tmp_dir, "kadastr_uchastka.dxf")
            info = gu.build_polygon_and_dxf(pts, dxf_path)
            img_bio = gu.render_satellite_map(pts[0][0], pts[0][1], polygon_coords=pts)
            await message.answer_photo(
                photo=BufferedInputFile(img_bio.getvalue(), filename="cad_map.png"),
                caption=(
                    f"🏢 **KADASTR UCHASTKASI TOPILDI**\n"
                    f"• Kadastr №: `{res['cad_num']}`\n"
                    f"• Hudud: {res['region']}\n"
                    f"• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_sotix']:,.2f}` sotix)"
                ),
                parse_mode="Markdown",
            )
            await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf)")
            shutil.rmtree(tmp_dir, ignore_errors=True)
        else:
            await message.answer(
                f"🏢 **KADASTR RAQAMI DEKODERI**\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🔢 **Raqam:** `{res['cad_num']}`\n"
                f"🗺 **Viloyat / Hudud:** {res['region']}\n"
                f"📍 **Tuman/Zona kodi:** `{res['zone']}`\n"
                f"🏘 **Massiv:** `{res['massiv']}` | **Kvartal:** `{res['kvartal']}`\n"
                f"🏡 **Uchastka №:** `{res['uchastka']}`\n\n"
                f"ℹ️ *Ushbu uchastkaning chegarasini kosmik xaritada chizish uchun burchak koordinatalarini **📐 Poligon & DXF** bo'limiga yuboring.*",
                parse_mode="Markdown",
            )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")


# --- UCHASTKANI TENG BO'LAKLARGA BO'LISH ---
@dp.message(GeoStates.waiting_split)
async def process_split(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    lines = [l.strip() for l in message.text.strip().splitlines() if l.strip()]
    if len(lines) < 4 or not lines[0].isdigit():
        await message.answer("❌ 1-qatorga bo'laklar sonini (`2` yoki `3`), keyingi qatorlarga kamida 3 ta koordinata yozing.")
        return

    num_parts = int(lines[0])
    pts = []
    for line in lines[1:]:
        try:
            pts.append(gu.parse_dms_or_dd(line))
        except Exception:
            pass

    if len(pts) < 3:
        await message.answer("❌ Kamida 3 ta to'g'ri koordinata kiriting.")
        return

    tmp_dir = tempfile.mkdtemp()
    try:
        dxf_path = os.path.join(tmp_dir, f"bolingan_{num_parts}_qism.dxf")
        res = gu.split_polygon_equal_parts(pts, num_parts, dxf_path)
        parts_txt = "\n".join(
            [f"• **#{p['part']}-qism:** `{p['area_sqm']:,.2f}` m² (`{p['area_sotix']:,.2f}` sotix)" for p in res["parts"]]
        )
        await message.answer(
            f"✂️ **UCHASTKA {num_parts} TA TENG QISMGA BO'LINDI**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📏 **Umumiy maydon:** `{res['total_sqm']:,.2f}` m²\n"
            f"{parts_txt}\n"
            f"🧭 **Proyeksiya:** {res['utm_name']}",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path), caption="📐 Bo'lingan uchastka chizmasi (AutoCAD .dxf)")
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Bo'lishda xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- KOORDINATA KONVERTOR ---
@dp.message(GeoStates.waiting_coord)
async def process_coord(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    txt = message.text.strip()
    try:
        low = txt.lower()
        if low.startswith("utm") or low.startswith("sk42"):
            parts = re.split(r"[\s,;]+", low)
            lat, lon = gu.convert_metric_to_wgs(float(parts[2]), float(parts[3]), parts[0], int(parts[1]))
        else:
            lat, lon = gu.parse_dms_or_dd(txt)

        conv = gu.convert_wgs_to_all(lat, lon)
        land_info = gu.detect_land_category(lat, lon)
        await message.answer(
            f"✅ **KONVERTATSIYA NATIJASI**\n"
            f"🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n"
            f"🧭 **DMS:** `{gu.dd_to_dms(lat, True)}  {gu.dd_to_dms(lon, False)}`\n"
            f"📐 **{conv['utm_name']}:** `X={conv['utm_x']:.3f} | Y={conv['utm_y']:.3f}`\n"
            f"🗺 **{conv['sk42_name']}:** `X={conv['sk42_x']:.3f} | Y={conv['sk42_y']:.3f}`\n"
            f"🏷 **Yer toifasi:** {land_info['category']} ({land_info['sub_type']})",
            parse_mode="Markdown",
        )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Format xatosi: {e}")


# --- POLIGON & DXF + WORD VEDOMOST ---
@dp.message(GeoStates.waiting_polygon)
async def process_polygon(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    pts = []
    for line in message.text.strip().splitlines():
        try:
            pts.append(gu.parse_dms_or_dd(line.strip()))
        except Exception:
            pass

    if len(pts) < 3:
        await message.answer("❌ Kamida 3 ta to'g'ri koordinata kiriting.")
        return

    tmp_dir = tempfile.mkdtemp()
    try:
        dxf_path = os.path.join(tmp_dir, "uchastka_autocad.dxf")
        docx_path = os.path.join(tmp_dir, "kadastr_vedomost.docx")
        info = gu.build_polygon_and_dxf(pts, dxf_path)
        gu.generate_word_vedomost(info["gdf"], docx_path)
        img_bio = gu.render_satellite_map(pts[0][0], pts[0][1], polygon_coords=pts)

        await message.answer_photo(
            photo=BufferedInputFile(img_bio.getvalue(), filename="polygon_map.png"),
            caption=(
                f"📐 **UCHASTKA HISOBOTI**\n"
                f"• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_sotix']:,.2f}` sotix | `{info['area_ha']:,.4f}` ga)\n"
                f"• Perimetr: `{info['perimeter_m']:,.2f}` m"
            ),
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf)")
        await message.answer_document(FSInputFile(docx_path), caption="📄 Word Vedomost (.docx)")
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- MASOFA VA AZIMUT ---
@dp.message(GeoStates.waiting_distance)
async def process_distance(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    txt = message.text.strip()
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    try:
        if len(lines) >= 2:
            lat1, lon1 = gu.parse_dms_or_dd(lines[0])
            lat2, lon2 = gu.parse_dms_or_dd(lines[1])
        else:
            nums = [float(x) for x in re.findall(r"-?\d+\.\d+", txt)]
            if len(nums) >= 4:
                lat1, lon1, lat2, lon2 = nums[0], nums[1], nums[2], nums[3]
            else:
                await message.answer("❌ 2 ta nuqta koordinatasini 2 qatorda yoki 4 ta son ko'rinishida yuboring.")
                return

        res = gu.calc_distance_azimuth(lat1, lon1, lat2, lon2)
        await message.answer(
            f"📏 **MASOFA VA AZIMUT**\n"
            f"↔️ **Masofa:** `{res['distance_m']:,.3f}` m (`{res['distance_km']:,.4f}` km)\n"
            f"🧭 **To'g'ri azimut:** `{res['forward_azimuth']:.4f}°`\n"
            f"🔄 **Teskari azimut:** `{res['back_azimuth']:.4f}°`",
            parse_mode="Markdown",
        )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")


# --- BUFER ZONASI ---
@dp.message(GeoStates.waiting_buffer)
async def process_buffer(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    parts = [p.strip() for p in re.split(r"[,;\s]+", message.text.strip()) if p.strip()]
    if len(parts) < 3:
        await message.answer("❌ Format: `Lat, Lon, Radius_metr`", parse_mode="Markdown")
        return

    tmp_dir = tempfile.mkdtemp()
    try:
        lat, lon, rad = float(parts[0]), float(parts[1]), float(parts[2])
        gj_path = os.path.join(tmp_dir, f"buffer_{int(rad)}m.geojson")
        dxf_path = os.path.join(tmp_dir, f"buffer_{int(rad)}m.dxf")
        info = gu.create_buffer_zone(lat, lon, rad, gj_path, dxf_path)
        await message.answer(
            f"⭕ **BUFER ZONASI ({rad} m)**\n• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_ha']:,.4f}` ga)",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf)")
        await message.answer_document(FSInputFile(gj_path), caption="🌍 GeoJSON")
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- MANZIL -> KOORDINATA ---
@dp.message(GeoStates.waiting_address)
async def process_address(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return
    try:
        lat, lon, full_addr = gu.geocode_text_address(message.text.strip())
        conv = gu.convert_wgs_to_all(lat, lon)
        await message.answer(
            f"📍 **TOPILGAN MANZIL:**\n{full_addr}\n\n"
            f"🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n"
            f"📐 **{conv['utm_name']}:** `X={conv['utm_x']:.2f} | Y={conv['utm_y']:.2f}`",
            parse_mode="Markdown",
        )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Topilmadi: {e}")


# --- BARCHA FAYLLAR (GNSS/RTK CSV/TXT/DAT, EXCEL, SHP, KML, GEOJSON) ---
@dp.message(F.document)
async def handle_document(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    doc = message.document
    fname = doc.file_name.lower()
    tmp_dir = tempfile.mkdtemp()
    in_path = os.path.join(tmp_dir, doc.file_name)

    try:
        file_obj = await bot.get_file(doc.file_id)
        await bot.download_file(file_obj.file_path, in_path)

        if fname.endswith((".csv", ".txt", ".dat")):
            out_dxf = os.path.join(tmp_dir, "rtk_syomka_qatlamli.dxf")
            out_xlsx = os.path.join(tmp_dir, "rtk_katalog_utm.xlsx")
            res = gu.process_rtk_survey_file(in_path, out_dxf, out_xlsx)
            layers_str = ", ".join(res["layers"])
            await message.answer_document(
                FSInputFile(out_dxf),
                caption=f"📡 **GNSS/RTK Dala Syomkasi AutoCAD (.dxf)**\n• Nuqtalar soni: **{res['count']}** ta\n• Qatlamlar: `{layers_str}`",
                parse_mode="Markdown",
            )
            await message.answer_document(FSInputFile(out_xlsx), caption="📊 Koordinatalar katalogi (.xlsx)")
            db.increment_usage(uid)
            await state.clear()
            return

        if fname.endswith((".xlsx", ".xls")):
            out_xlsx = os.path.join(tmp_dir, "konvertatsiya_utm_sk42.xlsx")
            cnt = gu.process_excel_batch(in_path, out_xlsx)
            await message.answer_document(FSInputFile(out_xlsx), caption=f"✅ **{cnt}** ta nuqta o'girildi!", parse_mode="Markdown")
            db.increment_usage(uid)
            await state.clear()
            return

        if fname.endswith((".zip", ".geojson", ".json", ".kml", ".gpx")):
            gdf = gu.read_any_spatial_file(in_path, tmp_dir)
            if gdf.crs is None:
                gdf.set_crs("EPSG:4326", inplace=True)
            else:
                gdf = gdf.to_crs("EPSG:4326")

            poly = gdf.geometry.iloc[0]
            if poly.geom_type == "MultiPolygon":
                poly = list(poly.geoms)[0]

            pts = [(lat, lon) for lon, lat in list(poly.exterior.coords)[:-1]]
            dxf_path = os.path.join(tmp_dir, "gis_export.dxf")
            docx_path = os.path.join(tmp_dir, "gis_vedomost.docx")
            info = gu.build_polygon_and_dxf(pts, dxf_path)
            gu.generate_word_vedomost(gdf, docx_path)

            await message.answer(
                f"📂 **GIS FAYL TAHLILI**\n• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_sotix']:,.2f}` sotix)",
                parse_mode="Markdown",
            )
            await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf)")
            await message.answer_document(FSInputFile(docx_path), caption="📄 Word Vedomost (.docx)")
            db.increment_usage(uid)
            await state.clear()
            return

        await message.answer("❌ Qo'llab-quvvatlanadigan formatlar: `.csv`, `.txt`, `.dat`, `.xlsx`, `.zip` (SHP), `.geojson`, `.kml`, `.gpx`, `.pdf` (PDF birlashtirish bo'limida)")
    except Exception as e:
        await message.answer(f"❌ Faylni o'qishda xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- WEB SERVER VA AVTOMATIK TO'LOV WEBHOOK ---
async def handle_ping(request):
    return web.Response(text="GeoKadastr Pro 24/7 ishlamoqda!")


async def handle_payment_webhook(request):
    secret = request.query.get("secret", "")
    if secret != WEBHOOK_SECRET:
        return web.Response(status=403, text="Forbidden")

    try:
        data = await request.json()
        sms_text = str(data.get("text", "") or data.get("message", ""))
    except Exception:
        sms_text = await request.text()

    clean_digits = re.sub(r"[\s,.]", "", sms_text)
    matched_amount = None
    matched_uid = None
    for amt, info in list(PENDING_PAYMENTS.items()):
        if str(amt) in clean_digits:
            matched_amount = amt
            matched_uid = info["uid"]
            break

    if matched_uid:
        db.set_vip(matched_uid, 1)
        del PENDING_PAYMENTS[matched_amount]
        try:
            await bot.send_message(
                matched_uid,
                f"🎉 **To'lov qabul qilindi!** (`{matched_amount}` so'm)\n✅ **VIP** obunangiz faollashtirildi!",
                parse_mode="Markdown",
            )
            if ADMIN_ID:
                await bot.send_message(ADMIN_ID, f"💰 Yangi to'lov: User `{matched_uid}` — `{matched_amount}` so'm", parse_mode="Markdown")
        except Exception:
            pass
        return web.Response(text="VIP activated")

    return web.Response(text="No matching payment")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    app.router.add_post("/webhook/pay", handle_payment_webhook)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


async def main():
    db.init_db()
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
