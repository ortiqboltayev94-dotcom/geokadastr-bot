import asyncio
import os
import shutil

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
import geopandas as gpd

import geo_utils
import database as db
from texts import TEXTS

# ==========================================================
TOKEN = os.getenv("BOT_TOKEN") or "9290322468:AAErFsd1UmnkBxBCYLQgYfZfBIzQ2Q47CFI"
ADMIN_ID = 727858064
# ==========================================================

bot = Bot(token=TOKEN)
dp = Dispatcher()


class GeoStates(StatesGroup):
    waiting_coord_convert = State()
    waiting_reverse_coord = State()
    waiting_two_points = State()
    waiting_polygon_points = State()
    waiting_buffer_input = State()
    waiting_address_search = State()
    waiting_broadcast = State()


def get_menu(lang: str) -> ReplyKeyboardMarkup:
    t = TEXTS.get(lang, TEXTS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t["btn_loc"], request_location=True)],
            [KeyboardButton(text=t["btn_conv"]), KeyboardButton(text=t["btn_rev"])],
            [KeyboardButton(text=t["btn_dist"]), KeyboardButton(text=t["btn_poly"])],
            [KeyboardButton(text=t["btn_buf"]), KeyboardButton(text=t["btn_addr"])],
            [KeyboardButton(text=t["btn_files"]), KeyboardButton(text=t["btn_vip"])],
            [KeyboardButton(text=t["btn_lang"]), KeyboardButton(text=t["btn_cancel"])]
        ],
        resize_keyboard=True
    )


def get_phone_kb(lang: str) -> ReplyKeyboardMarkup:
    t = TEXTS.get(lang, TEXTS["uz"])
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t["btn_send_phone"], request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True
    )


lang_keyboard = InlineKeyboardMarkup(
    inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz"),
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")
        ]
    ]
)


def t_user(user_id: int) -> tuple[dict, str]:
    u = db.get_user(user_id)
    lang = u["lang"] if u["lang"] else "uz"
    return TEXTS.get(lang, TEXTS["uz"]), lang


async def check_access(message: types.Message) -> bool:
    uid = message.from_user.id
    if uid == ADMIN_ID:
        return True
    allowed, _ = db.check_and_increment_limit(uid, free_limit=5)
    if not allowed:
        t, _ = t_user(uid)
        await message.answer(t["limit_reached"], parse_mode="Markdown")
        return False
    return True


