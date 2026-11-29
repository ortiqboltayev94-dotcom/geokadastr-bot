import asyncio
import json
import logging
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    FSInputFile,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

logging.basicConfig(level=logging.INFO)

BASE_DIR = Path(__file__).resolve().parent
DEVELOPER_NAME = "Ortiq Boltayev (GIS_OLAMI)"
BOT_TOKEN = os.getenv("9290322468:AAErFsd1UmnkBxBCYLQgYfZfBIzQ2Q47CFI", "").strip()
OPENAI_API_KEY = os.getenv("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", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
MINI_APP_URL = os.getenv("MINI_APP_URL", "https://geokadastr-miniapp.vercel.app/").strip()
DB_PATH = os.getenv("BOT_DB_PATH", str(BASE_DIR / "geokadastr_bot.db")).strip()


def _resolve_boundaries_path() -> Path:
    env_path = os.getenv("UZ_BOUNDARIES_PATH", "").strip()
    if env_path:
        p = Path(env_path)
        return p if p.is_absolute() else (BASE_DIR / p)
    for candidate in (
        BASE_DIR / "data" / "uz_admin_boundaries.geojson",
        Path("data/uz_admin_boundaries.geojson"),
        BASE_DIR / "uz_admin_boundaries.geojson",
    ):
        if candidate.exists():
            return candidate
    return BASE_DIR / "data" / "uz_admin_boundaries.geojson"


BOUNDARIES_PATH = _resolve_boundaries_path()

router = Router()

_ADMIN_FEATURES: list[dict] = []


def _point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[(i + 1) % n][0]), float(ring[(i + 1) % n][1])
        if (y1 > lat) != (y2 > lat):
            x_intersect = x1 + (lat - y1) * (x2 - x1) / ((y2 - y1) or 1e-12)
            if lon < x_intersect:
                inside = not inside
    return inside


