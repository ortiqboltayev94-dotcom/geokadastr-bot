import asyncio
import logging
import os
import shutil
import uuid
from typing import Optional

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
    FREE_DAILY_LIMIT,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    PAYMENT_CARD,
    TEMP_DIR,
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
from texts import TEXTS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("geokadastr_bot")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi! .env fayl yoki muhit o'zgaruvchisini sozlang.")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

genai_client: Optional[genai.Client] = None
if GEMINI_API_KEY:
    genai_client = genai.Client(api_key=GEMINI_API_KEY)


class GeoStates(StatesGroup):
    waiting_coord_convert = State()
    waiting_reverse_coord = State()
    waiting_two_points = State()
    waiting_polygon_points = State()
    waiting_buffer_input = State()
    waiting_address_search = State()
    waiting_file_upload = State()
    waiting_ai_question = State()
    waiting_broadcast = State()


AI_SYSTEM_PROMPT = """Siz "GeoKadastr Pro" kompaniyasining professional AI eksperti, tajribali kadastr muhandisi va geodezistisiz.
Vazifalaringiz:
1. Kadastr xizmatlari bo'yicha maslahat (yer uchastkalarini xatlovdan o'tkazish, ko'chmas mulkni ro'yxatdan o'tkazish).
2. Geodeziya va topografiya (toposyomka, chegaralarni belgilash, maydon o'lchash).
3. Muhandislik qidiruv ishlari va O'zbekiston yer/shaharsozlik qonunchiligi bo'yicha amaliy tushuntirishlar.
Qoidalar:
- Javoblar aniq, xushmuomala va qisqa (2-3 paragraf) bo'lsin.
- Davlat organlari muddatlariga asossiz qisqa va'da bermang.
- Muhim qismlarni **qalin**, ro'yxatlarni •, raqam/formulalarni `kod` formatida bering.
"""


def get_lang(user_id: int) -> str:
    user = get_user(user_id)
    lang = user.get("lang") or "uz"
    return lang if lang in TEXTS else "uz"


def t(user_id: int, key: str) -> str:
    lang = get_lang(user_id)
    return TEXTS[lang].get(key) or TEXTS["uz"].get(key) or key


def get_main_menu(lang: str = "uz") -> ReplyKeyboardMarkup:
    d = TEXTS.get(lang, TEXTS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=d["btn_loc"], request_location=True)],
            [KeyboardButton(text=d["btn_conv"]), KeyboardButton(text=d["btn_rev"])],
            [KeyboardButton(text=d["btn_dist"]), KeyboardButton(text=d["btn_poly"])],
            [KeyboardButton(text=d["btn_buf"]), KeyboardButton(text=d["btn_addr"])],
            [KeyboardButton(text=d["btn_files"]), KeyboardButton(text="🤖 AI Ekspert")],
            [KeyboardButton(text=d["btn_vip"]), KeyboardButton(text=d["btn_lang"])],
            [KeyboardButton(text=d["btn_cancel"])],
        ],
        resize_keyboard=True,
    )


def get_phone_menu(lang: str = "uz") -> ReplyKeyboardMarkup:
    d = TEXTS.get(lang, TEXTS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=d["btn_send_phone"], request_contact=True)],
            [KeyboardButton(text=d["btn_cancel"])],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def get_lang_keyboard() -> InlineKeyboardMarkup:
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
    full_name = message.from_user.full_name or ""
    username = message.from_user.username or ""
    register_user(uid, full_name, username)

    if uid in ADMIN_IDS:
        return True

    allowed, _ = check_and_increment_limit(uid, free_limit=FREE_DAILY_LIMIT)
    if not allowed:
        await message.answer(t(uid, "limit_reached"), parse_mode="Markdown")
        return False
    return True


async def ask_ai_expert(question: str) -> str:
    if not genai_client:
        return "⚠️ AI ekspert hozircha sozlanmagan (`GEMINI_API_KEY` kiritilmagan)."
    try:
        resp = await asyncio.to_thread(
            genai_client.models.generate_content,
            model=GEMINI_MODEL,
            contents=f"{AI_SYSTEM_PROMPT}\n\nSavol: {question}",
        )
        return resp.text or "⚠️ Javob qaytarilmadi."
    except Exception as e:
        logger.exception("Gemini AI xatosi: %s", e)
        return f"⚠️ AI xatosi: {e}"


def parse_lat_lon_lines(raw_text: str) -> list[tuple[float, float]]:
    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    points: list[tuple[float, float]] = []
    for ln in lines:
        lat, lon = parse_dms_or_dd(ln)
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"Koordinata diapazondan tashqarida: {ln}")
        points.append((lat, lon))
    return points


