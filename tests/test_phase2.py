import asyncio
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock
import json
import pytest
import httpx
import geopandas as gpd
import shapely as sh
from pypdf import PdfReader
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.base import StorageKey
import database
from geokadastr_bot import process, handle
from exchange import read_vector, export
from survey import parts, parcel, metric, check
from parcel_report import report
from bot_menu import menu, name, prompt, LANGS, GROUPS
import assistant_service

square = "41.31,69.24\n41.31,69.241\n41.311,69.241\n41.311,69.24"


@pytest.mark.parametrize("axis", ["E", "N"])
@pytest.mark.parametrize("n", [2, 7, 50])
def test_concave(axis, n):
    poly = sh.Polygon(
        [(0, 0), (60, 0), (60, 60), (40, 60), (40, 20), (20, 20), (20, 60), (0, 60)]
    )
    sections = parts(poly, n, axis)
    assert len(sections) == n
    assert max(abs(s.area - poly.area / n) for s in sections) < 1e-5
    assert sh.union_all(sections).symmetric_difference(poly).area < 1e-6


def test_split_utm():
    _, files = process("split", "3 E\n" + square, "uz")
    split = metric(read_vector(*files[0]))
    assert split.area.max() - split.area.min() < 0.001
    assert len(split) == 3
    assert len(read_vector(*files[1], 32642)) == 3


def test_self_intersection_and_overlap():
    a = sh.box(0, 0, 10, 10)
    b = sh.box(5, 0, 15, 10)
    c = sh.Polygon([(0, 0), (1, 1), (1, 0), (0, 1)])
    n, result = check(gpd.GeoDataFrame(geometry=[a, b, a, c], crs=32642))
    assert n == 4
    assert b"overlap" in result and b"duplicate" in result and b"invalid" in result


@pytest.mark.parametrize("fmt", ["dxf", "kml", "kmz", "shp", "geojson", "csv"])
def test_convert(fmt):
    sample = parcel(square)
    sample["name"] = "Qarshi"
    sample["code"] = 727
    filename, raw = export(sample, fmt)
    if fmt == "csv":
        assert b"WKT_EPSG4326" in raw
        return
    loaded = read_vector(filename, raw, 32642)
    assert loaded.geometry.iloc[0].hausdorff_distance(sample.geometry.iloc[0]) < 1e-8
    if fmt in ("geojson", "shp"):
        assert loaded.code.iloc[0] == 727


@pytest.mark.parametrize(
    "content",
    [
        b"id,lat,lon,h\na,41,69,20\nb,41.1,69.1,\n",
        b"id;e;n;zone;h\na;500000;4538757;42;20\nb;500200;4538757;42;20",
    ],
)
def test_gnss(content):
    _, files = process("gnss", "", "uz", "field.csv", content)
    assert b"32642" in files[0][1] and len(json.loads(files[2][1])["features"]) == 2


def test_report():
    _, files = process("pdf", square, "en")
    pdf = PdfReader(BytesIO(files[0][1]))
    assert len(pdf.pages) == 2 and "EPSG:32642" in pdf.pages[0].extract_text()
    assert "P4" in pdf.pages[1].extract_text()
    frame = gpd.GeoDataFrame(geometry=[sh.Point(500000, 4500000).buffer(40)], crs=32642)
    assert len(PdfReader(BytesIO(report(frame))).pages) == 4


@pytest.mark.parametrize("lang", LANGS)
def test_menus(lang):
    for group, keys in GROUPS.items():
        assert menu(lang, group).keyboard
        if group in ("survey", "land", "files"):
            for key in keys:
                assert prompt(lang, key)


def test_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    database.init_db()

    async def run():
        state = FSMContext(
            storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=1, user_id=1)
        )
        msg = SimpleNamespace(
            text="",
            location=None,
            document=None,
            from_user=SimpleNamespace(id=1, full_name="Guest", username="tester"),
            answer=AsyncMock(),
            answer_document=AsyncMock(),
        )
        for text in [
            "/start",
            "/lang",
            "Русский",
            name("ru", "land"),
            name("ru", "split"),
            "3 N\n" + square,
        ]:
            msg.text = text
            await handle(msg, state)
        assert database.get_user(1)["lang"] == "ru"
        assert msg.answer_document.await_count == 2
        assert await state.get_state() is None

    asyncio.run(run())


@pytest.mark.parametrize(
    "provider,response",
    [
        ("anthropic", {"content": [{"text": "OK"}]}),
        ("gemini", {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}),
        ("openai", {"choices": [{"message": {"content": "OK"}}]}),
    ],
)
def test_provider(provider, response):
    def respond(request):
        assert b"Uzbek" in request.content and b"example" in request.content
        return httpx.Response(200, json=response)

    assert (
        asyncio.run(
            assistant_service.answer(
                "example",
                "uz",
                (provider, "fake", "model"),
                httpx.MockTransport(respond),
            )
        )
        == "OK"
    )


@pytest.mark.parametrize(
    "name,raw",
    [
        ("bad.csv", b"id,lat,lon\nA,41,69\nA,42,69"),
        ("bad.csv", b"id,lat,lon\nB,nan,69"),
        ("bad.dxf", b"no-crs"),
        ("bad.geojson", b'{"type":"Point","coordinates":[200,91]}'),
    ],
)
def test_bad_input(name, raw):
    with pytest.raises(ValueError):
        read_vector(name, raw)


def test_pdf_language():
    from parcel_report import FONT_PAIR

    for lang, term in [
        ("uz", "MAYDON"),
        ("ru", "ПЛОЩАДЬ" if FONT_PAIR[0] != "Helvetica" else "AREA"),
        ("en", "AREA"),
    ]:
        _, files = process("pdf", square, lang)
        assert term in PdfReader(BytesIO(files[0][1])).pages[0].extract_text()


def test_enclosed_gap():
    frame = gpd.GeoDataFrame(
        geometry=[
            sh.box(0, 0, 10, 3),
            sh.box(0, 7, 10, 10),
            sh.box(0, 3, 3, 7),
            sh.box(7, 3, 10, 7),
        ],
        crs=32642,
    )
    count, raw = check(frame)
    assert count == 1 and b"enclosed_gap,,16.0" in raw