def _point_in_polygon_coords(lon: float, lat: float, poly_coords: list) -> bool:
    if not poly_coords:
        return False
    if not _point_in_ring(lon, lat, poly_coords[0]):
        return False
    for hole in poly_coords[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def _load_admin_boundaries() -> list[dict]:
    global _ADMIN_FEATURES
    if _ADMIN_FEATURES:
        return _ADMIN_FEATURES
    path = _resolve_boundaries_path()
    if not path.exists():
        logging.warning("Chegaralar fayli topilmadi: %s", path)
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        feats = data.get("features") if isinstance(data, dict) else []
        if isinstance(feats, list):
            _ADMIN_FEATURES = feats
            logging.info("Chegaralar yuklandi: %d ta obyekt (%s)", len(_ADMIN_FEATURES), path)
    except Exception as exc:
        logging.warning("uz_admin_boundaries.geojson o‘qilmadi: %s", exc)
        _ADMIN_FEATURES = []
    return _ADMIN_FEATURES


def detect_region_for_geojson(geojson_obj: dict) -> str:
    try:
        feats = geojson_obj.get("features") or []
        if not feats:
            return "Hudud aniqlanmadi"
        geom = feats[0].get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates")

        if gtype == "Polygon" and coords:
            ring = coords[0]
        elif gtype == "MultiPolygon" and coords:
            ring = coords[0][0]
        else:
            return "Hudud aniqlanmadi"

        lons = [float(c[0]) for c in ring]
        lats = [float(c[1]) for c in ring]
        lon_c = sum(lons) / len(lons)
        lat_c = sum(lats) / len(lats)

        matches: list[str] = []
        for feat in _load_admin_boundaries():
            f_geom = feat.get("geometry") or {}
            f_type = f_geom.get("type")
            f_coords = f_geom.get("coordinates") or []
            props = feat.get("properties") or {}
            label = (
                props.get("name:uz")
                or props.get("name_uz")
                or props.get("ADM1_EN")
                or props.get("shapeName")
                or props.get("name")
            )
            matched = False
            if f_type == "Polygon":
                matched = _point_in_polygon_coords(lon_c, lat_c, f_coords)
            elif f_type == "MultiPolygon":
                matched = any(_point_in_polygon_coords(lon_c, lat_c, p) for p in f_coords)
            if matched and label and str(label) not in matches:
                matches.append(str(label))

        if matches:
            return " · ".join(matches[:2])

        if 38.0 <= lat_c <= 40.2 and 65.0 <= lon_c <= 68.0:
            return "Qashqadaryo viloyati"
        if 40.8 <= lat_c <= 41.6 and 68.8 <= lon_c <= 70.2:
            return "Toshkent viloyati / Toshkent shahri"
        return f"Markaz: {lat_c:.5f}, {lon_c:.5f}"
    except Exception:
        return "Hudud aniqlanmadi"


def ask_openai_gis(
    question: str,
    land_category: str,
    era: str,
    centroid: dict | None,
    points: list,
) -> str:
    if not OPENAI_API_KEY:
        return (
            "OPENAI_API_KEY sozlanmagan. Render Environment bo‘limiga OPENAI_API_KEY "
            "qo‘shilsa, AI kadastr va yer fondi tahlili avtomatik ishlaydi."
        )

    context_text = (
        f"Savol: {question}\n"
        f"Yer toifasi: {land_category}\n"
        f"Sun'iy yo'ldosh davri: {era}\n"
        f"Nuqtalar soni: {len(points)}\n"
        f"Markaz koordinatasi: {centroid}\n"
        f"Ma'lumotnoma: O'zbekiston yer fondi jami 44 892,1 ming ga (8 toifa), "
        f"sug'oriladigan yerlar ~9,8% (~4,4 mln ga), UZKAD raqamlashtirish ~95% (42,6 mln ga)."
    )

    body = json.dumps(
        {
            "model": OPENAI_MODEL,
            "temperature": 0.3,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Siz GeoKadastr Pro tizimining geodeziya, kartografiya va yer kadastri bo‘yicha "
                        "AI yordamchisisiz. Javobni qisqa, aniq, amaliy va o‘zbek tilida bering."
                    ),
                },
                {"role": "user", "content": context_text},
            ],
        }
    ).encode("utf-8")

    req = Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {OPENAI_API_KEY}",
        },
    )

    try:
        with urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if choices:
            content = ((choices[0].get("message") or {}).get("content") or "").strip()
            if content:
                return content
        return "AI javob qaytarmadi."
    except HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="ignore")[:240]
        except Exception:
            pass
        logging.warning("OpenAI HTTPError %s: %s", exc.code, err_body)
        return f"OpenAI API xatosi (HTTP {exc.code}). API kalit va limitni tekshiring."
    except (URLError, TimeoutError) as exc:
        logging.warning("OpenAI tarmoq xatosi: %s", exc)
        return "OpenAI serveriga ulanishda vaqt tugadi yoki tarmoq xatosi yuz berdi."
    except Exception as exc:
        logging.exception("OpenAI kutilmagan xato: %s", exc)
        return "AI tahlilini bajarishda kutilmagan xatolik yuz berdi."


def init_db() -> None:
    db_file = Path(DB_PATH)
    if db_file.parent and str(db_file.parent) not in ("", "."):
        db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_parcels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_user_id INTEGER NOT NULL,
                username TEXT,
                object_name TEXT,
                cadastre_number TEXT,
                land_category TEXT,
                region_name TEXT,
                area_m2 REAL,
                area_sotix REAL,
                perimeter_m REAL,
                era TEXT,
                geojson_json TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def save_parcel_to_account(
    telegram_user_id: int,
    username: str,
    object_name: str,
    cadastre_number: str,
    land_category: str,
    region_name: str,
    area_m2: float,
    area_sotix: float,
    perimeter_m: float,
    era: str,
    geojson_obj: dict,
) -> int:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(
            """
            INSERT INTO user_parcels (
                telegram_user_id, username, object_name, cadastre_number,
                land_category, region_name, area_m2, area_sotix,
                perimeter_m, era, geojson_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                telegram_user_id,
                username or "",
                object_name,
                cadastre_number,
                land_category,
                region_name,
                area_m2,
                area_sotix,
                perimeter_m,
                era,
                json.dumps(geojson_obj, ensure_ascii=False),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_user_parcels(telegram_user_id: int, limit: int = 10) -> list[tuple]:
    init_db()
    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(
            """
            SELECT id, object_name, cadastre_number, land_category, region_name, area_sotix, created_at
            FROM user_parcels
            WHERE telegram_user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (telegram_user_id, limit),
        )
        return cur.fetchall()
    finally:
        conn.close()


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🗺 GeoKadastr Pro", web_app=WebAppInfo(url=MINI_APP_URL))],
            [KeyboardButton(text="📁 Hisobimdagi uchastkalar")],
        ],
        resize_keyboard=True,
    )


