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

# --- ASOSIY SOZLAMALAR (Render Environment Variables orqali) ---
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("9290322468:AAErFsd1UmnkBxBCYLQgYfZfBIzQ2Q47CFI")
ADMIN_ID = int(os.getenv("ADMIN", "727858064"))
CARD_NUMBER = os.getenv("CARD_NUMBER", "9860 3501 4615 8315")
CARD_HOLDER = os.getenv("CARD_HOLDER", "ORTIQ BOLTAYEV")
BASE_VIP_PRICE = int(os.getenv("BASE_VIP_PRICE", "29000"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "geo_kadastr_2026")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Vaqtinchalik kutilayotgan to'lovlar: {unikal_summa: {"uid": user_id, "expires": timestamp}}
PENDING_PAYMENTS = {}


class GeoStates(StatesGroup):
    waiting_coord = State()
    waiting_polygon = State()
    waiting_distance = State()
    waiting_buffer = State()
    waiting_address = State()
    waiting_excel = State()
    waiting_spatial_file = State()


TEXTS = {
    "uz": {
        "welcome": (
            "🌍 **GeoKadastr Pro (@kadastr_geo_bot)** tizimiga xush kelibsiz!\n\n"
            "Men orqali yer uchastkalarining kadastr tahlili, yer fondi toifasi, "
            "koordinatalar (WGS84 / UTM / SK-42), AutoCAD (.dxf) va Word Vedomost hujjatlarini "
            "bir necha soniyada tayyorlashingiz mumkin.\n\n"
            "👇 Kerakli bo'limni tanlang yoki to'g'ridan-to'g'ri **Lokatsiya** yuboring:"
        ),
        "btn_loc": "📍 Lokatsiya (Gibrid + Relyef)",
        "btn_coord": "🔄 Koordinata konvertor",
        "btn_poly": "📐 Poligon & DXF / Vedomost",
        "btn_dist": "📏 Masofa va Azimut",
        "btn_buf": "⭕ Bufer (Muhofaza) zonasi",
        "btn_addr": "🔎 Manzil ➔ Koordinata",
        "btn_file": "📂 SHP / KML / GeoJSON / Excel",
        "btn_vip": "💎 VIP / Profil",
        "btn_lang": "🌐 Til / Язык",
        "limit_reached": (
            "⚠️ **Kunlik bepul limit (5/5) tugadi!**\n\n"
            "Cheksiz foydalanish uchun **💎 VIP / Profil** bo'limidan VIP obunani faollashtiring."
        ),
    },
    "ru": {
        "welcome": (
            "🌍 Добро пожаловать в **GeoKadastr Pro (@kadastr_geo_bot)**!\n\n"
            "Анализ земельных категорий, перевод координат (WGS84 / UTM / SK-42), "
            "генерация AutoCAD (.dxf) и ведомостей.\n\n"
            "👇 Выберите раздел или отправьте **Геолокацию**:"
        ),
        "btn_loc": "📍 Локация (Гибрид + Рельеф)",
        "btn_coord": "🔄 Конвертер координат",
        "btn_poly": "📐 Полигон & DXF / Ведомость",
        "btn_dist": "📏 Расстояние и Азимут",
        "btn_buf": "⭕ Буферная зона",
        "btn_addr": "🔎 Адрес ➔ Координаты",
        "btn_file": "📂 SHP / KML / GeoJSON / Excel",
        "btn_vip": "💎 VIP / Профиль",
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
            [KeyboardButton(text=t["btn_coord"]), KeyboardButton(text=t["btn_poly"])],
            [KeyboardButton(text=t["btn_dist"]), KeyboardButton(text=t["btn_buf"])],
            [KeyboardButton(text=t["btn_addr"]), KeyboardButton(text=t["btn_file"])],
            [KeyboardButton(text=t["btn_vip"]), KeyboardButton(text=t["btn_lang"])],
        ],
        resize_keyboard=True,
    )


def check_access(uid: int) -> bool:
    if uid == ADMIN_ID:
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


# --- START & TIL ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    t, u = t_user(uid)
    await message.answer(t["welcome"], reply_markup=main_menu(u["lang"]), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_lang"], TEXTS["ru"]["btn_lang"]]))
async def cmd_lang(message: types.Message):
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


# --- ADMIN BUYRUQLARI ---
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
        f"📊 **Bot statistikasi:**\n"
        f"• Jami foydalanuvchilar: **{s['total_users']}**\n"
        f"• VIP obunachilar: **{s['vip_users']}**\n"
        f"• Jami so'rovlar: **{s['total_requests']}**",
        parse_mode="Markdown",
    )


# --- 1. LOKATSIYA TAHLILI (GIBRID XARITA + RELYEF + YER TOIFASI) ---
@dp.message(F.location)
async def handle_location(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    t, u = t_user(uid)

    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    lat = message.location.latitude
    lon = message.location.longitude
    wait_msg = await message.answer("🛰 Kosmik surat, relyef va yer fondi toifasi tahlil qilinmoqda...")

    loop = asyncio.get_running_loop()
    conv = gu.convert_wgs_to_all(lat, lon)
    dms_lat = gu.dd_to_dms(lat, True)
    dms_lon = gu.dd_to_dms(lon, False)

    addr_elev, land_info, img_bio = await asyncio.gather(
        loop.run_in_executor(None, gu.get_address_and_elevation, lat, lon),
        loop.run_in_executor(None, gu.detect_land_category, lat, lon),
        loop.run_in_executor(None, gu.render_satellite_map, lat, lon, None),
    )

    elev_str = f"{addr_elev['elevation_m']} m" if addr_elev["elevation_m"] is not None else "Aniqlanmadi"
    admin_block = f"\n{land_info['details']}" if land_info.get("details") else ""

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
        f"⛰ **Balandlik (Dengiz sathidan):** `{elev_str}`\n"
        f"🏠 **Manzil:** {addr_elev['address']}"
    )

    await wait_msg.delete()
    photo = BufferedInputFile(img_bio.getvalue(), filename="satellite_kadastr.png")
    await message.answer_photo(photo=photo, caption=caption, parse_mode="Markdown")
    db.increment_usage(uid)


# --- 2. KOORDINATA KONVERTOR ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_coord"], TEXTS["ru"]["btn_coord"]]))
async def ask_coord(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_coord)
    await message.answer(
        "🔄 **Koordinata kiriting** (quyidagi formatlardan birida):\n\n"
        "1️⃣ **WGS84 (DD):** `38.97845, 66.86312`\n"
        "2️⃣ **Gradus (DMS):** `38°58'42.4\"N 66°51'47.2\"E`\n"
        "3️⃣ **UTM (41 yoki 42 zona):** `utm 42 314850.5 4316420.1`\n"
        "4️⃣ **SK-42 (11 yoki 12 zona):** `sk42 42 4316310.2 12314920.4`",
        parse_mode="Markdown",
    )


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
            sys_name = parts[0]
            zone = int(parts[1])
            x_val = float(parts[2])
            y_val = float(parts[3])
            lat, lon = gu.convert_metric_to_wgs(x_val, y_val, sys_name, zone)
        else:
            lat, lon = gu.parse_dms_or_dd(txt)

        conv = gu.convert_wgs_to_all(lat, lon)
        dms_lat = gu.dd_to_dms(lat, True)
        dms_lon = gu.dd_to_dms(lon, False)
        land_info = gu.detect_land_category(lat, lon)

        res = (
            f"✅ **KONVERTATSIYA NATIJASI**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🌐 **WGS84 (DD):** `{lat:.6f}, {lon:.6f}`\n"
            f"🧭 **DMS:** `{dms_lat}  {dms_lon}`\n"
            f"📐 **{conv['utm_name']}:** `X={conv['utm_x']:.3f} | Y={conv['utm_y']:.3f}`\n"
            f"🗺 **{conv['sk42_name']}:** `X={conv['sk42_x']:.3f} | Y={conv['sk42_y']:.3f}`\n"
            f"🏷 **Yer toifasi:** {land_info['category']} ({land_info['sub_type']})\n"
            f"🔗 [Google Xaritada ochish](https://maps.google.com/?q={lat},{lon})"
        )
        await message.answer(res, parse_mode="Markdown", disable_web_page_preview=True)
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Format xatosi: {e}\nQaytadan to'g'ri formatda yuboring.")


# --- 3. POLIGON & DXF + WORD VEDOMOST ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_poly"], TEXTS["ru"]["btn_poly"]]))
async def ask_polygon(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_polygon)
    await message.answer(
        "📐 **Uchastka burchak nuqtalarini** kamida 3 ta qator qilib yuboring (`Lat, Lon`):\n\n"
        "Misol:\n"
        "`38.97810, 66.86300`\n"
        "`38.97850, 66.86300`\n"
        "`38.97850, 66.86360`\n"
        "`38.97810, 66.86360`\n\n"
        "Bot avtomatik **Maydon (m², sotix, ga)**, **AutoCAD (.dxf)**, **Word Vedomost (.docx)** va **Kosmik chizma** yaratib beradi!",
        parse_mode="Markdown",
    )


@dp.message(GeoStates.waiting_polygon)
async def process_polygon(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    lines = [l.strip() for l in message.text.strip().splitlines() if l.strip()]
    pts = []
    for line in lines:
        try:
            lat, lon = gu.parse_dms_or_dd(line)
            pts.append((lat, lon))
        except Exception:
            pass

    if len(pts) < 3:
        await message.answer("❌ Kamida 3 ta to'g'ri koordinata qatori kiriting.")
        return

    tmp_dir = tempfile.mkdtemp()
    try:
        dxf_path = os.path.join(tmp_dir, "uchastka_autocad.dxf")
        docx_path = os.path.join(tmp_dir, "kadastr_vedomost.docx")

        info = gu.build_polygon_and_dxf(pts, dxf_path)
        gu.generate_word_vedomost(info["gdf"], docx_path)
        img_bio = gu.render_satellite_map(pts[0][0], pts[0][1], polygon_coords=pts)

        caption = (
            f"📐 **UCHASTKA GEOMETRIK HISOBOTI**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📏 **Maydon:** `{info['area_sqm']:,.2f}` m²\n"
            f"🏡 **Sotix:** `{info['area_sotix']:,.2f}` sotix\n"
            f"🌾 **Gektar:** `{info['area_ha']:,.4f}` ga\n"
            f"➰ **Perimetr:** `{info['perimeter_m']:,.2f}` m\n"
            f"🧭 **Proyeksiya:** {info['utm_name']} ({info['points_count']} ta nuqta)"
        )
        await message.answer_photo(
            photo=BufferedInputFile(img_bio.getvalue(), filename="polygon_map.png"),
            caption=caption,
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD 2010+ (.dxf) chizmasi")
        await message.answer_document(FSInputFile(docx_path), caption="📄 Burchak nuqtalari katalogi (Vedomost .docx)")
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik yuz berdi: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- 4. MASOFA VA AZIMUT ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_dist"], TEXTS["ru"]["btn_dist"]]))
async def ask_distance(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_distance)
    await message.answer(
        "📏 **2 ta nuqta koordinatasini** 2 qator qilib yuboring:\n\n"
        "`38.97810, 66.86300`\n"
        "`38.98250, 66.86910`",
        parse_mode="Markdown",
    )


@dp.message(GeoStates.waiting_distance)
async def process_distance(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    lines = [l.strip() for l in message.text.strip().splitlines() if l.strip()]
    if len(lines) < 2:
        await message.answer("❌ 2 ta nuqta koordinatasini 2 qatorda yuboring.")
        return

    try:
        lat1, lon1 = gu.parse_dms_or_dd(lines[0])
        lat2, lon2 = gu.parse_dms_or_dd(lines[1])
        res = gu.calc_distance_azimuth(lat1, lon1, lat2, lon2)
        await message.answer(
            f"📏 **GEODEZIK MASOFA VA AZIMUT (WGS84)**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"↔️ **Masofa (metr):** `{res['distance_m']:,.3f}` m\n"
            f"🛣 **Masofa (km):** `{res['distance_km']:,.4f}` km\n"
            f"🧭 **To'g'ri azimut:** `{res['forward_azimuth']:.4f}°`\n"
            f"🔄 **Teskari azimut:** `{res['back_azimuth']:.4f}°`",
            parse_mode="Markdown",
        )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")


# --- 5. BUFER (MUHOFAZA) ZONASI ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_buf"], TEXTS["ru"]["btn_buf"]]))
async def ask_buffer(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_buffer)
    await message.answer(
        "⭕ **Nuqta koordinatasi va radius (metrda)** ni yuboring:\n\n"
        "Misol (`50` metrlik muhofaza zonasi uchun):\n"
        "`38.97845, 66.86312, 50`",
        parse_mode="Markdown",
    )


@dp.message(GeoStates.waiting_buffer)
async def process_buffer(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    t, _ = t_user(uid)
    if not check_access(uid):
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return

    parts = [p.strip() for p in re.split(r"[,;\s]+", message.text.strip()) if p.strip()]
    if len(parts) < 3:
        await message.answer("❌ Format: `Lat, Lon, Radius_metr` (masalan: `38.97845, 66.86312, 100`)", parse_mode="Markdown")
        return

    tmp_dir = tempfile.mkdtemp()
    try:
        lat, lon, rad = float(parts[0]), float(parts[1]), float(parts[2])
        gj_path = os.path.join(tmp_dir, f"buffer_{int(rad)}m.geojson")
        dxf_path = os.path.join(tmp_dir, f"buffer_{int(rad)}m.dxf")

        info = gu.create_buffer_zone(lat, lon, rad, gj_path, dxf_path)
        await message.answer(
            f"⭕ **BUFER ZONASI TAYYOR ({rad} m)**\n"
            f"• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_ha']:,.4f}` ga)\n"
            f"• Proyeksiya: {info['utm_name']}",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf) bufer")
        await message.answer_document(FSInputFile(gj_path), caption="🌍 QGIS / ArcGIS (.geojson) bufer")
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- 6. MANZIL -> KOORDINATA ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_addr"], TEXTS["ru"]["btn_addr"]]))
async def ask_address(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_address)
    await message.answer("🔎 Qidirilayotgan joy yoki manzil nomini yozing (masalan: `Yakkabog' tumani` yoki `Toshkent, Olmazor`):", parse_mode="Markdown")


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
            f"📐 **{conv['utm_name']}:** `X={conv['utm_x']:.2f} | Y={conv['utm_y']:.2f}`\n"
            f"🔗 [Xaritada ko'rish](https://maps.google.com/?q={lat},{lon})",
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )
        db.increment_usage(uid)
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Manzil topilmadi: {e}")


# --- 7. FAYLLARNI QAYTA ISHLASH (EXCEL, SHP ZIP, KML, GEOJSON, GPX) ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_file"], TEXTS["ru"]["btn_file"]]))
async def ask_file(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_spatial_file)
    await message.answer(
        "📂 **Faylni yuboring:**\n"
        "• **Excel (`.xlsx`):** `Lat` va `Lon` ustunlarini avtomatik **UTM** va **SK-42** ga o'girib beradi.\n"
        "• **GIS fayllar (`.zip` Shapefile, `.geojson`, `.kml`, `.gpx`):** Maydon, Perimetr, **AutoCAD (.dxf)** va **Word Vedomost (.docx)** yaratadi.",
        parse_mode="Markdown",
    )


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

        if fname.endswith((".xlsx", ".xls")):
            out_xlsx = os.path.join(tmp_dir, "konvertatsiya_utm_sk42.xlsx")
            cnt = gu.process_excel_batch(in_path, out_xlsx)
            await message.answer_document(
                FSInputFile(out_xlsx),
                caption=f"✅ Jami **{cnt}** ta nuqta UTM va SK-42 tizimlariga o'girildi!",
                parse_mode="Markdown",
            )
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
                f"📂 **GIS FAYL TAHLILI**\n"
                f"• Maydon: `{info['area_sqm']:,.2f}` m² (`{info['area_sotix']:,.2f}` sotix | `{info['area_ha']:,.4f}` ga)\n"
                f"• Perimetr: `{info['perimeter_m']:,.2f}` m\n"
                f"• Proyeksiya: {info['utm_name']}",
                parse_mode="Markdown",
            )
            await message.answer_document(FSInputFile(dxf_path), caption="📐 AutoCAD (.dxf)")
            await message.answer_document(FSInputFile(docx_path), caption="📄 Word Vedomost (.docx)")
            db.increment_usage(uid)
            await state.clear()
            return

        await message.answer("❌ Qo'llab-quvvatlanadigan formatlar: `.xlsx`, `.zip` (SHP), `.geojson`, `.kml`, `.gpx`")
    except Exception as e:
        await message.answer(f"❌ Faylni o'qishda xatolik: {e}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --- 8. VIP / PROFIL VA AVTOMATIK TO'LOV ---
@dp.message(F.text.in_([TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"]]))
async def show_vip(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    u = db.get_user(uid)
    status = "💎 VIP (Cheksiz)" if (u["is_vip"] == 1 or uid == ADMIN_ID) else f"🆓 Bepul ({u['daily_count']}/5)"
    phone_str = u["phone"] if u["phone"] else "Kiritilmagan"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💳 VIP sotib olish (Avtomatik)", callback_data="buy_vip_auto")]
        ]
    )
    text = (
        f"👤 **Profil ID:** `{uid}`\n"
        f"📞 **Telefon:** `{phone_str}`\n"
        f"📊 **Tarif:** {status}\n\n"
        f"💎 **VIP imkoniyatlari:**\n"
        f"• Kunlik 5 ta cheklov olib tashlanadi (Cheksiz)\n"
        f"• Barcha DXF, Word Vedomost va Excel konvertatsiyalar\n"
        f"• To'lovdan so'ng 5 soniyada avtomatik faollashadi!"
    )
    await message.answer(text, reply_markup=kb, parse_mode="Markdown")


@dp.callback_query(F.data == "buy_vip_auto")
async def process_buy_vip(callback: types.CallbackQuery):
    uid = callback.from_user.id
    unique_sum = generate_unique_amount(uid)
    formatted_sum = f"{unique_sum:,}".replace(",", " ")

    text = (
        f"💳 **VIP obuna uchun avtomatik to'lov**\n\n"
        f"1️⃣ Quyidagi kartaga **ANIQ** ko'rsatilgan summani o'tkazing:\n"
        f"💰 Summa: `{formatted_sum}` so'm\n"
        f"💳 Karta: `{CARD_NUMBER}`\n"
        f"👤 Egasi: **{CARD_HOLDER}**\n\n"
        f"⚠️ **Muhim:** Summani tiyinigacha aniq (`{unique_sum}`) kiriting! "
        f"Tizim aynan shu summa orqali sizni taniydi va to'lov o'tishi bilan **5 soniyada VIP avtomatik yoqiladi**.\n"
        f"⏳ Amal qilish muddati: **15 daqiqa**."
    )
    await callback.message.edit_text(text, parse_mode="Markdown")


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
                f"🎉 **To'lov muvaffaqiyatli qabul qilindi!** (`{matched_amount}` so'm)\n\n"
                f"✅ Sizning **VIP** obunangiz avtomatik faollashtirildi!",
                parse_mode="Markdown",
            )
            if ADMIN_ID:
                await bot.send_message(
                    ADMIN_ID,
                    f"💰 **Yangi avtomatik to'lov!**\n• User ID: `{matched_uid}`\n• Summa: `{matched_amount}` so'm",
                    parse_mode="Markdown",
                )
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