@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    lang = get_lang(uid)
    await message.answer(t(uid, "welcome"), reply_markup=get_main_menu(lang), parse_mode="Markdown")


@dp.message(Command("ask"))
async def cmd_ask(message: types.Message, state: FSMContext):
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    await state.set_state(GeoStates.waiting_ai_question)
    await message.answer("🤖 Savolingizni yozing (kadastr, geodeziya, qonunchilik):", parse_mode="Markdown")


@dp.message(F.text == "🤖 AI Ekspert")
async def btn_ai_expert(message: types.Message, state: FSMContext):
    await cmd_ask(message, state)


@dp.message(GeoStates.waiting_ai_question)
async def process_ai_question(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    wait_msg = await message.answer(t(message.from_user.id, "wait"))
    answer = await ask_ai_expert((message.text or "").strip())
    try:
        await wait_msg.delete()
    except Exception:
        pass
    await message.answer(f"💬 **AI Ekspert javobi:**\n\n{answer}", parse_mode="Markdown")
    await state.clear()


@dp.message(F.text.in_([TEXTS["uz"]["btn_cancel"], TEXTS["ru"]["btn_cancel"], TEXTS["en"]["btn_cancel"]]))
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    await message.answer(t(uid, "welcome"), reply_markup=get_main_menu(get_lang(uid)), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_lang"], TEXTS["ru"]["btn_lang"], TEXTS["en"]["btn_lang"]]))
async def cmd_change_lang(message: types.Message):
    await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=get_lang_keyboard())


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
    await callback.message.answer(TEXTS[lang]["welcome"], reply_markup=get_main_menu(lang), parse_mode="Markdown")
    await callback.answer()


@dp.message(F.contact)
async def handle_contact(message: types.Message):
    if not message.contact:
        return
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    set_phone(uid, message.contact.phone_number)
    lang = get_lang(uid)
    await message.answer(t(uid, "reg_done"), reply_markup=get_main_menu(lang), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"], TEXTS["en"]["btn_vip"]]))
async def show_profile_vip(message: types.Message):
    uid = message.from_user.id
    register_user(uid, message.from_user.full_name or "", message.from_user.username or "")
    u = get_user(uid)
    vip_status = "💎 VIP (Cheksiz)" if u["is_vip"] == 1 or uid in ADMIN_IDS else f"🆓 Bepul ({u['daily_count']}/{FREE_DAILY_LIMIT})"
    info = t(uid, "vip_info").format(uid=uid)
    info = info.replace("8600 0000 0000 0000", PAYMENT_CARD).replace("Admin", ADMIN_CONTACT)
    phone_line = f"\n📱 Telefon: `{u['phone']}`" if u["phone"] else f"\n📱 {t(uid, 'ask_phone')}"
    markup = None if u["phone"] else get_phone_menu(get_lang(uid))
    await message.answer(
        f"👤 **ID:** `{uid}`\n📊 **Holat:** {vip_status}\n🔢 **Jami so'rovlar:** `{u['total_requests']}`{phone_line}\n\n{info}",
        reply_markup=markup,
        parse_mode="Markdown",
    )


@dp.message(F.location)
async def handle_location(message: types.Message):
    if not await ensure_quota(message):
        return
    uid = message.from_user.id
    wait_msg = await message.answer(t(uid, "wait"))
    lat, lon = message.location.latitude, message.location.longitude
    try:
        conv = convert_wgs_to_all(lat, lon)
        geo_info = await asyncio.to_thread(get_address_and_elevation, lat, lon)
        img_buf = await asyncio.to_thread(render_satellite_map, lat, lon)
        elev_str = f"{geo_info['elevation_m']} m" if geo_info["elevation_m"] is not None else "Noma'lum"
        text = (
            f"📍 **Joylashuv tahlili**\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}` (`{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`)\n"
            f"• **{conv['utm_name']}:** X=`{conv['utm_x']:.2f}`, Y=`{conv['utm_y']:.2f}`\n"
            f"• **{conv['sk42_name']}:** X=`{conv['sk42_x']:.2f}`, Y=`{conv['sk42_y']:.2f}`\n"
            f"• Dengiz sathidan balandlik: `{elev_str}`\n"
            f"• Manzil: {geo_info['address']}"
        )
        await message.answer_photo(BufferedInputFile(img_buf.getvalue(), filename="location_hybrid.png"), caption=text, parse_mode="Markdown")
    except Exception as e:
        logger.exception("Lokatsiya xatosi: %s", e)
        await message.answer(f"⚠️ Xatolik: {e}")
    finally:
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(F.text.in_([TEXTS["uz"]["btn_conv"], TEXTS["ru"]["btn_conv"], TEXTS["en"]["btn_conv"]]))
async def ask_convert(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_coord_convert)
    await message.answer(t(message.from_user.id, "ask_conv"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_coord_convert)
async def process_convert(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        lat, lon = parse_dms_or_dd(message.text or "")
        res = convert_wgs_to_all(lat, lon)
        text = (
            f"✅ **Koordinata konvertatsiyasi**\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}`\n"
            f"• DMS: `{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`\n"
            f"• **{res['utm_name']}:** X=`{res['utm_x']:.3f}`, Y=`{res['utm_y']:.3f}`\n"
            f"• **{res['sk42_name']}:** X=`{res['sk42_x']:.3f}`, Y=`{res['sk42_y']:.3f}`"
        )
        await message.answer(text, parse_mode="Markdown")
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(message.from_user.id, 'ask_conv')}", parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_rev"], TEXTS["ru"]["btn_rev"], TEXTS["en"]["btn_rev"]]))
async def ask_reverse(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_reverse_coord)
    await message.answer(t(message.from_user.id, "ask_rev"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_reverse_coord)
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
            raise ValueError("Kamida 2 ta koordinata (X, Y) kiriting.")
        x, y = parts[0], parts[1]
        zone = int(parts[2]) if len(parts) >= 3 else (41 if x < 500000 and system == "utm" else 42)
        lat, lon = convert_metric_to_wgs(x, y, system=system, zone=zone)
        await message.answer(
            f"✅ **Teskari konvertatsiya ({system.upper()}, Zona {zone})**\n"
            f"• WGS84: `{lat:.6f}, {lon:.6f}`\n"
            f"• DMS: `{dd_to_dms(lat, True)}`, `{dd_to_dms(lon, False)}`\n"
            f"• Google Maps: https://maps.google.com/?q={lat},{lon}",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(message.from_user.id, 'ask_rev')}", parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_dist"], TEXTS["ru"]["btn_dist"], TEXTS["en"]["btn_dist"]]))