@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    u = db.get_user(uid)

    if not u["lang"]:
        await message.answer(
            "👋 **Assalomu alaykum! / Здравствуйте! / Welcome!**\n\n"
            "🌐 Iltimos, tilni tanlang / Пожалуйста, выберите язык / Please choose a language:",
            reply_markup=lang_keyboard,
            parse_mode="Markdown"
        )
        return

    if not u["phone"]:
        t = TEXTS.get(u["lang"], TEXTS["uz"])
        await message.answer(t["ask_phone"], reply_markup=get_phone_kb(u["lang"]), parse_mode="Markdown")
        return

    t = TEXTS.get(u["lang"], TEXTS["uz"])
    await message.answer(t["welcome"], reply_markup=get_menu(u["lang"]), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_cancel"], TEXTS["ru"]["btn_cancel"], TEXTS["en"]["btn_cancel"]]))
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.clear()
    t, lang = t_user(message.from_user.id)
    await message.answer(t["welcome"], reply_markup=get_menu(lang), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_lang"], TEXTS["ru"]["btn_lang"], TEXTS["en"]["btn_lang"]]))
async def ask_lang(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=lang_keyboard)


@dp.callback_query(F.data.startswith("lang_"))
async def set_lang_cb(callback: types.CallbackQuery):
    uid = callback.from_user.id
    lang = callback.data.split("_")[1]
    db.set_language(uid, lang)
    u = db.get_user(uid)
    t = TEXTS[lang]
    await callback.message.delete()

    if not u["phone"]:
        await callback.message.answer(t["ask_phone"], reply_markup=get_phone_kb(lang), parse_mode="Markdown")
    else:
        await callback.message.answer(t["welcome"], reply_markup=get_menu(lang), parse_mode="Markdown")


@dp.message(F.contact)
async def handle_contact(message: types.Message):
    uid = message.from_user.id
    phone = message.contact.phone_number
    db.set_phone(uid, phone)
    t, lang = t_user(uid)
    await message.answer(f"{t['reg_done']} (`{phone}`)\n\n{t['welcome']}", reply_markup=get_menu(lang), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_vip"], TEXTS["ru"]["btn_vip"], TEXTS["en"]["btn_vip"]]))
async def show_vip(message: types.Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    db.register_user(uid, message.from_user.full_name, message.from_user.username)
    u = db.get_user(uid)
    t, _ = t_user(uid)
    status = "💎 VIP (Cheksiz)" if (u["is_vip"] == 1 or uid == ADMIN_ID) else f"🆓 Bepul ({u['daily_count']}/5)"
    phone_str = u["phone"] if u["phone"] else "Kiritilmagan"
    vip_text = t["vip_info"].format(uid=uid).replace("@admin_username", "Admin")
    text = f"👤 **Profil ID:** `{uid}`\n📞 **Telefon:** `{phone_str}`\n📊 **Tarif:** {status}\n\n" + vip_text
    await message.answer(text, parse_mode="Markdown")


@dp.message(Command("admin"))
async def admin_panel(message: types.Message, state: FSMContext):
    await state.clear()
    if message.from_user.id != ADMIN_ID:
        await message.answer(f"⛔ Siz admin emassiz. Sizning ID: `{message.from_user.id}`", parse_mode="Markdown")
        return
    st = db.get_stats()
    text = (
        f"👑 **GeoKadastr Pro — Admin Panel**\n\n"
        f"• Jami foydalanuvchilar: `{st['total_users']}`\n"
        f"• Bugun faol: `{st['active_today']}`\n"
        f"• VIP mijozlar: `{st['vip_users']}`\n"
        f"• Jami bajarilgan amallar: `{st['total_reqs']}`\n\n"
        f"🛠 **Admin buyruqlari:**\n"
        f"• `/vip ID` — foydalanuvchiga VIP yoqish\n"
        f"• `/unvip ID` — VIP ni o'chirish\n"
        f"• `/broadcast` — hammaga xabar yuborish"
    )
    await message.answer(text, parse_mode="Markdown")


@dp.message(Command("vip"))
async def cmd_give_vip(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[1].isdigit():
        target_id = int(parts[1])
        db.set_vip(target_id, 1)
        await message.answer(f"✅ `{target_id}` foydalanuvchiga **VIP** yoqildi!", parse_mode="Markdown")
        try:
            await bot.send_message(target_id, "🎉 Tabriklaymiz! Sizning **VIP** obunangiz faollashtirildi!", parse_mode="Markdown")
        except Exception:
            pass


@dp.message(Command("unvip"))
async def cmd_remove_vip(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) == 2 and parts[1].isdigit():
        db.set_vip(int(parts[1]), 0)
        await message.answer(f"❌ `{parts[1]}` dan VIP olib tashlandi.", parse_mode="Markdown")


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await state.set_state(GeoStates.waiting_broadcast)
    await message.answer("📢 Barcha foydalanuvchilarga yuboriladigan xabarni yozing:")


@dp.message(GeoStates.waiting_broadcast)
async def process_broadcast(message: types.Message, state: FSMContext):
    users = db.get_all_user_ids()
    sent = 0
    for uid in users:
        try:
            await message.copy_to(uid)
            sent += 1
        except Exception:
            pass
    await message.answer(f"✅ Xabar `{sent}/{len(users)}` ta foydalanuvchiga yetkazildi.", parse_mode="Markdown")
    await state.clear()


@dp.message(F.text.in_([TEXTS["uz"]["btn_buf"], TEXTS["ru"]["btn_buf"], TEXTS["en"]["btn_buf"]]))
async def ask_buffer(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_buffer_input)
    await message.answer(t["ask_buf"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_addr"], TEXTS["ru"]["btn_addr"], TEXTS["en"]["btn_addr"]]))
async def ask_address(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_address_search)
    await message.answer(t["ask_addr"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_conv"], TEXTS["ru"]["btn_conv"], TEXTS["en"]["btn_conv"]]))
async def ask_convert(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_coord_convert)
    await message.answer(t["ask_conv"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_rev"], TEXTS["ru"]["btn_rev"], TEXTS["en"]["btn_rev"]]))
async def ask_reverse(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_reverse_coord)
    await message.answer(t["ask_rev"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_dist"], TEXTS["ru"]["btn_dist"], TEXTS["en"]["btn_dist"]]))
async def ask_two_points(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_two_points)
    await message.answer(t["ask_dist"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_poly"], TEXTS["ru"]["btn_poly"], TEXTS["en"]["btn_poly"]]))
async def ask_polygon(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await state.set_state(GeoStates.waiting_polygon_points)
    await message.answer(t["ask_poly"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["uz"]["btn_files"], TEXTS["ru"]["btn_files"], TEXTS["en"]["btn_files"]]))
async def ask_files(message: types.Message, state: FSMContext):
    await state.clear()
    t, _ = t_user(message.from_user.id)
    await message.answer(t["ask_files"], parse_mode="Markdown")


@dp.message(GeoStates.waiting_buffer_input)
async def process_buffer(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    uid = message.from_user.id
    gj_path, dxf_path = f"buffer_{uid}.geojson", f"buffer_{uid}.dxf"
    try:
        parts = [float(p.strip()) for p in message.text.split(",")]
        lat, lon, radius = parts[0], parts[1], parts[2]
        info = geo_utils.create_buffer_zone(lat, lon, radius, gj_path, dxf_path)
        caption = f"⭕ **Buffer ({radius} m):** `{info['area_sqm']:,.2f} m²` (`{info['area_ha']:,.4f} ga`) | `{info['utm_name']}`"
        await message.answer_document(types.FSInputFile(gj_path, filename=f"buffer_{int(radius)}m.geojson"), caption=caption, parse_mode="Markdown")
        await message.answer_document(types.FSInputFile(dxf_path, filename=f"buffer_{int(radius)}m.dxf"))
        await state.clear()
    except Exception:
        await message.answer("⚠️ Format: `38.8612, 65.7847, 100`", parse_mode="Markdown")
    finally:
        for p in (gj_path, dxf_path):
            if os.path.exists(p):
                os.remove(p)


@dp.message(GeoStates.waiting_address_search)
async def process_address(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    try:
        lat, lon, full_addr = geo_utils.geocode_text_address(message.text)
        res = geo_utils.convert_wgs_to_all(lat, lon)
        await message.answer(
            f"📍 _{full_addr}_\n🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n📐 **{res['utm_name']}:** X=`{res['utm_x']:.2f}`, Y=`{res['utm_y']:.2f}`",
            parse_mode="Markdown"
        )
        await message.answer_location(latitude=lat, longitude=lon)
        await state.clear()
    except Exception:
        await message.answer("⚠️ Topilmadi / Not found.")


@dp.message(GeoStates.waiting_coord_convert)
async def process_convert(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    try:
        lat, lon = geo_utils.parse_dms_or_dd(message.text)
        res = geo_utils.convert_wgs_to_all(lat, lon)
        extra = geo_utils.get_address_and_elevation(lat, lon)
        elev_str = f"`{extra['elevation_m']} m`" if extra['elevation_m'] is not None else "-"
        reply = (
            f"🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n"
            f"🧭 **DMS:** `{geo_utils.dd_to_dms(lat, True)} {geo_utils.dd_to_dms(lon, False)}`\n"
            f"⛰ **Elevation:** {elev_str}\n"
            f"📐 **{res['utm_name']}:** X=`{res['utm_x']:.2f}`, Y=`{res['utm_y']:.2f}`\n"
            f"🏛 **{res['sk42_name']}:** X=`{res['sk42_x']:.2f}`, Y=`{res['sk42_y']:.2f}`\n"
            f"🏠 _{extra['address']}_"
        )
        await message.answer(reply, parse_mode="Markdown")
        await state.clear()
    except Exception:
        await message.answer("⚠️ Format: `38.8612, 65.7847`", parse_mode="Markdown")


@dp.message(GeoStates.waiting_reverse_coord)
async def process_reverse(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    try:
        txt = message.text.lower().strip()
        system = "sk42" if txt.startswith("sk") else "utm"
        txt = txt.replace("sk42", "").replace("sk", "").strip()
        parts = [float(p.strip()) for p in txt.split(",") if p.strip()]
        zone = int(parts[2]) if len(parts) == 3 else 42
        lat, lon = geo_utils.convert_metric_to_wgs(parts[0], parts[1], system=system, zone=zone)
        await message.answer(f"📍 **GPS:** `{lat:.6f}, {lon:.6f}`", parse_mode="Markdown")
        await message.answer_location(latitude=lat, longitude=lon)
        await state.clear()
    except Exception:
        await message.answer("⚠️ Format: `741520.50, 4305120.20`", parse_mode="Markdown")


@dp.message(GeoStates.waiting_two_points)
async def process_two_points(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    try:
        lines = [l.strip() for l in message.text.strip().splitlines() if l.strip()]
        lat1, lon1 = geo_utils.parse_dms_or_dd(lines[0])
        lat2, lon2 = geo_utils.parse_dms_or_dd(lines[1])
        res = geo_utils.calc_distance_azimuth(lat1, lon1, lat2, lon2)
        await message.answer(
            f"📏 **Distance:** `{res['distance_m']:,.2f} m` (`{res['distance_km']:,.4f} km`)\n"
            f"🧭 **Azimuth:** `{res['forward_azimuth']:.2f}°` (Back: `{res['back_azimuth']:.2f}°`)",
            parse_mode="Markdown"
        )
        await state.clear()
    except Exception:
        await message.answer("⚠️ 2 qator nuqta yozing.")


@dp.message(GeoStates.waiting_polygon_points)
async def process_polygon(message: types.Message, state: FSMContext):
    if not await check_access(message):
        await state.clear()
        return
    uid = message.from_user.id
    dxf_path, docx_path = f"uchastka_{uid}.dxf", f"vedomost_{uid}.docx"
    try:
        lines = [l.strip() for l in message.text.strip().splitlines() if l.strip()]
        if len(lines) < 3:
            await message.answer("⚠️ Kamida 3 ta nuqta kerak.")
            return
        points = [geo_utils.parse_dms_or_dd(l) for l in lines]
        info = geo_utils.build_polygon_and_dxf(points, dxf_path)
        geo_utils.generate_word_vedomost(info["gdf"], docx_path)

        centroid = info["gdf"].geometry.centroid.iloc[0]
        sotix = info["area_sotix"]
        sat_img = geo_utils.render_satellite_map(centroid.y, centroid.x, polygon_coords=points)

        caption = (
            f"🛰 **Polygon Analysis:**\n"
            f"• Area: `{info['area_sqm']:,.2f} m²` (`{sotix:,.2f} sotix` | `{info['area_ha']:,.4f} ha`)\n"
            f"• Perimeter: `{info['perimeter_m']:,.2f} m`\n"
            f"• Centroid: `{centroid.y:.6f}, {centroid.x:.6f}`\n"
            f"• Lots (6 / 10 sotix): `{int(sotix // 6)}` / `{int(sotix // 10)}`"
        )
        await message.answer_photo(types.BufferedInputFile(sat_img.read(), filename="hybrid_poly.png"), caption=caption, parse_mode="Markdown")
        await message.answer_document(types.FSInputFile(dxf_path, filename="cad_drawing.dxf"))
        await message.answer_document(types.FSInputFile(docx_path, filename="coordinates_vedomost.docx"))
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ Error: {e}")
    finally:
        for p in (dxf_path, docx_path):
            if os.path.exists(p):
                os.remove(p)


@dp.message(F.document)
async def handle_documents(message: types.Message):
    if not await check_access(message):
        return
    uid = message.from_user.id
    t, _ = t_user(uid)
    fname = message.document.file_name
    lower = fname.lower()
    temp_dir = f"dir_{uid}"
    os.makedirs(temp_dir, exist_ok=True)
    in_path = os.path.join(temp_dir, fname)

    if lower.endswith(('.shx', '.dbf', '.prj', '.cpg')):
        file = await bot.get_file(message.document.file_id)
        await bot.download_file(file.file_path, in_path)
        await message.answer(f"📥 `{fname}` saqlandi. Qolgan fayllarni (asosiy `.shp` ni) yuboring.", parse_mode="Markdown")
        return

    wait_msg = await message.answer(t["wait"])
    file = await bot.get_file(message.document.file_id)
    await bot.download_file(file.file_path, in_path)

    try:
        if lower.endswith(('.xlsx', '.xls')):
            out_excel = f"converted_{uid}.xlsx"
            count = geo_utils.process_excel_batch(in_path, out_excel)
            await wait_msg.delete()
            await message.answer_document(types.FSInputFile(out_excel, filename=f"UTM_SK42_{fname}"), caption=f"✅ `{count}` points converted!", parse_mode="Markdown")
            if os.path.exists(out_excel):
                os.remove(out_excel)
            shutil.rmtree(temp_dir, ignore_errors=True)
            return

        if lower.endswith(('.zip', '.kml', '.gpx', '.geojson', '.json', '.shp')):
            if lower.endswith('.shp'):
                gdf = gpd.read_file(in_path)
            else:
                gdf = geo_utils.read_any_spatial_file(in_path, temp_dir)

            if gdf.crs is None:
                gdf.set_crs("EPSG:4326", inplace=True)
            else:
                gdf = gdf.to_crs("EPSG:4326")

            bounds = gdf.total_bounds
            center_lon = (bounds[0] + bounds[2]) / 2.0
            center_lat = (bounds[1] + bounds[3]) / 2.0
            zones = geo_utils.get_zones_by_lon(center_lon)
            gdf_utm = gdf.to_crs(zones["utm_epsg"])

            area_sqm = gdf_utm.geometry.area.sum()
            perim_m = gdf_utm.geometry.length.sum()

            await wait_msg.delete()
            await message.answer(
                f"📊 **{fname}:**\n"
                f"• Obyektlar: `{len(gdf)}` ta\n"
                f"• Maydon: `{area_sqm:,.2f} m²` (`{area_sqm/10000:,.4f} ga`)\n"
                f"• Perimetr / Uzunlik: `{perim_m:,.2f} m`\n"
                f"• Markaz: `{center_lat:.6f}, {center_lon:.6f}`",
                parse_mode="Markdown"
            )
            if gdf.geometry.iloc[0].geom_type in ('Polygon', 'MultiPolygon'):
                docx_path = f"vedomost_{uid}.docx"
                geo_utils.generate_word_vedomost(gdf, docx_path)
                await message.answer_document(types.FSInputFile(docx_path, filename="vedomost.docx"))
                if os.path.exists(docx_path):
                    os.remove(docx_path)
            shutil.rmtree(temp_dir, ignore_errors=True)
        else:
            await wait_msg.edit_text("⚠️ Unsupported format.")
            shutil.rmtree(temp_dir, ignore_errors=True)
    except Exception as e:
        await wait_msg.edit_text(f"❌ Error: {e}")
        shutil.rmtree(temp_dir, ignore_errors=True)


@dp.message(F.location)
async def handle_location(message: types.Message):
    db.register_user(message.from_user.id, message.from_user.full_name, message.from_user.username)
    if not await check_access(message):
        return
    t, _ = t_user(message.from_user.id)
    lat, lon = message.location.latitude, message.location.longitude
    wait = await message.answer(t["wait"])

    res = geo_utils.convert_wgs_to_all(lat, lon)
    extra = geo_utils.get_address_and_elevation(lat, lon)
    sat_img = geo_utils.render_satellite_map(lat, lon)
    elev_str = f"`{extra['elevation_m']} m`" if extra['elevation_m'] is not None else "-"

    caption = (
        f"🛰 **GeoKadastr Hybrid Analysis:**\n\n"
        f"🌐 **WGS84:** `{lat:.6f}, {lon:.6f}`\n"
        f"⛰ **Elevation:** {elev_str}\n"
        f"📐 **{res['utm_name']}:** X=`{res['utm_x']:.2f}`, Y=`{res['utm_y']:.2f}`\n"
        f"🏛 **{res['sk42_name']}:** X=`{res['sk42_x']:.2f}`, Y=`{res['sk42_y']:.2f}`\n"
        f"🏠 _{extra['address']}_"
    )
    await wait.delete()
    await message.answer_photo(types.BufferedInputFile(sat_img.read(), filename="hybrid.png"), caption=caption, parse_mode="Markdown")


from aiohttp import web


async def health_check(request):
    return web.Response(text="GeoKadastr Pro 24/7 ishlamoqda!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


from aiohttp import web

async def handle_ping(request):
    return web.Response(text="GeoKadastr Bot 24/7 ishlamoqda!")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

async def main():
    await start_web_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