@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "👋 <b>GeoKadastr Pro</b> botiga xush kelibsiz!\n\n"
        "• Pastdagi <b>GeoKadastr Pro</b> tugmasi orqali xarita, 2014–2026 arxiv va 8 yer toifasi analitikasini oching.\n"
        "• Eksport qilingan uchastkalar Telegram hisobingizga (bazaga) avtomatik saqlanadi.\n"
        f"👨‍💻 <b>Dasturchi:</b> {DEVELOPER_NAME}",
        reply_markup=main_keyboard(),
    )


@router.message(Command("my"))
@router.message(F.text == "📁 Hisobimdagi uchastkalar")
async def cmd_my_parcels(message: Message):
    rows = get_user_parcels(message.from_user.id, limit=10)
    if not rows:
        await message.answer(
            "📭 Sizning Telegram hisobingizda hali saqlangan uchastkalar yo‘q.",
            reply_markup=main_keyboard(),
        )
        return

    blocks = ["📁 <b>Hisobingizdagi so‘nggi uchastkalar:</b>\n"]
    for idx, (pid, name, cad, cat, region, sotix, dt) in enumerate(rows, start=1):
        blocks.append(
            f"{idx}. <b>{name}</b> (#{pid}) — <b>{sotix} sotix</b>\n"
            f"   📍 {region} | 🏷 {cat}\n"
            f"   🔖 Kadastr: <code>{cad or '—'}</code> · 🕒 {dt}"
        )
    await message.answer("\n\n".join(blocks), reply_markup=main_keyboard())


