import asyncio
import io
import os
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from aiogram import Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)

import assistant_service
import database
import geo_utils as geo
from bot_menu import GROUPS, LABELS, LANGS, menu, name, prompt, tr
from config import (
    ADMIN_IDS,
    BOT_TOKEN,
    FREE_DAILY_LIMIT,
    GAME_APP_URL,
    RENDER_EXTERNAL_URL,
)
from exchange import MAX_BYTES, export, read_vector
from parcel_report import report
from survey import check, metric, parcel, split_frame

dp = Dispatcher(events_isolation=SimpleEventIsolation())
workers = asyncio.Semaphore(3)


def calculate(kind, text, lang="uz"):
    if not text:
        raise ValueError
    if kind == "waiting_coord_convert":
        r = geo.convert_wgs_to_all(*geo.parse_dms_or_dd(text))
        return (
            f"{r['utm_name']} E={r['utm_x']:.3f}, N={r['utm_y']:.3f} m\n{r['sk42_name']} X={r['sk42_x']:.3f}, Y={r['sk42_y']:.3f} m",
            [],
        )
    if kind == "waiting_reverse_coord":
        system, x, y, z = text.replace(",", " ").split()
        lat, lon = geo.convert_metric_to_wgs(float(x), float(y), system, int(z))
        return f"WGS84: {lat:.7f}, {lon:.7f}", []
    if kind == "waiting_two_points":
        a, b = [geo.parse_dms_or_dd(v) for v in text.splitlines()]
        r = geo.calc_distance_azimuth(*a, *b)
        return (
            f"{tr(lang, 'distance')}: {r['distance_m']:.3f} m. {tr(lang, 'azimuth')}: {r['forward_azimuth']:.4f}°. {tr(lang, 'backaz')}: {r['back_azimuth']:.4f}°",
            [],
        )
    if kind == "waiting_address_search":
        lat, lon, address = geo.geocode_text_address(text)
        return f"{address}\nWGS84: {lat:.7f}, {lon:.7f} (© OpenStreetMap)", []
    with TemporaryDirectory() as folder:
        dxf = Path(folder) / "parcel.dxf"
        if kind == "waiting_polygon_points":
            pts = [geo.parse_dms_or_dd(v) for v in text.splitlines() if v.strip()]
            if len(pts) < 3:
                raise ValueError
            metric(parcel(text))
            r = geo.build_polygon_and_dxf(pts, str(dxf))
            extra = Path(folder) / "points.docx"
            geo.generate_word_vedomost(r["gdf"], str(extra))
            desc = f"{tr(lang, 'perimeter')}: {r['perimeter_m']:.2f} m"
        elif kind == "waiting_buffer_input":
            lat, lon, radius = map(float, text.replace(",", " ").split())
            if not 0 < radius <= 100000:
                raise ValueError
            extra = Path(folder) / "buffer.geojson"
            r = geo.create_buffer_zone(lat, lon, radius, str(extra), str(dxf))
            desc = f"r: {radius} m"
        else:
            raise ValueError
        return (
            f"{r['utm_name']} · {r['area_sqm']:.2f} m² · {r['area_ha']:.4f} ga. {desc}",
            [(p.name, p.read_bytes()) for p in (dxf, extra)],
        )