async def ask_two_points(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_two_points)
    await message.answer(t(message.from_user.id, "ask_dist"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_two_points)
async def process_two_points(message: types.Message, state: FSMContext):
    if not await ensure_quota(message):
        await state.clear()
        return
    try:
        pts = parse_lat_lon_lines(message.text or "")
        if len(pts) != 2:
            raise ValueError("Aynan 2 ta nuqta kiriting (har biri yangi qatorda).")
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
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(message.from_user.id, 'ask_dist')}", parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_poly"], TEXTS["ru"]["btn_poly"], TEXTS["en"]["btn_poly"]]))
async def ask_polygon(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_polygon_points)
    await message.answer(t(message.from_user.id, "ask_poly"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_polygon_points)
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
            raise ValueError("Poligon uchun kamida 3 ta burchak nuqtasi kerak.")
        dxf_path = os.path.join(job_dir, "uchastka.dxf")
        docx_path = os.path.join(job_dir, "vedomost.docx")
        res = await asyncio.to_thread(build_polygon_and_dxf, pts, dxf_path)
        await asyncio.to_thread(generate_word_vedomost, res["gdf"], docx_path)
        map_buf = await asyncio.to_thread(render_satellite_map, pts[0][0], pts[0][1], pts)

        caption = (
            f"📐 **Poligon natijalari ({res['utm_name']})**\n"
            f"• Maydon: **`{res['area_sqm']:.2f} m²`** (`{res['area_sotix']:.2f} sotix` | `{res['area_ha']:.4f} ga`)\n"
            f"• Perimetr: **`{res['perimeter_m']:.2f} m`**\n"
            f"• Nuqtalar soni: `{res['points_count']}`"
        )
        await message.answer_photo(BufferedInputFile(map_buf.getvalue(), filename="polygon_map.png"), caption=caption, parse_mode="Markdown")
        await message.answer_document(FSInputFile(dxf_path, filename="uchastka.dxf"))
        await message.answer_document(FSInputFile(docx_path, filename="vedomost.docx"))
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(uid, 'ask_poly')}", parse_mode="Markdown")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(F.text.in_([TEXTS["uz"]["btn_buf"], TEXTS["ru"]["btn_buf"], TEXTS["en"]["btn_buf"]]))
async def ask_buffer(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_buffer_input)
    await message.answer(t(message.from_user.id, "ask_buf"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_buffer_input)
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
            raise ValueError("Format: `lat, lon, radius_m` (masalan: `38.8612, 65.7847, 100`).")
        lat, lon, radius_m = float(parts[0]), float(parts[1]), float(parts[2])
        if radius_m <= 0:
            raise ValueError("Radius 0 dan katta bo'lishi kerak.")
        gj_path = os.path.join(job_dir, "buffer.geojson")
        dxf_path = os.path.join(job_dir, "buffer.dxf")
        res = await asyncio.to_thread(create_buffer_zone, lat, lon, radius_m, gj_path, dxf_path)
        await message.answer(
            f"⭕ **Bufer zona ({radius_m:.1f} m)**\n"
            f"• Proyeksiya: `{res['utm_name']}`\n"
            f"• Maydon: **`{res['area_sqm']:.2f} m²`** (`{res['area_ha']:.4f} ga`)",
            parse_mode="Markdown",
        )
        await message.answer_document(FSInputFile(gj_path, filename="buffer.geojson"))
        await message.answer_document(FSInputFile(dxf_path, filename="buffer.dxf"))
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(uid, 'ask_buf')}", parse_mode="Markdown")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


