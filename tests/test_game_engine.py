from datetime import date
from shapely.geometry import Polygon

from game_engine.case_generator import generate_case, wgs84_to_meters
from game_engine.validator import validate_duel_polygon


def test_daily_case_is_deterministic():
    d = date(2026, 12, 11)
    c1 = generate_case(mode="daily", target_date=d)
    c2 = generate_case(mode="daily", target_date=d)

    assert c1.case_id == "DAILY-2026-12-11"
    assert c1.seed_int == c2.seed_int
    assert c1.truth == c2.truth
    assert c1.public_geojson == c2.public_geojson


def test_public_payload_hides_truth_and_clues():
    c = generate_case(mode="daily", target_date=date(2026, 12, 11))
    payload = c.to_public_payload()

    assert "truth" not in payload
    assert "clues" not in payload
    assert len(payload["available_clues"]) == 3


def test_wgs84_roundtrip_preserves_area():
    c = generate_case(mode="practice", custom_seed=42)
    feat_a = c.public_geojson["features"][0]["geometry"]
    poly_m = wgs84_to_meters(feat_a, c.truth.offset_x, c.truth.offset_y)

    assert abs(poly_m.area - c.truth.true_area_a_m2) < 0.05


def test_validator_clean_mode_success_and_overlap_fail():
    expected = Polygon([(0, 0), (20, 0), (20, 30), (0, 30)])
    neighbor = Polygon([(20, 0), (40, 0), (40, 30), (20, 30)])

    # 1. Toza chizma
    res_ok = validate_duel_polygon(expected, neighbor, expected, mode="clean")
    assert res_ok.passed is True
    assert res_ok.score_delta == 200

    # 2. Qo'shni hududga 2m kirib ketgan chizma
    intruding = Polygon([(0, 0), (22, 0), (22, 30), (0, 30)])
    res_fail = validate_duel_polygon(intruding, neighbor, expected, mode="clean")
    assert res_fail.passed is False
    assert res_fail.overlap_area_m2 == 60.0
    assert res_fail.score_delta == 0


def test_validator_self_intersection_rejected():
    expected = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    neighbor = Polygon([(10, 0), (20, 0), (20, 10), (10, 10)])
    bowtie = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])

    res = validate_duel_polygon(bowtie, neighbor, expected, mode="clean")
    assert res.passed is False
    assert res.is_valid_geom is False


def test_validator_trick_mode_subtle_vs_blatant():
    expected = Polygon([(0, 0), (20, 0), (20, 30), (0, 30)])   # 600 m²
    neighbor = Polygon([(20, 0), (40, 0), (40, 30), (20, 30)])

    # Nozik aldov: qo'shni tomonga atigi 4 sm (0.04m * 30m = 1.2 m² overlap) kirish
    subtle = Polygon([(0, 0), (20.04, 0), (20.04, 30), (0, 30)])
    res_win = validate_duel_polygon(subtle, neighbor, expected, mode="trick")
    assert res_win.passed is True
    assert res_win.score_delta == 400

    # Qo'pol aldov: 1 metr (30 m² overlap) kirib ketish -> qo'lga tushadi
    blatant = Polygon([(0, 0), (21.0, 0), (21.0, 30), (0, 30)])
    res_caught = validate_duel_polygon(blatant, neighbor, expected, mode="trick")
    assert res_caught.passed is False
    assert res_caught.score_delta == 0