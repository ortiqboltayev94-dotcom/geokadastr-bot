import asyncio
import logging
import os
import shutil
import uuid
from typing import Optional

from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from google import genai

from config import (
    ADMIN_CONTACT,
    ADMIN_IDS,
    BOT_TOKEN,
    DB_PATH,
    FREE_DAILY_LIMIT,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    PAYMENT_CARD,
    TEMP_DIR,
)
from construction_utils import (
    calc_brick_masonry,
    calc_concrete_volume,
    calc_polygon_area_utm,
    calc_rebar_weight,
    calc_rectangle_diagonal_and_dxf,
    calc_roof_sheets,
)
from database import (
    check_and_increment_limit,
    get_all_user_ids,
    get_stats,
    get_user,
    init_db,
    register_user,
    set_language,
    set_phone,
    set_vip,
)
from detektiv_router import router as detektiv_router
from geo_utils import (
    build_polygon_and_dxf,
    calc_distance_azimuth,
    convert_metric_to_wgs,
    convert_wgs_to_all,
    create_buffer_zone,
    dd_to_dms,
    geocode_text_address,
    generate_word_vedomost,
    get_address_and_elevation,
    parse_dms_or_dd,
    process_excel_batch,
    read_any_spatial_file,
    render_satellite_map,
)
from materials_db import init_materials_tables
from shop_handlers import shop_router
from texts import TEXTS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("geokadastr_pro.bot")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi! .env yoki Render Environment Variables ichida BOT_TOKEN kiriting.")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
dp.include_router(shop_router)
dp.include_router(detektiv_router)

genai_client: Optional[genai.Client] = None
if GEMINI_API_KEY:
    genai_client = genai.Client(api_key=GEMINI_API_KEY)


class BotStates(StatesGroup):
    # Geodeziya & Kadastr
    waiting_coord_convert = State()
    waiting_reverse_coord = State()
    waiting_two_points = State()
    waiting_polygon_points = State()
    waiting_buffer_input = State()
    waiting_address_search = State()
    waiting_file_upload = State()
    waiting_ai_question = State()

    # Qurilish hisob-kitoblari (faqat aniq o'lchamlar)
    waiting_brick_input = State()
    waiting_concrete_input = State()
    waiting_rebar_input = State()
    waiting_roof_input = State()
    waiting_diag_input = State()
    waiting_cadastr_poly_input = State()

    # Admin broadcast
    waiting_broadcast = State()


AI_SYSTEM_PROMPT = """Siz "GeoKadastr Pro" platformasining tajribali kadastr, geodeziya va qurilish eksperti siz.
Qoidalar:
1. Javoblar aniq, xushmuomala va qisqa (2-3 paragraf) bo'lsin.
2. Davlat organlari muddatlariga asossiz va'da bermang.
3. Taxminiy narx yoki o'zboshimcha son qo'shmang; foydalanuvchi kiritgan qiymatlarga tayaning.
4. Muhim qismlarni **qalin**, ro'yxatlarni •, raqam/formulalarni `kod` formatida yozing.
"""


# ==========================================================
# YORDAMCHI FUNKSIYALAR VA KLAVIATURALAR
# ==========================================================
def get_lang(user_id: int) -> str:
    user = get_user(user_id)
    lang = user.get("lang") or "uz"
    return lang if lang in TEXTS else "uz"


def t(user_id: int, key: str) -> str:
    lang = get_lang(user_id)
    return TEXTS[lang].get(key) or TEXTS["uz"].get(key) or key


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Qisqa va ekranda kesilmaydigan asosiy menyu."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Lokatsiya", request_location=True), KeyboardButton(text="🔄 Konvertor")],
            [KeyboardButton(text="🧭 Teskari GPS"), KeyboardButton(text="📏 Masofa/Azimut")],
            [KeyboardButton(text="📐 Poligon+DXF"), KeyboardButton(text="⭕ Bufer zona")],
            [KeyboardButton(text="🔍 Manzil ➔ GPS"), KeyboardButton(text="📊 Fayllar")],
            [KeyboardButton(text="🏗 Qurilish hisobi"), KeyboardButton(text="🏪 Qurilish materiallari")],
            [KeyboardButton(text="🕹 Kadastr Detektivi"), KeyboardButton(text="🤖 AI Ekspert")],
            [KeyboardButton(text="💎 Profil / VIP"), KeyboardButton(text="🌐 Til")],
            [KeyboardButton(text="❌ Bekor qilish")],
        ],
        resize_keyboard=True,
    )