@dp.message(F.text.in_([TEXTS["uz"]["btn_addr"], TEXTS["ru"]["btn_addr"], TEXTS["en"]["btn_addr"]]))
async def ask_address(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_address_search)
    await message.answer(t(message.from_user.id, "ask_addr"), parse_mode="Markdown")


@dp.message(GeoStates.waiting_address_search)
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
            f"• Google Maps: https://maps.google.com/?q={lat},{lon}",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ {e}\n{t(message.from_user.id, 'ask_addr')}", parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_files"], TEXTS["ru"]["btn_files"], TEXTS["en"]["btn_files"]]))
async def ask_files(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_file_upload)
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
            await message.answer(f"✅ Excel fayldan `{count}` ta qator qayta ishlandi.", parse_mode="Markdown")
            await message.answer_document(FSInputFile(out_xlsx, filename="converted_coords.xlsx"))
        elif lower.endswith((".zip", ".kml", ".gpx", ".geojson", ".json", ".shp")):
            extract_dir = os.path.join(job_dir, "extracted")
            os.makedirs(extract_dir, exist_ok=True)
            gdf = await asyncio.to_thread(read_any_spatial_file, in_path, extract_dir)
            docx_path = os.path.join(job_dir, "vedomost.docx")
            await asyncio.to_thread(generate_word_vedomost, gdf, docx_path)
            await message.answer(f"✅ Fazoviy obyektlar soni: `{len(gdf)}` ta. Word vedomost tayyor.", parse_mode="Markdown")
            await message.answer_document(FSInputFile(docx_path, filename="vedomost.docx"))
        else:
            await message.answer("⚠️ Qo'llab-quvvatlanadigan formatlar: `.xlsx`, `.zip` (SHP), `.kml`, `.gpx`, `.geojson`.")
        await state.clear()
    except Exception as e:
        logger.exception("Fayl qayta ishlash xatosi: %s", e)
        await message.answer(f"⚠️ Faylni o'qishda xato: {e}")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
        try:
            await wait_msg.delete()
        except Exception:
            pass


@dp.message(Command("stats"))
async def cmd_stats(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(f"⛔ Ruxsat yo'q. ID: `{message.from_user.id}`", parse_mode="Markdown")
        return
    s = get_stats()
    await message.answer(
        f"📊 **Statistika**\n"
        f"• Jami foydalanuvchilar: `{s['total_users']}`\n"
        f"• Bugun faol: `{s['active_today']}`\n"
        f"• VIP obunachilar: `{s['vip_users']}`\n"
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
    await message.answer(f"✅ Foydalanuvchi `{target_id}` uchun VIP holati: `{status}`", parse_mode="Markdown")


@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(f"⛔ Siz admin emassiz. ID: `{message.from_user.id}`", parse_mode="Markdown")
        return
    s = get_stats()
    text = (
        f"👑 **Admin Panel**\n\n"
        f"• Foydalanuvchilar: `{s['total_users']}` (Bugun faol: `{s['active_today']}`, VIP: `{s['vip_users']}`)\n"
        f"• AI Ekspert: {'✅ Yoqilgan' if genai_client else '❌ Yoqilmagan'}\n\n"
        f"**Buyruqlar:**\n"
        f"• `/stats` — Batafsil statistika\n"
        f"• `/vip <user_id> [0|1]` — VIP berish/olish\n"
        f"• `/broadcast` — Barcha foydalanuvchilarga xabar"
    )
    await message.answer(text, parse_mode="Markdown")


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(GeoStates.waiting_broadcast)
    await message.answer("📢 Yuboriladigan xabar matnini kiriting (bekor qilish uchun `/start` yoki tugmani bosing):")


@dp.message(GeoStates.waiting_broadcast)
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
    await message.answer(f"📢 Xabar yuborildi: `{sent}` ta muvaffaqiyatli, `{failed}` ta xato.", parse_mode="Markdown")
    await state.clear()


async def main():
    os.makedirs(TEMP_DIR, exist_ok=True)
    init_db()
    logger.info("GeoKadastr Pro ishga tushmoqda. Adminlar: %s", ADMIN_IDS)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
