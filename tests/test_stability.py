import gzip
import hmac
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from test_game_engine import drive

import config
import database
import geo_utils
import materials_db
from game_api import auth, db, main
from game_engine.race import COURSES
from safe_files import check_archive


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "game.db")
    monkeypatch.setattr(auth, "BOT_TOKEN", "test")
    main.buckets.clear()
    with TestClient(main.app) as client:
        yield client


def signed(uid=11, age=0):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": uid, "username": "test"}),
    }
    key = hmac.digest(b"WebAppData", b"test", "sha256")
    fields["hash"] = hmac.digest(
        key,
        ("auth_date=" + fields["auth_date"] + "\nuser=" + fields["user"]).encode(),
        "sha256",
    ).hex()
    return {"X-Telegram-Init-Data": urlencode(fields)}


def test_game_files(client):
    html = client.get("/game/app")
    assert html.status_code == 200 and "GeoPoyga" in html.text
    for path in main.ASSETS:
        assert client.get("/game/" + path).status_code == 200
    city = client.get("/game/tashkent.json").json()
    assert len(city["roads"]) > 5000
    region = client.get("/game/region.json").json()
    assert region["region"] == 2216724
    assert len(region["index"]) >= 200 and region["area"] > 600
    assert client.get("/game/tiles/missing").status_code == 404
    assert client.get("/game/tiles/0_-2").json()["buildings"]
    assert client.get("/game/case/today").status_code == 404
    assert client.post("/game/verdict", json={}).status_code == 405


def test_in_game_media(client):
    html = client.get("/game/app").text
    assert "uzbekistan360.uz" not in html.lower()
    assert 'id="file360"' in html
    for script in ("surface.js", "panorama.js"):
        assert "/game/" + script in html
        assert client.get("/game/" + script).status_code == 200
    for key in (*range(12), "wide"):
        asset = client.get(f"/game/ground-{key}.webp")
        assert asset.status_code == 200
        assert asset.headers["content-type"] == "image/webp"
        assert asset.content[:4] == b"RIFF" and asset.content[8:12] == b"WEBP"
        assert "max-age" in asset.headers["cache-control"]
    assert client.get("/game/ground-12.webp").status_code == 404


def test_map_bundle_integrity():
    region = main.REGION
    n = 0
    for key, (_, _, length) in region["index"].items():
        response = main.get_tile(key)
        assert len(response.body) == length
        assert response.headers["content-encoding"] == "gzip"
        tile = json.loads(gzip.decompress(response.body))
        assert tile.keys() == region["counts"].keys()
        a, b = map(int, key.split("_"))
        for feature in tile["buildings"]:
            h, source, x, z = feature[:4]
            assert 3 <= h <= 375 and source in (0, 1, 2)
            assert len(feature) >= 8 and len(feature) % 2 == 0
            # OSM ways are assigned before simplification. A corner on the
            # neighbouring tile may become the first point of the new ring.
            size = region["size"]
            if (x // size, z // size) != (a, b):
                xs, zs = feature[2::2], feature[3::2]
                assert min(xs) <= (a + 1) * size and max(xs) >= a * size
                assert min(zs) <= (b + 1) * size and max(zs) >= b * size
        n += len(tile["buildings"])
    assert n == region["counts"]["buildings"] and n > 280000


def test_auth(client):
    for headers in [
        {},
        signed(age=7200),
        {"X-Dev-User-Id": "1"},
        {"X-Telegram-Init-Data": "hash=invalid"},
    ]:
        assert (
            client.get("/game/api/board?course=0", headers=headers).status_code == 401
        )
        assert (
            client.post(
                "/game/api/finish", json={"course": 0, "controls": "1"}, headers=headers
            ).status_code
            == 401
        )


@pytest.mark.parametrize("route", range(len(COURSES)))
def test_ranked_flight(client, route):
    client.headers.update(signed())
    fast, ticks = drive(COURSES[route])
    slow, _ = drive(COURSES[route], 1)
    endpoint = "/game/api/finish"
    data = {"course": route, "controls": fast}
    assert client.post(endpoint, json={**data, "ticks": 1}).status_code == 422
    assert client.post(endpoint, json={**data, "course": -1}).status_code == 422
    assert client.post(endpoint, json={**data, "controls": "4"}).status_code == 422
    assert (
        client.post(endpoint, json={**data, "controls": "1" * 9100}).status_code == 413
    )
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(lambda _: client.post(endpoint, json=data).json(), range(3))
        )
    assert results[0] == results[1] == results[2]
    assert results[0]["ticks"] == ticks
    assert client.post(endpoint, json={**data, "controls": slow}).json() == results[0]
    code = results[0]["share"]
    assert len(code) == 16
    challenge = client.get(
        "/game/api/challenge?code=" + code, headers=signed(30)
    ).json()
    assert challenge == {
        "display": "test",
        "course": route,
        "ticks": ticks,
        "controls": fast,
    }
    client.post(endpoint, json={**data, "controls": slow}, headers=signed(30))
    board = client.get("/game/api/board?course=" + str(route)).json()["items"]
    assert len(board) == 2 and board[0] == {"display": "test", "ticks": ticks}
    assert client.get(
        "/game/api/board?course=" + str((route + 1) % len(COURSES))
    ).json() == {"items": []}
    assert client.get("/game/api/challenge?code=" + "z" * 16).status_code == 404


def test_atomic_limit(monkeypatch, tmp_path):
    path = tmp_path / "users.db"
    monkeypatch.setattr(database, "DB_PATH", path)
    database.init_db()
    assert database.check_and_increment_limit(1) == (False, 0)
    database.register_user(1, "A", "a")
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert (
            sum(
                pool.map(
                    lambda _: database.check_and_increment_limit(1, 3)[0], range(12)
                )
            )
            == 3
        )
    materials_db.init_materials_tables(path)
    assert materials_db.get_regions(path) == []


@pytest.mark.parametrize("lon,zone", [(57, 40), (62, 41), (69, 42), (73, 43)])
def test_zones(lon, zone):
    r = geo_utils.convert_wgs_to_all(41, lon)
    assert r["utm_name"] == f"UTM Zone {zone}N"
    assert geo_utils.convert_metric_to_wgs(
        r["utm_x"], r["utm_y"], "utm", zone
    ) == pytest.approx((41, lon), abs=1e-6)
    assert geo_utils.convert_metric_to_wgs(
        r["sk42_x"], r["sk42_y"], "sk42", zone - 30
    ) == pytest.approx((41, lon), abs=1e-5)


def test_geo_menu(monkeypatch):
    monkeypatch.setattr(config, "BOT_TOKEN", "123456:TEST")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from geokadastr_bot import calculate

    assert "42N" in calculate("waiting_coord_convert", "41,69")[0]
    assert "41.000" in calculate("waiting_reverse_coord", "UTM 500000,4538757.06,42")[0]
    assert "180.0000" in calculate("waiting_two_points", "41,69\n41.1,69")[0]
    assert all(
        data
        for _, data in calculate("waiting_polygon_points", "41,69\n41.01,69\n41,69.01")[
            1
        ]
    )
    assert all(data for _, data in calculate("waiting_buffer_input", "41,69,100")[1])
    monkeypatch.setattr(geo_utils, "geocode_text_address", lambda q: (41, 69, q))
    assert "Toshkent" in calculate("waiting_address_search", "Toshkent")[0]


def test_archive_limits():
    with zipfile.ZipFile(io.BytesIO(), "w") as z:
        for i in range(129):
            z.writestr(str(i), "")
        with pytest.raises(ValueError):
            check_archive(z)