def construction_menu_keyboard() -> ReplyKeyboardMarkup:
    """Qurilish hisob-kitoblari ichki menyusi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧱 G'isht/Blok"), KeyboardButton(text="🏗 Beton hajmi")],
            [KeyboardButton(text="🔩 Armatura (kg)"), KeyboardButton(text="🏠 Tom listlari")],
            [KeyboardButton(text="📐 Diagonal+DXF"), KeyboardButton(text="🗺 Uchastka (UTM)")],
            [KeyboardButton(text="⬅️ Asosiy menyu")],
        ],
        resize_keyboard=True,
    )


def lang_inline_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="set_lang:uz"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang:ru"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang:en"),
            ]
        ]
    )


async def ensure_quota(message: types.Message) -> bool:
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")

    if uid in ADMIN_IDS:
        return True

    allowed, _ = check_and_increment_limit(uid, free_limit=FREE_DAILY_LIMIT)
    if not allowed:
        await message.answer(t(uid, "limit_reached"), parse_mode="Markdown")
        return False
    return True


async def ask_ai_with_retry(question: str, retries: int = 2) -> str:
    if not genai_client:
        return "⚠️ AI ekspert hozircha ulanmagan (`GEMINI_API_KEY` kiritilmagan)."

    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            resp = await asyncio.to_thread(
                genai_client.models.generate_content,
                model=GEMINI_MODEL,
                contents=f"{AI_SYSTEM_PROMPT}\n\nSavol: {question}",
            )
            if resp and resp.text:
                return resp.text
            return "⚠️ Bo'sh javob qaytdi."
        except Exception as exc:
            last_err = exc
            logger.warning("Gemini urinish %s xatosi: %s", attempt + 1, exc)
            if attempt < retries:
                await asyncio.sleep(1.0 * (attempt + 1))

    return f"⚠️ AI xizmati vaqtincha javob bermadi: {last_err}"


def parse_lat_lon_lines(raw_text: str) -> list[tuple[float, float]]:
    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    points: list[tuple[float, float]] = []
    for ln in lines:
        lat, lon = parse_dms_or_dd(ln)
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"Koordinata chegaradan tashqarida: {ln}")
        points.append((lat, lon))
    return points


def parse_float_tokens(raw_text: str) -> list[float]:
    normalized = raw_text.replace(";", ",").replace("\n", ",")
    tokens = [p.strip() for p in normalized.split(",") if p.strip()]
    return [float(tok) for tok in tokens]


# ==========================================================
# ASOSIY BUYRUQLAR VA NAVIGATSIYA
# ==========================================================
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    await message.answer(t(uid, "welcome"), reply_markup=main_menu_keyboard(), parse_mode="Markdown")


@dp.message(F.text.in_(["❌ Bekor qilish", "⬅️ Asosiy menyu", TEXTS["uz"]["btn_cancel"], TEXTS["ru"]["btn_cancel"], TEXTS["en"]["btn_cancel"]]))
async def cmd_cancel_or_back(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    await message.answer(t(uid, "welcome"), reply_markup=main_menu_keyboard(), parse_mode="Markdown")


@dp.message(F.text.in_(["🌐 Til", TEXTS["uz"]["btn_lang"], TEXTS["ru"]["btn_lang"], TEXTS["en"]["btn_lang"]]))
async def cmd_lang(message: types.Message):
    await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=lang_inline_keyboard())


@dp.callback_query(F.data.startswith("set_lang:"))
async def cb_set_lang(callback: types.CallbackQuery):
    lang = callback.data.split(":", 1)[1]
    if lang not in TEXTS:
        await callback.answer("Noto'g'ri til", show_alert=True)
        return
    uid = callback.from_user.id
    register_user(uid, callback.from_user.full_name or "", callback.from_user.username or "")
    set_language(uid, lang)
    await callback.message.edit_text(TEXTS[lang]["reg_done"])
    await callback.message.answer(TEXTS[lang]["welcome"], reply_markup=main_menu_keyboard(), parse_mode="Markdown")
    await callback.answer()


@dp.message(F.contact)
async def handle_contact(message: types.Message):
    if not message.contact:
        return
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    set_phone(uid, message.contact.phone_number)
    await message.answer(t(uid, "reg_done"), reply_markup=main_menu_keyboard(), parse_mode="Markdown")


@dp.message(F.text.in_(["💎 Profil / VIP", TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"], TEXTS["en"]["btn_vip"]]))
async def cmd_profile(message: types.Message):
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    u = get_user(uid)
    vip_label = "💎 VIP (Cheksiz)" if u["is_vip"] == 1 or uid in ADMIN_IDS else f"🆓 Bepul ({u['daily_count']}/{FREE_DAILY_LIMIT})"
    info = t(uid, "vip_info").format(uid=uid)
    info = info.replace("8600 0000 0000 0000", PAYMENT_CARD).replace("Admin", ADMIN_CONTACT)
    phone_line = f"\n📱 Telefon: `{u['phone']}`" if u.get("phone") else ""
    await message.answer(
        f"👤 **ID:** `{uid}`\n📊 **Holat:** {vip_label}\n🔢 **Jami so'rovlar:** `{u['total_requests']}`{phone_line}\n\n{info}",
        parse_mode="Markdown",
    )


# ==========================================================
# AI EKSPERT
# ==========================================================
@dp.message(Command("ask"))
@dp.message(F.text == "🤖 AI Ekspert")
async def ask_ai_start(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_ai_question)
    await message.answer("🤖 Kadastr, geodeziya yoki qurilish bo'yicha savolingizni yozing:")


@dp.message(BotStates.waiting_ai_question)
async def ask_ai_process(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    wait_msg = await message.answer(t(message.from_user.id, "wait"))
    reply = await ask_ai_with_retry((message.text or "").strip())
    try:
        await wait_msg.delete()
    except Exception:
        pass
    await message.answer(f"💬 **AI Ekspert:**\n\n{reply}", parse_mode="Markdown")
    await state.clear()


# ==========================================================
# GEODEZIYA VA KADASTR FUNKSIYALARI
# ==========================================================
@dp.message(F.location)
async def handle_location(message: types.Message):
    if not await ensure_quota(message):
        return
    uid = message.from_user.id
    wait_msg = await message.answer(t(uid, "wait"))
    lat, lon = message.location.latitude, message.location.longitude
    try:
        conv = convert_wgs_to_all(lat, lon)
        info = await asyncio.to_thread(get_address_and_elevation, lat, lon)
        img_buf = await asyncio.to_thread(render_satellite_map, lat, lon)
        elev = f"{info['elevation_m']} m" if info["elevation_m"] is not None else "Noma'lum"
        caption = (
            f"📍 **Joylashuv ma'lumotlari**\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}` (`{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`)\n"
            f"• **{conv['utm_name']}:** X=`{conv['utm_x']:.2f}`, Y=`{conv['utm_y']:.2f}`\n"
            f"• **{conv['sk42_name']}:** X=`{conv['sk42_x']:.2f}`, Y=`{conv['sk42_y']:.2f}`\n"
            f"• Balandlik: `{elev}`\n"
            f"• Manzil: {info['address']}"
        )
        await message.answer_photo(BufferedInputFile(img_buf.getvalue(), filename="location.png"), caption=caption, parse_mode="Markdown")
    except Exception as exc:
        logger.exception("Lokatsiya xatosi: %s", exc)
        await message.answer(f"⚠️ Xatolik: {exc}")
    finally:
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(F.text == "🔄 Konvertor")
async def start_convert(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_coord_convert)
    await message.answer(t(message.from_user.id, "ask_conv"), parse_mode="Markdown")


@dp.message(BotStates.waiting_coord_convert)
async def process_convert(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        lat, lon = parse_dms_or_dd(message.text or "")
        res = convert_wgs_to_all(lat, lon)
        await message.answer(
            f"✅ **Konvertatsiya natijasi**\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}`\n"
            f"• DMS: `{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`\n"
            f"• **{res['utm_name']}:** X=`{res['utm_x']:.3f}`, Y=`{res['utm_y']:.3f}`\n"
            f"• **{res['sk42_name']}:** X=`{res['sk42_x']:.3f}`, Y=`{res['sk42_y']:.3f}`",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(message.from_user.id, 'ask_conv')}", parse_mode="Markdown")


@dp.message(F.text == "🧭 Teskari GPS")
async def start_reverse(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_reverse_coord)
    await message.answer(t(message.from_user.id, "ask_rev"), parse_mode="Markdown")


@dp.message(BotStates.waiting_reverse_coord)
async def process_reverse(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    raw = (message.text or "").strip()
    try:
        lower = raw.lower()
        system = "sk42" if lower.startswith("sk") else "utm"
        cleaned = lower.replace("sk42", "").replace("sk", "").replace("utm", "").strip()
        parts = [float(p.strip()) for p in cleaned.replace(";", ",").split(",") if p.strip()]
        if len(parts) < 2:
            raise ValueError("Kamida 2 ta qiymat (X, Y) kiriting.")
        x, y = parts[0], parts[1]
        zone = int(parts[2]) if len(parts) >= 3 else (41 if x < 500000 and system == "utm" else 42)
        lat, lon = convert_metric_to_wgs(x, y, system=system, zone=zone)
        await message.answer(
            f"✅ **WGS84 ({system.upper()}, Zona {zone})**\n"
            f"• Koordinata: `{lat:.6f}, {lon:.6f}`\n"
            f"• DMS: `{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`\n"
            f"• Xarita: https://maps.google.com/?q={lat},{lon}",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(message.from_user.id, 'ask_rev')}", parse_mode="Markdown")


@dp.message(F.text == "📏 Masofa/Azimut")
async def start_distance(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_two_points)
    await message.answer(t(message.from_user.id, "ask_dist"), parse_mode="Markdown")


@dp.message(BotStates.waiting_two_points)
async def process_distance(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        pts = parse_lat_lon_lines(message.text or "")
        if len(pts) != 2:
            raise ValueError("Aynan 2 ta nuqta kiriting.")
        (lat1, lon1), (lat2, lon2) = pts
        d = calc_distance_azimuth(lat1, lon1, lat2, lon2)
        await message.answer(
            f"📏 **Masofa va Azimut**\n"
            f"• Masofa: **`{d['distance_m']:.2f} m`** (`{d['distance_km']:.4f} km`)\n"
            f"• To'g'ri azimut: **`{d['forward_azimuth']:.2f}°`**\n"
            f"• Teskari azimut: **`{d['back_azimuth']:.2f}°`**",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(message.from_user.id, 'ask_dist')}", parse_mode="Markdown")


@dp.message(F.text == "📐 Poligon+DXF")
async def start_polygon(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_polygon_points)
    await message.answer(t(message.from_user.id, "ask_poly"), parse_mode="Markdown")


@dp.message(BotStates.waiting_polygon_points)
async def process_polygon(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    uid = message.from_user.id
    wait_msg = await message.answer(t(uid, "wait"))
    job_dir = os.path.join(TEMP_DIR, f"poly_{uid}_{uuid.uuid4().hex[:8]}")
    os.makedirs(job_dir, exist_ok=True)
    try:
        pts = parse_lat_lon_lines(message.text or "")
        if len(pts) < 3:
            raise ValueError("Kamida 3 ta nuqta kiriting.")
        dxf_path = os.path.join(job_dir, "uchastka.dxf")
        docx_path = os.path.join(job_dir, "vedomost.docx")
        res = await asyncio.to_thread(build_polygon_and_dxf, pts, dxf_path)
        await asyncio.to_thread(generate_word_vedomost, res["gdf"], docx_path)
        map_buf = await asyncio.to_thread(render_satellite_map, pts[0][0], pts[0][1], pts)

        caption = (
            f"📐 **Poligon ({res['utm_name']})**\n"
            f"• Maydon: **`{res['area_sqm']:.2f} m²`** (`{res['area_sotix']:.2f} sotix` | `{res['area_ha']:.4f} ga`)\n"
            f"• Perimetr: **`{res['perimeter_m']:.2f} m`**"
        )
        await message.answer_photo(BufferedInputFile(map_buf.getvalue(), filename="polygon.png"), caption=caption, parse_mode="Markdown")
        await message.answer_document(FSInputFile(dxf_path, filename="uchastka.dxf"))
        await message.answer_document(FSInputFile(docx_path, filename="vedomost.docx"))
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(uid, 'ask_poly')}", parse_mode="Markdown")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(F.text == "⭕ Bufer zona")
async def start_buffer(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_buffer_input)
    await message.answer(t(message.from_user.id, "ask_buf"), parse_mode="Markdown")


@dp.message(BotStates.waiting_buffer_input)
async def process_buffer(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    uid = message.from_user.id
    job_dir = os.path.join(TEMP_DIR, f"buf_{uid}_{uuid.uuid4().hex[:8]}")
    os.makedirs(job_dir, exist_ok=True)
    try:
        parts = [p.strip() for p in (message.text or "").replace(";", ",").split(",") if p.strip()]
        if len(parts) != 3:
            raise ValueError("Format: `lat, lon, radius_m`")
        lat, lon, radius_m = float(parts[0]), float(parts[1]), float(parts[2])
        if radius_m <= 0:
            raise ValueError("Radius 0 dan katta bo'lishi kerak.")
        gj_path = os.path.join(job_dir, "buffer.geojson")
        dxf_path = os.path.join(job_dir, "buffer.dxf")
        res = await asyncio.to_thread(create_buffer_zone, lat, lon, radius_m, gj_path, dxf_path)
        await message.answer(
            f"⭕ **Bufer zona ({radius_m:.1f} m, {res['utm_name']})**\n"
            f"• Maydon: **`{res['area_sqm']:.2f} m²`** (`{res['area_ha']:.4f} ga`)",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(gj_path, filename="buffer.geojson"))
        await message.answer_document(FSInputFile(dxf_path, filename="buffer.dxf"))
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(uid, 'ask_buf')}", parse_mode="Markdown")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


@dp.message(F.text == "🔍 Manzil ➔ GPS")
async def start_address(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_address_search)
    await message.answer(t(message.from_user.id, "ask_addr"), parse_mode="Markdown")


@dp.message(BotStates.waiting_address_search)
async def process_address(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        lat, lon, full_addr = await asyncio.to_thread(geocode_text_address, (message.text or "").strip())
        conv = convert_wgs_to_all(lat, lon)
        await message.answer(
            f"🔍 **Manzil topildi**\n"
            f"• Manzil: {full_addr}\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}`\n"
            f"• **{conv['utm_name']}:** X=`{conv['utm_x']:.2f}`, Y=`{conv['utm_y']:.2f}`\n"
            f"• Xarita: https://maps.google.com/?q={lat},{lon}",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}\n{t(message.from_user.id, 'ask_addr')}", parse_mode="Markdown")


@dp.message(F.text == "📊 Fayllar")
async def start_files(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_file_upload)
    await message.answer(t(message.from_user.id, "ask_files"), parse_mode="Markdown")


@dp.message(F.document)
async def handle_document(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    doc = message.document
    filename = doc.file_name or "file.bin"
    lower = filename.lower()
    uid = message.from_user.id
    wait_msg = await message.answer(t(uid, "wait"))
    job_dir = os.path.join(TEMP_DIR, f"doc_{uid}_{uuid.uuid4().hex[:8]}")
    os.makedirs(job_dir, exist_ok=True)
    in_path = os.path.join(job_dir, filename)
    try:
        await bot.download(doc, destination=in_path)
        if lower.endswith((".xlsx", ".xls")):
            out_xlsx = os.path.join(job_dir, "converted_coords.xlsx")
            count = await asyncio.to_thread(process_excel_batch, in_path, out_xlsx)
            await message.answer(f"✅ `{count}` ta qator qayta ishlandi.", parse_mode="Markdown")
            await message.answer_document(FSInputFile(out_xlsx, filename="converted_coords.xlsx"))
        elif lower.endswith((".zip", ".kml", ".gpx", ".geojson", ".json", ".shp")):
            extract_dir = os.path.join(job_dir, "extracted")
            os.makedirs(extract_dir, exist_ok=True)
            gdf = await asyncio.to_thread(read_any_spatial_file, in_path, extract_dir)
            docx_path = os.path.join(job_dir, "vedomost.docx")
            await asyncio.to_thread(generate_word_vedomost, gdf, docx_path)
            await message.answer(f"✅ Obyektlar soni: `{len(gdf)}` ta. Vedomost tayyor.", parse_mode="Markdown")
            await message.answer_document(FSInputFile(docx_path, filename="vedomost.docx"))
        else:
            await message.answer("⚠️ Formatlar: `.xlsx`, `.zip` (SHP), `.kml`, `.gpx`, `.geojson`.")
        await state.clear()
    except Exception as exc:
        logger.exception("Fayl xatosi: %s", exc)
        await message.answer(f"⚠️ Xatolik: {exc}")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
        try:
            await wait_msg.delete()
        except Exception:
            pass


# ==========================================================
# QURILISH HISOB-KITOBLARI (FAQAT ANIQ O'LCHAMLAR)
# ==========================================================
@dp.message(F.text == "🏗 Qurilish hisobi")
async def open_construction_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🏗 **Qurilish hisob-kitoblari**\n"
        "Faqat siz kiritgan aniq o'lchamlar asosida hisoblanadi (taxminiy ko'rsatkichlarsiz):",
        reply_markup=construction_menu_keyboard(),
        parse_mode="Markdown",
    )


@dp.message(F.text == "🧱 G'isht/Blok")
async def ask_brick(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_brick_input)
    await message.answer(
        "🧱 **G'isht / Blok aniq hisobi**\n"
        "Format: `uzunlik_m, balandlik_m, qalinlik_m, gisht_uz_m, gisht_en_m, gisht_bal_m, chok_m, teshik_m2, zaxira_pct`\n"
        "Masalan: `10, 3, 0.25, 0.25, 0.12, 0.065, 0.01, 2.5, 0`",
        parse_mode="Markdown",
    )


@dp.message(BotStates.waiting_brick_input)
async def process_brick(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        vals = parse_float_tokens(message.text or "")
        if len(vals) < 3:
            raise ValueError("Kamida `uzunlik_m, balandlik_m, qalinlik_m` kiriting.")
        res = calc_brick_masonry(
            length_m=vals[0],
            height_m=vals[1],
            wall_thickness_m=vals[2],
            brick_l_m=vals[3] if len(vals) > 3 else 0.25,
            brick_w_m=vals[4] if len(vals) > 4 else 0.12,
            brick_h_m=vals[5] if len(vals) > 5 else 0.065,
            joint_m=vals[6] if len(vals) > 6 else 0.01,
            openings_area_m2=vals[7] if len(vals) > 7 else 0.0,
            reserve_pct=vals[8] if len(vals) > 8 else 0.0,
        )
        await message.answer(
            f"🧱 **Natija (Zaxira: {res['reserve_pct']}%)**\n"
            f"• Sof devor yuzasi: `{res['net_area_m2']} m²` (umumiy: `{res['gross_area_m2']} m²`)\n"
            f"• Devor hajmi: `{res['net_volume_m3']} m³`\n"
            f"• Aniq hisob: `{res['exact_units']}` dona\n"
            f"• Yakuniy dona: **`{res['recommended_units']}`** dona\n"
            f"• Qorishma hajmi: `{res['mortar_volume_m3']} m³`",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")


@dp.message(F.text == "🏗 Beton hajmi")
async def ask_concrete(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_concrete_input)
    await message.answer(
        "🏗 **Beton hajmi (m³)**\n"
        "Format: `uzunlik_m, kenglik_m, balandlik_m, soni, zaxira_pct`\n"
        "Masalan: `12, 0.4, 0.8, 4, 0`",
        parse_mode="Markdown",
    )


@dp.message(BotStates.waiting_concrete_input)
async def process_concrete(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        vals = parse_float_tokens(message.text or "")
        if len(vals) < 3:
            raise ValueError("Kamida `uzunlik_m, kenglik_m, balandlik_m` kiriting.")
        res = calc_concrete_volume(
            length_m=vals[0],
            width_m=vals[1],
            height_m=vals[2],
            count=int(vals[3]) if len(vals) > 3 else 1,
            reserve_pct=vals[4] if len(vals) > 4 else 0.0,
        )
        await message.answer(
            f"🏗 **Beton hisobi (Zaxira: {res['reserve_pct']}%)**\n"
            f"• 1 dona hajmi: `{res['single_element_m3']} m³`\n"
            f"• Asosiy hajm: `{res['base_volume_m3']} m³`\n"
            f"• Yakuniy hajm: **`{res['total_volume_m3']} m³`**",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")


@dp.message(F.text == "🔩 Armatura (kg)")
async def ask_rebar(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_rebar_input)
    await message.answer(
        "🔩 **Armatura massasi (kg)**\n"
        "Format: `diametr_mm, umumiy_uzunlik_m, zaxira_pct`\n"
        "Masalan: `12, 240, 0`",
        parse_mode="Markdown",
    )


@dp.message(BotStates.waiting_rebar_input)
async def process_rebar(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        vals = parse_float_tokens(message.text or "")
        if len(vals) < 2:
            raise ValueError("`diametr_mm, umumiy_uzunlik_m` kiriting.")
        res = calc_rebar_weight(
            diameter_mm=vals[0],
            total_length_m=vals[1],
            reserve_pct=vals[2] if len(vals) > 2 else 0.0,
        )
        await message.answer(
            f"🔩 **Armatura hisobi (Ø{res['diameter_mm']} mm)**\n"
            f"• 1 metr massasi: `{res['kg_per_meter']} kg/m`\n"
            f"• Umumiy uzunlik: `{res['total_length_m']} m`\n"
            f"• Asosiy massa: `{res['base_weight_kg']} kg`\n"
            f"• Yakuniy massa: **`{res['total_weight_kg']} kg`**",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")


@dp.message(F.text == "🏠 Tom listlari")
async def ask_roof(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_roof_input)
    await message.answer(
        "🏠 **Tom yopish listlari hisobi**\n"
        "Format: `tom_yuzasi_m2, foydali_eni_m, list_uzunligi_m, zaxira_pct`\n"
        "Masalan: `120, 1.05, 6.0, 0`",
        parse_mode="Markdown",
    )


@dp.message(BotStates.waiting_roof_input)
async def process_roof(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        vals = parse_float_tokens(message.text or "")
        if len(vals) < 3:
            raise ValueError("`tom_yuzasi_m2, foydali_eni_m, list_uzunligi_m` kiriting.")
        res = calc_roof_sheets(
            roof_area_m2=vals[0],
            sheet_effective_width_m=vals[1],
            sheet_length_m=vals[2],
            reserve_pct=vals[3] if len(vals) > 3 else 0.0,
        )
        await message.answer(
            f"🏠 **Tom listlari hisobi**\n"
            f"• Tom yuzasi: `{res['roof_area_m2']} m²`\n"
            f"• 1 list foydali yuzasi: `{res['one_sheet_area_m2']} m²`\n"
            f"• Aniq hisob: `{res['exact_sheets']}` dona\n"
            f"• Yakuniy dona: **`{res['recommended_sheets']}`** dona",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")


@dp.message(F.text == "📐 Diagonal+DXF")
async def ask_diag(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_diag_input)
    await message.answer(
        "📐 **To'g'ri burchak diagonal va DXF**\n"
        "Format: `kenglik_m, uzunlik_m`\n"
        "Masalan: `8, 18`",
        parse_mode="Markdown",
    )


@dp.message(BotStates.waiting_diag_input)
async def process_diag(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    uid = message.from_user.id
    job_dir = os.path.join(TEMP_DIR, f"diag_{uid}_{uuid.uuid4().hex[:8]}")
    os.makedirs(job_dir, exist_ok=True)
    try:
        vals = parse_float_tokens(message.text or "")
        if len(vals) < 2:
            raise ValueError("`kenglik_m, uzunlik_m` kiriting.")
        dxf_path = os.path.join(job_dir, "razbivka.dxf")
        res = await asyncio.to_thread(calc_rectangle_diagonal_and_dxf, vals[0], vals[1], dxf_path)
        await message.answer(
            f"📐 **Razbivka hisobi**\n"
            f"• O'lchamlar: `{res['width_m']} m × {res['length_m']} m`\n"
            f"• Diagonal: **`{res['diagonal_m']} m`**\n"
            f"• Perimetr: `{res['perimeter_m']} m` | Maydon: `{res['area_m2']} m²`",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(dxf_path, filename="razbivka.dxf"))
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


@dp.message(F.text == "🗺 Uchastka (UTM)")
async def ask_cadastr_poly(message: types.Message, state: FSMContext):
    await state.set_state(BotStates.waiting_cadastr_poly_input)
    await message.answer(
        "🗺 **Uchastka maydoni (UTM)**\n"
        "Kamida 3 ta `lat, lon` nuqtani yangi qatorlardan yuboring:"
    )


@dp.message(BotStates.waiting_cadastr_poly_input)
async def process_cadastr_poly(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        pts = parse_lat_lon_lines(message.text or "")
        res = calc_polygon_area_utm(pts)
        await message.answer(
            f"🗺 **Uchastka maydoni ({res['epsg']})**\n"
            f"• Maydon: **`{res['area_m2']} m²`** (`{res['area_sotix']} sotix` | `{res['area_ha']} ga`)\n"
            f"• Perimetr: `{res['perimeter_m']} m`",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ {exc}", parse_mode="Markdown")


# ==========================================================
# ADMIN BUYRUQLARI
# ==========================================================
@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    s = get_stats()
    await message.answer(
        f"📊 **Statistika**\n"
        f"• Foydalanuvchilar: `{s['total_users']}`\n"
        f"• Bugun faol: `{s['active_today']}`\n"
        f"• VIP: `{s['vip_users']}`\n"
        f"• Jami so'rovlar: `{s['total_reqs']}`",
        parse_mode="Markdown",
    )


@dp.message(Command("vip"))
async def cmd_vip(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: `/vip <user_id> [0|1]`", parse_mode="Markdown")
        return
    target_id = int(parts[1])
    status = int(parts[2]) if len(parts) >= 3 and parts[2] in ("0", "1") else 1
    set_vip(target_id, status)
    await message.answer(f"✅ User `{target_id}` VIP holati: `{status}`", parse_mode="Markdown")


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(BotStates.waiting_broadcast)
    await message.answer("📢 Yuboriladigan xabarni kiriting:")


@dp.message(BotStates.waiting_broadcast)
async def process_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    user_ids = get_all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1
    await message.answer(f"📢 Yakunlandi: `{sent}` yuborildi, `{failed}` xato.", parse_mode="Markdown")
    await state.clear()


# ==========================================================
# XAVFSIZ STARTUP, HEALTHCHECK VA ISHGA TUSHIRISH
# ==========================================================
async def on_startup() -> None:
    """Webhook xatosi sabab jarayon yiqilmasligi uchun xavfsiz sozlash."""
    webhook_url = (os.getenv("WEBHOOK_URL") or "").strip()
    if webhook_url.startswith("https://"):
        try:
            await bot.set_webhook(url=webhook_url)
            logger.info("Webhook o'rnatildi: %s", webhook_url)
        except Exception as exc:
            logger.exception("set_webhook xatosi (polling davom etadi): %s", exc)
    else:
        try:
            await bot.delete_webhook(drop_pending_updates=False)
            logger.info("Webhook o'chirildi, polling rejimi faol.")
        except Exception as exc:
            logger.warning("delete_webhook ogohlantirishi: %s", exc)


async def start_web_healthcheck() -> Optional[web.AppRunner]:
    port_raw = os.getenv("PORT", "").strip()
    if not port_raw.isdigit():
        return None
    app = web.Application()
    app.router.add_get("/", lambda req: web.Response(text="OK"))
    app.router.add_get("/health", lambda req: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(port_raw))
    await site.start()
    logger.info("Healthcheck server 0.0.0.0:%s portda ishga tushdi.", port_raw)
    return runner


async def main():
    os.makedirs(TEMP_DIR, exist_ok=True)
    init_db()
    init_materials_tables(DB_PATH)
    await on_startup()
    runner = await start_web_healthcheck()
    try:
        logger.info("GeoKadastr Pro polling ishga tushmoqda...")
        await dp.start_polling(bot)
    finally:
        if runner:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
