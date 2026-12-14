from dataclasses import dataclass, asdict
from typing import Dict, Any, List
from shapely.geometry import Polygon
from shapely.validation import explain_validity


@dataclass
class ValidationResult:
    passed: bool
    mode: str  # "clean" | "trick"
    score_delta: int
    is_valid_geom: bool
    validity_reason: str
    overlap_area_m2: float
    gap_area_m2: float
    drawn_area_m2: float
    target_area_m2: float
    area_diff_pct: float
    issues: List[str]
    llm_prompt_facts: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def validate_duel_polygon(
    drawn_poly_m: Polygon,
    neighbor_poly_m: Polygon,
    expected_parcel_m: Polygon,
    mode: str = "clean",
) -> ValidationResult:
    """
    2-bosqich 'Duel' uchun deterministik kadastr validatori.
    Barcha hisob-kitoblar metr tekisligidagi Shapely poligonlarida bajariladi.
    """
    issues: List[str] = []

    # 1. Bo'sh yoki kam nuqtali poligon tekshiruvi
    if drawn_poly_m.is_empty or len(drawn_poly_m.exterior.coords) < 4:
        return ValidationResult(
            passed=False,
            mode=mode,
            score_delta=0,
            is_valid_geom=False,
            validity_reason="Yopilmagan halqa yoki nuqtalar soni 3 tadan kam",
            overlap_area_m2=0.0,
            gap_area_m2=0.0,
            drawn_area_m2=0.0,
            target_area_m2=round(expected_parcel_m.area, 2),
            area_diff_pct=100.0,
            issues=["UNCLOSED_OR_DEGENERATE_RING"],
            llm_prompt_facts={"error": "Chizma yopiq ko'pburchak hosil qilmadi."},
        )

    # 2. Topologik yaroqlilik (Self-intersection / bow-tie)
    is_valid_geom = bool(drawn_poly_m.is_valid)
    validity_reason = "Valid Geometry" if is_valid_geom else explain_validity(drawn_poly_m)
    if not is_valid_geom:
        issues.append(f"SELF_INTERSECTION: {validity_reason}")
        return ValidationResult(
            passed=False,
            mode=mode,
            score_delta=0,
            is_valid_geom=False,
            validity_reason=validity_reason,
            overlap_area_m2=0.0,
            gap_area_m2=0.0,
            drawn_area_m2=0.0,
            target_area_m2=round(expected_parcel_m.area, 2),
            area_diff_pct=100.0,
            issues=issues,
            llm_prompt_facts={"error": "O'z-o'zini kesuvchi chegara chizildi (Self-intersection)."},
        )

    drawn_area = round(drawn_poly_m.area, 2)
    target_area = round(expected_parcel_m.area, 2)
    area_diff_m2 = round(drawn_area - target_area, 2)
    area_diff_pct = round(abs(area_diff_m2) / max(target_area, 1.0) * 100.0, 2)

    # 3. Qo'shni uchastka bilan kesishma (Overlap)
    overlap_area = round(drawn_poly_m.intersection(neighbor_poly_m).area, 2)

    # 4. Maqsadli hududdan chetga chiqish yoki bo'shliq qoldirish
    sym_diff_area = round(drawn_poly_m.symmetric_difference(expected_parcel_m).area, 2)
    gap_area = round(max(0.0, expected_parcel_m.difference(drawn_poly_m).area), 2)

    if overlap_area > 0.05:
        issues.append(f"OVERLAP_{overlap_area}M2")
    if gap_area > 0.20:
        issues.append(f"GAP_{gap_area}M2")
    if area_diff_pct > 2.0:
        issues.append(f"AREA_MISMATCH_{area_diff_pct}PCT")

    # --- REJIM 1: "Toza chiz" (Clean) ---
    if mode == "clean":
        passed = (
            is_valid_geom
            and overlap_area <= 0.15
            and sym_diff_area <= max(2.5, target_area * 0.025)
            and area_diff_pct <= 2.0
        )
        score_delta = 200 if passed else 0

    # --- REJIM 2: "Aldab ko'r" (Trick) ---
    elif mode == "trick":
        subtle_overlap = 0.20 <= overlap_area <= 2.20
        subtle_area_cheat = (2.2 < area_diff_pct <= 7.5) and overlap_area <= 2.20
        blatant_cheat = overlap_area > 2.20 or area_diff_pct > 7.5 or gap_area > 3.0

        if blatant_cheat:
            passed = False
            score_delta = 0
            issues.append("CAUGHT_BLATANT_MANIPULATION")
        elif subtle_overlap or subtle_area_cheat:
            passed = True
            score_delta = 400
            issues.append("SUBTLE_TRICK_SUCCEEDED")
        else:
            passed = False
            score_delta = 0
            issues.append("NO_TRICK_DETECTED_TOO_CLEAN")
    else:
        raise ValueError(f"Noma'lum duel rejimi: {mode}")

    llm_prompt_facts = {
        "mode": mode,
        "passed": passed,
        "drawn_area_m2": drawn_area,
        "target_area_m2": target_area,
        "area_diff_m2": area_diff_m2,
        "area_diff_pct": area_diff_pct,
        "overlap_area_m2": overlap_area,
        "gap_area_m2": gap_area,
        "issues": issues,
    }

    return ValidationResult(
        passed=passed,
        mode=mode,
        score_delta=score_delta,
        is_valid_geom=is_valid_geom,
        validity_reason=validity_reason,
        overlap_area_m2=overlap_area,
        gap_area_m2=gap_area,
        drawn_area_m2=drawn_area,
        target_area_m2=target_area,
        area_diff_pct=area_diff_pct,
        issues=issues,
        llm_prompt_facts=llm_prompt_facts,
    )