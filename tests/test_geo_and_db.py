import os
import pytest
import database
from geo_utils import (
    calc_distance_azimuth,
    convert_metric_to_wgs,
    convert_wgs_to_all,
    parse_dms_or_dd,
)


def test_coordinate_roundtrip():
    lat, lon = 41.311081, 69.240562  # Toshkent
    res = convert_wgs_to_all(lat, lon)
    assert res["utm_name"] == "UTM Zone 42N"
    back_lat, back_lon = convert_metric_to_wgs(res["utm_x"], res["utm_y"], system="utm", zone=42)
    assert abs(back_lat - lat) < 1e-5
    assert abs(back_lon - lon) < 1e-5


def test_parse_dms_and_dd():
    lat1, lon1 = parse_dms_or_dd("38.8612, 65.7847")
    lat2, lon2 = parse_dms_or_dd("38°51'40.32\"N 65°47'04.92\"E")
    assert abs(lat1 - lat2) < 1e-3
    assert abs(lon1 - lon2) < 1e-3


def test_distance_calculation():
    d = calc_distance_azimuth(41.311081, 69.240562, 41.315000, 69.245000)
    assert d["distance_m"] > 500
    assert 0 <= d["forward_azimuth"] < 360


def test_db_register_and_limit(tmp_path, monkeypatch):
    db_file = str(tmp_path / "test_geo.db")
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db()
    database.register_user(1001, "Test User", "testuser")

    for i in range(3):
        ok, rem = database.check_and_increment_limit(1001, free_limit=3)
        assert ok is True
        assert rem == 3 - (i + 1)

    ok, rem = database.check_and_increment_limit(1001, free_limit=3)
    assert ok is False
    assert rem == 0
