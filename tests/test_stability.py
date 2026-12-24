import io
import time
import zipfile
import json
import hmac
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import pytest
from fastapi.testclient import TestClient
import config
import database
import materials_db
import geo_utils
from game_api import db, auth, main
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


def test_auth(client):
    assert client.get("/game/app").status_code == 200
    for headers in [
        {},
        signed(age=7200),
        {"X-Dev-User-Id": "1"},
        {"X-Telegram-Init-Data": "hash=invalid"},
    ]:
        assert client.get("/game/case/today", headers=headers).status_code == 401


@pytest.mark.parametrize("mode", ["daily", "practice"])
def test_round(client, mode):
    client.headers.update(signed())
    case = client.get("/game/case/today?mode=" + mode).json()
    ref = {"case_id": case["case_id"]}
    assert client.post("/game/score", json=ref).status_code == 409
    clue = client.post(
        "/game/clue/unlock", json=dict(**ref, clue_id="old_boundary")
    ).json()
    geometry = clue["data"]["geojson"]["features"][0]["geometry"]
    result = client.post("/game/duel/check", json=dict(**ref, geometry=geometry)).json()
    assert result["passed"] and result["points"] == 200
    assert (
        client.post("/game/duel/check", json=dict(**ref, geometry={})).status_code
        == 422
    )
    guess = dict(**ref, winner="A", estimated_dispute_area_m2=0)
    v = client.post("/game/verdict", json=guess).json()
    assert v["points_breakdown"]["unused_clues_bonus"] == 60
    assert v == client.post("/game/verdict", json=guess).json()
    assert client.post("/game/score", json=dict(**ref, score=100)).status_code == 422
    assert client.post("/game/score", json=ref, headers=signed(22)).status_code == 404
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: client.post("/game/score", json=ref).json(), range(4))
        )
    assert all(r == results[0] for r in results)
    assert results[0]["total_score"] == round(v["points"] * 1.1)
    assert db.get_leaderboard()[0]["games_played"] == 1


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