@router.message(F.web_app_data)
async def handle_web_app_data(message: Message):
    try:
        payload = json.loads(message.web_app_data.data)
    except Exception:
        await message.answer("⚠️ Mini App ma’lumotini o‘qishda xatolik yuz berdi.", reply_markup=main_keyboard())
        return

    action = payload.get("action")
    dev = payload.get("developer") or DEVELOPER_NAME

    if action == "export_vector":
        requested_fmt = (payload.get("format") or "geojson").lower()
        obj_name = (payload.get("object_name") or "GeoKadastr_Pro_Uchastka").strip()
        safe_name = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in obj_name) or "uchastka"
        cad_num = (payload.get("cadastre_number") or "").strip()
        land_cat = payload.get("land_category") or "Ko‘rsatilmagan"
        era = payload.get("era") or "2026 · Joriy"
        metrics = payload.get("metrics") or {}
        geojson_obj = payload.get("geojson") or {}

        region_name = detect_region_for_geojson(geojson_obj) if geojson_obj else "Aniqlanmadi"
        area_m2 = float(metrics.get("area_m2") or 0.0)
        area_sotix = float(metrics.get("area_sotix") or (area_m2 / 100.0))
        perimeter_m = float(metrics.get("perimeter_m") or 0.0)

        record_id = save_parcel_to_account(
            telegram_user_id=message.from_user.id,
            username=message.from_user.username or "",
            object_name=obj_name,
            cadastre_number=cad_num,
            land_category=land_cat,
            region_name=region_name,
            area_m2=area_m2,
            area_sotix=area_sotix,
            perimeter_m=perimeter_m,
            era=era,
            geojson_obj=geojson_obj,
        )

        format_note = ""
        if requested_fmt == "shp":
            format_note = "\nℹ️ <i>Eslatma: SHP o‘rniga QGIS/ArcGIS’da ochiladigan GeoJSON fayl yuborildi.</i>"

        await message.answer(
            f"✅ <b>Hisobingizga qo‘shildi (#{record_id})</b>\n"
            f"📌 <b>Obyekt:</b> {obj_name}\n"
            f"📍 <b>Hudud:</b> {region_name}\n"
            f"🏷 <b>Yer toifasi:</b> {land_cat}\n"
            f"🔖 <b>Kadastr №:</b> {cad_num or 'Ko‘rsatilmagan'}\n"
            f"📐 <b>Maydon:</b> {area_m2} m² ({area_sotix} sotix)\n"
            f"📏 <b>Perimetr:</b> {perimeter_m} m\n"
            f"🕒 <b>Davr:</b> {era}{format_note}\n"
            f"👨‍💻 <b>Dasturchi:</b> {dev}",
            reply_markup=main_keyboard(),
        )

        if geojson_obj:
            ext = "kml" if requested_fmt == "kml" else "geojson"
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=f".{ext}", prefix=f"{safe_name}_", delete=False, encoding="utf-8"
            ) as tmp:
                if ext == "geojson":
                    json.dump(geojson_obj, tmp, ensure_ascii=False, indent=2)
                else:
                    coords = geojson_obj["features"][0]["geometry"]["coordinates"][0]
                    coords_str = " ".join(f"{c[0]},{c[1]},0" for c in coords)
                    tmp.write(
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark>'
                        f"<name>{obj_name}</name>"
                        f"<description>Muallif: {dev} | Hudud: {region_name} | Yer toifasi: {land_cat}</description>"
                        "<Polygon><outerBoundaryIs><LinearRing><coordinates>"
                        f"{coords_str}"
                        "</coordinates></LinearRing></outerBoundaryIs></Polygon>"
                        "</Placemark></Document></kml>"
                    )
                tmp_path = tmp.name

            try:
                await message.answer_document(
                    FSInputFile(tmp_path),
                    caption=f"📄 {safe_name}.{ext} · #{record_id}",
                )
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

    elif action == "cadastre_lookup":
        cad_num = (payload.get("cadastre_number") or "").strip()
        parts = cad_num.split(":") if cad_num else []
        structure_info = (
            f"Kadastr raqami qismlari: <b>{len(parts)} ta blok</b> (<code>{cad_num}</code>)."
            if parts else "Kadastr raqami kiritilmagan."
        )
        await message.answer(
            f"🔍 <b>Kadastr ma’lumotnoma</b>\n"
            f"• {structure_info}\n"
            f"• Uchastka chegarasini xaritada chizib, yer toifasi va maydon bilan hisobga saqlashingiz mumkin.\n"
            f"👨‍💻 <b>Dasturchi:</b> {dev}",
            reply_markup=main_keyboard(),
        )

    elif action == "ai_gis_assistant":
        q = payload.get("question") or "Umumiy kadastr va yer toifasi tahlili"
        land_cat = payload.get("land_category") or "Ko‘rsatilmagan"
        era = payload.get("era") or "2026 · Joriy"
        pts = payload.get("points") or []
        centroid = payload.get("centroid")

        wait_msg = await message.answer("⏳ <b>OpenAI GIS tahlil tayyorlanmoqda...</b>")
        ai_reply = await asyncio.to_thread(
            ask_openai_gis, q, land_cat, era, centroid, pts
        )
        await wait_msg.edit_text(
            "🤖 <b>AI GIS Assistant (OpenAI)</b>\n"
            f"• <b>Savol:</b> {q}\n"
            f"• <b>Yer toifasi:</b> {land_cat}\n"
            f"• <b>Davr:</b> {era} · <b>Nuqtalar:</b> {len(pts)}\n\n"
            f"{ai_reply}\n\n"
            f"👨‍💻 <b>Dasturchi:</b> {dev}",
        )


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN muhit o‘zgaruvchisi (Environment Variable) kiritilmagan!")

    init_db()
    _load_admin_boundaries()
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