def process(key, text, lang, filename=None, data=None):
    if key not in GROUPS["files"] + ["topology", "gnss", "split", "pdf"]:
        if filename:
            raise ValueError("text required")
        return calculate("waiting_" + key, text, lang)
    epsg = None
    if filename and filename.lower().endswith(".dxf"):
        match = re.search(r"\bEPSG:\s*(\d+)\b", text, re.I)
        if not match:
            raise ValueError("EPSG")
        epsg = int(match.group(1))
        text = (text[: match.start()] + text[match.end() :]).strip()
    if key == "split":
        header, _, text = text.partition("\n")
        count, axis = header.upper().split()
        count = int(count)
    if key == "gnss" and not (filename or "").lower().endswith(".csv"):
        raise ValueError("csv")
    if filename:
        frame = read_vector(filename, data, epsg)
    elif key in ("topology", "split", "pdf"):
        frame = parcel(text)
    else:
        raise ValueError("file")
    summary = f"{tr(lang, 'count')}: {len(frame)}"
    if key in GROUPS["files"]:
        return summary, [export(frame, key)]
    utm = metric(frame)
    summary += f" · EPSG:{utm.crs.to_epsg()}"
    if key == "topology":
        count, raw = check(utm)
        return summary + f"\n{tr(lang, 'issues')}: {count}", [("topology.csv", raw)]
    if key == "pdf":
        return summary + f" · {utm.area.sum():.2f} m²", [
            ("parcel.pdf", report(utm, lang))
        ]
    if key == "split":
        if (
            len(utm) != 1
            or utm.geometry.iloc[0].geom_type != "Polygon"
            or len(utm.geometry.iloc[0].exterior.coords) > 2001
        ):
            raise ValueError("size")
        result = split_frame(utm, count, axis)
        note = (
            tr(lang, "multipart") if (result.geom_type == "MultiPolygon").any() else ""
        )
        return (
            f"EPSG:{utm.crs.to_epsg()} · {count} × {utm.area.sum() / count:.4f} m²\n{note}",
            [export(result, "geojson"), export(result, "dxf")],
        )
    table = utm.drop(columns="geometry").copy()
    table["E_m"] = utm.geometry.x.round(3)
    table["N_m"] = utm.geometry.y.round(3)
    table["EPSG"] = utm.crs.to_epsg()
    return summary, [
        ("survey.csv", table.to_csv(index=False).encode("utf-8-sig")),
        export(utm, "dxf"),
        export(frame, "geojson"),
    ]


def profile(user):
    database.register_user(user.id, user.full_name, user.username)
    return database.get_user(user.id)


