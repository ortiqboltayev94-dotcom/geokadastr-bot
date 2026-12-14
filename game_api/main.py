import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from game_engine.case_generator import generate_case, GeneratedCase, wgs84_to_meters
from game_engine.validator import validate_duel_polygon
from game_api.db import init_db, save_score, get_leaderboard
from game_api.auth import get_current_user

FRONTEND_FILE = ROOT_DIR / "frontend" / "index.html"

app = FastAPI(
    title="Kadastr Detektivi: AI bilan duel — API",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ACTIVE_CASES: Dict[str, GeneratedCase] = {}


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    daily = generate_case(mode="daily")
    ACTIVE_CASES[daily.case_id] = daily


@app.get("/game/app")
def serve_mini_app():
    if not FRONTEND_FILE.exists():
        raise HTTPException(status_code=404, detail="frontend/index.html topilmadi")
    return FileResponse(FRONTEND_FILE)


def _build_story_text(ctx: Dict[str, Any]) -> str:
    """3-5 gapli mahalliy ruhdagi hikoya matni (maydon yoki kesishmani hisoblamaydi)."""
    mahalla = ctx.get("mahalla", "Chinor mahallasi")
    a = ctx.get("neighbor_a", "Karim aka")
    b = ctx.get("neighbor_b", "Botir aka")
    dtype = ctx.get("dispute_type", "overlap")
    shift = ctx.get("shift_meters", 2.5)

    if dtype == "overlap":
        return (
            f"{mahalla}da {a} va {b} yonma-yon hovli uchastkalariga egalik qiladi. "
            f"Bahorda {b} yangi devor tiklagach, ikki qo'shni o'rtasida qizg'in tortishuv boshlandi. "
            f"O'lchov paytida chegaralar qariyb {shift} metrga siljigan holat qayd etildi. "
            f"Siz dalillarni ochib, haqiqat kim tomonda ekanini aniqlashingiz kerak."
        )
    if dtype == "gap":
        return (
            f"{mahalla} ko'chasida {a} o'z devorini ichkariga olganini aytib, {b} ustidan arz qildi. "
            f"Qo'shnilar o'rtasida qariyb {shift} metrlik notekis oraliq chiziq ko'zga tashlanadi. "
            f"Kadastr hujjatlari va eski chizma tafovutlarni yuzaga chiqarmoqda. "
            f"Xaritani diqqat bilan tekshirib, aniq hukm chiqaring."
        )
    return (
        f"{mahalla}da {a} va {b} o'rtasidagi chegara chizig'i bo'yicha bahs kelib chiqdi. "
        f"Tomonlardan biri eski chizmaga tayansa, ikkinchisi amaldagi devorni ko'rsatmoqda. "
        f"Taxminan {shift} metrlik farq sababli tortishuv maydoni bo'yicha savollar ko'paydi. "
        f"Dalillarni o'rganing va to'g'ri xulosaga keling."
    )


def _explain_validation_human(res_dict: Dict[str, Any]) -> str:
    """Validatorning deterministik natijasini insoniy tilga o'giradi."""
    mode = res_dict.get("mode", "clean")
    passed = res_dict.get("passed", False)
    overlap = res_dict.get("overlap_area_m2", 0.0)
    gap = res_dict.get("gap_area_m2", 0.0)
    diff_pct = res_dict.get("area_diff_pct", 0.0)
    score_delta = res_dict.get("score_delta", 0)

    if not res_dict.get("is_valid_geom", False):
        return (
            "Chizilgan ko'pburchak o'z-o'zini kesib o'tgan yoki yopiq shakl hosil qilmagan. "
            "Chegara chiziqlarini kesishmasdan, ketma-ket nuqtalar bilan yoping."
        )

    if mode == "clean":
        if passed:
            return (
                f"Ajoyib ish! Chegara qo'shni uchastkaga chiqmagan (kesishma: {overlap} m²), "
                f"maydon tafovuti {diff_pct}% atrofida va +{score_delta} ball qo'shildi."
            )
        return (
            f"Chegara toza chiqmadi: qo'shni bilan kesishma {overlap} m², bo'shliq {gap} m², "
            f"maydon farqi esa {diff_pct}%. Chiziqni aniqroq tortib ko'ring."
        )

    if passed:
        return (
            f"Kutilmagan hiyla o'tdi! {diff_pct}% maydon farqi va {overlap} m² kesishma "
            f"inspektor nazoratini chetlab o'tdi — +{score_delta} bonus ball!"
        )
    return (
        f"Nayrang fosh bo'ldi! Kesishma {overlap} m² va maydon farqi {diff_pct}% ko'rsatkichlari "
        f"validator tomonidan aniqlandi, bonus ball berilmadi."
    )


class ClueRequest(BaseModel):
    case_id: str
    clue_id: str


class VerdictRequest(BaseModel):
    case_id: str
    winner: str = Field(..., pattern="^(A|B|BOTH_WRONG)$")
    estimated_dispute_area_m2: float = Field(..., ge=0.0)
    unlocked_clues: List[str] = Field(default_factory=list)


class DuelCheckRequest(BaseModel):
    case_id: str
    target_parcel: str = Field("A", pattern="^(A|B)$")
    mode: str = Field("clean", pattern="^(clean|trick)$")
    geometry: Dict[str, Any]


class ScoreSaveRequest(BaseModel):
    case_id: str
    score: int = Field(..., ge=0)
    mode: str = Field("daily", pattern="^(daily|practice)$")


@app.get("/game/case/today")
def get_today_case(
    mode: str = Query("daily", pattern="^(daily|practice)$"),
    seed: Optional[int] = Query(default=None),
) -> Dict[str, Any]:
    case = generate_case(mode=mode, custom_seed=seed)
    ACTIVE_CASES[case.case_id] = case
    payload = case.to_public_payload()
    payload["story"] = _build_story_text(case.story_context)
    return payload


@app.post("/game/clue/unlock")
def unlock_clue(req: ClueRequest) -> Dict[str, Any]:
    case = ACTIVE_CASES.get(req.case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case topilmadi")
    if req.clue_id not in case.clues:
        raise HTTPException(status_code=400, detail="Noto'g'ri dalil ID")
    return {
        "case_id": req.case_id,
        "clue_id": req.clue_id,
        "cost": 30,
        "data": case.clues[req.clue_id],
    }


@app.post("/game/verdict")
def submit_verdict(req: VerdictRequest) -> Dict[str, Any]:
    case = ACTIVE_CASES.get(req.case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case topilmadi")

    truth = case.truth
    verdict_correct = req.winner == truth.winner
    verdict_points = 300 if verdict_correct else 0

    true_area = truth.dispute_area_m2
    if true_area > 0:
        err_pct = abs(req.estimated_dispute_area_m2 - true_area) / true_area * 100.0
    else:
        err_pct = 0.0 if req.estimated_dispute_area_m2 == 0 else 100.0

    if err_pct <= 5.0:
        area_points = 200
    elif err_pct <= 15.0:
        area_points = 100
    else:
        area_points = 0

    used_count = len(set(req.unlocked_clues))
    unused_clues = max(0, 3 - used_count)
    clue_bonus = unused_clues * 30
    subtotal = verdict_points + area_points + clue_bonus

    return {
        "case_id": req.case_id,
        "verdict_correct": verdict_correct,
        "true_winner": truth.winner,
        "true_dispute_area_m2": true_area,
        "estimated_dispute_area_m2": req.estimated_dispute_area_m2,
        "area_error_pct": round(err_pct, 2),
        "points_breakdown": {
            "verdict": verdict_points,
            "area_accuracy": area_points,
            "unused_clues_bonus": clue_bonus,
        },
        "subtotal_score": subtotal,
    }


@app.post("/game/duel/check")
def check_duel(req: DuelCheckRequest) -> Dict[str, Any]:
    case = ACTIVE_CASES.get(req.case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case topilmadi")

    drawn_poly = wgs84_to_meters(
        req.geometry,
        offset_x=case.truth.offset_x,
        offset_y=case.truth.offset_y,
    )

    feat_a = case.public_geojson["features"][0]["geometry"]
    feat_b = case.public_geojson["features"][1]["geometry"]
    poly_a = wgs84_to_meters(feat_a, case.truth.offset_x, case.truth.offset_y)
    poly_b = wgs84_to_meters(feat_b, case.truth.offset_x, case.truth.offset_y)

    if req.target_parcel == "A":
        expected, neighbor = poly_a, poly_b
    else:
        expected, neighbor = poly_b, poly_a

    result = validate_duel_polygon(
        drawn_poly_m=drawn_poly,
        neighbor_poly_m=neighbor,
        expected_parcel_m=expected,
        mode=req.mode,
    )
    res_dict = result.to_dict()
    res_dict["explanation"] = _explain_validation_human(res_dict)
    return res_dict


@app.post("/game/score")
def post_score(
    req: ScoreSaveRequest,
    user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    user_id = int(user["id"])
    username = str(user.get("username") or f"detektiv_{user_id}")
    return save_score(
        user_id=user_id,
        username=username,
        case_id=req.case_id,
        score=req.score,
        mode=req.mode,
    )


@app.get("/game/leaderboard")
def leaderboard(limit: int = Query(10, ge=1, le=50)) -> Dict[str, Any]:
    return {"items": get_leaderboard(limit=limit)}