@dp.message(F.chat.type == "private")
async def handle(message: types.Message, state: FSMContext):
    user = await asyncio.to_thread(profile, message.from_user)
    lang = user["lang"] if user["lang"] in LANGS else "uz"
    text = (message.text or "").strip()
    saved = await state.get_data()
    command, _, payload = text.partition(" ")
    challenge = (
        payload[3:]
        if command.split("@")[0] == "/start"
        and re.fullmatch(r"gp_[A-Za-z0-9_-]{16}", payload)
        else ""
    )
    action = (
        {
            "start": "game" if challenge or payload == "gp" else "home",
            "cancel": "home",
            "menu": "home",
            "ask": "ai",
            "game": "game",
            "poyga": "game",
            "lang": "language",
            "admin": "admin",
            "broadcast": "broadcast",
        }.get(command[1:].split("@")[0])
        if text.startswith("/")
        else None
    )
    action = action or next((k for k in LABELS if name(lang, k) == text), None)
    if message.location:
        await state.clear()
        return await message.answer(
            f"WGS84: {message.location.latitude:.7f}, {message.location.longitude:.7f}",
            reply_markup=menu(lang, "survey"),
        )
    if action == "location":
        await state.clear()
        return await message.answer(
            name(lang, "location"), reply_markup=menu(lang, "survey")
        )
    if action:
        await state.clear()
        if action in LANGS:
            lang = action
            await asyncio.to_thread(database.set_language, user["user_id"], lang)
            action = "home"
        if action == "back":
            action = saved.get("group", "home")
        if action in GROUPS:
            return await message.answer(
                "GeoKadastr  ·  " + tr(lang, action), reply_markup=menu(lang, action)
            )
        if action == "account":
            today = (
                user["daily_count"]
                if user["last_date"] == date.today().isoformat()
                else 0
            )
            limit = "VIP" if user["is_vip"] else FREE_DAILY_LIMIT
            return await message.answer(
                f"ID: {user['user_id']}\n{tr(lang, 'quota')}: {today} / {limit}",
                reply_markup=menu(lang),
            )
        if action in ("admin", "broadcast"):
            if user["user_id"] not in ADMIN_IDS or action == "broadcast":
                return await message.answer(tr(lang, "off"))
            stats = await asyncio.to_thread(database.get_stats)
            return await message.answer(
                "\n".join(f"{k}: {v}" for k, v in stats.items())
            )
        if action == "game":
            if not GAME_APP_URL.startswith("https://"):
                return await message.answer(tr(lang, "off"))
            url = urlsplit(GAME_APP_URL)
            params = dict(parse_qsl(url.query))
            params.pop("duel", None)
            if challenge:
                params["duel"] = challenge
            try:
                username = (await message.bot.me()).username
                if username:
                    params["bot"] = username
            except TelegramAPIError:
                pass  # Solo play remains available while getMe is unavailable.
            params["v"] = "gp1"
            button = InlineKeyboardButton(
                text=tr(lang, "open"),
                web_app=WebAppInfo(
                    url=urlunsplit(url._replace(query=urlencode(params)))
                ),
            )
            return await message.answer(
                name(lang, "game"),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
            )
        group = next((k for k, values in GROUPS.items() if action in values), "home")
        if action == "ai":
            settings = assistant_service.settings()
            if not settings:
                return await message.answer(tr(lang, "off"))
            hint = tr(lang, "ai").format(provider=settings[0])
        else:
            hint = prompt(lang, action)
        await state.set_state("input")
        await state.set_data({"key": action, "group": group})
        return await message.answer(
            name(lang, action) + "\n" + hint, reply_markup=menu(lang, "input")
        )
    key = saved.get("key")
    if not key or text.startswith("/"):
        await state.clear()
        return await message.answer(tr(lang, "home"), reply_markup=menu(lang))
    group = saved["group"]
    try:
        async with workers:
            if key == "ai":
                if not text:
                    raise ValueError
                settings = assistant_service.settings()
                if not settings:
                    return await message.answer(tr(lang, "off"))
                ok, _ = await asyncio.to_thread(
                    database.check_and_increment_limit,
                    user["user_id"],
                    FREE_DAILY_LIMIT,
                )
                if not ok:
                    return await message.answer(tr(lang, "limit"))
                result = await asyncio.wait_for(
                    assistant_service.answer(text, lang, settings), timeout=30
                )
                files = []
            else:
                filename = data = None
                if message.document:
                    doc = message.document
                    if (
                        not doc.file_name
                        or not doc.file_size
                        or doc.file_size > MAX_BYTES
                    ):
                        raise ValueError
                    filename = doc.file_name
                    stream = io.BytesIO()
                    await message.bot.download(doc, destination=stream, timeout=25)
                    data = stream.getvalue()
                    text = (message.caption or "").strip()
                result, files = await asyncio.to_thread(
                    process, key, text, lang, filename, data
                )
                if any(len(raw) > 20 * 1024 * 1024 for _, raw in files):
                    raise ValueError
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        if key == "ai":
            return await message.answer(tr(lang, "failed"))
        return await message.answer(tr(lang, "error") + "\n" + prompt(lang, key))
    except Exception:
        return await message.answer(tr(lang, "failed"))
    await state.clear()
    for i in range(0, len(result), 3500):
        await message.answer(result[i : i + 3500], reply_markup=menu(lang, group))
    for filename, raw in files:
        await message.answer_document(BufferedInputFile(raw, filename=filename))


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi")
    bot = Bot(token=BOT_TOKEN)
    if RENDER_EXTERNAL_URL:
        import uvicorn

        from render_service import create_app

        if os.getenv("IS_PULL_REQUEST") == "true":
            raise RuntimeError("Preview muhitida Telegram webhook yoqilmaydi")
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(bot, dp, RENDER_EXTERNAL_URL),
                host="0.0.0.0",
                port=int(os.getenv("PORT", "10000")),
                lifespan="on",
            )
        )
        await server.serve()
        if not server.started:
            raise SystemExit(1)
        return
    database.init_db()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
