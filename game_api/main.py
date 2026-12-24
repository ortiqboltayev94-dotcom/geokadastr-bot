import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, Any, Literal
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ConfigDict, model_validator
from game_engine.case_generator import generate_case, wgs84_to_meters
from game_engine.validator import validate_duel_polygon
from game_api.db import init_db, save_score, get_leaderboard, round_state
from game_api.auth import get_current_user

FRONTEND_FILE = Path(__file__).resolve().parents[1] / "frontend" / "index.html"


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="Kadastr Detektivi", version="0.3.0", lifespan=lifespan)
buckets = OrderedDict()


@app.middleware("http")
async def limits(request: Request, call_next):
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    start, count = buckets.pop(key, (now, 0))
    if now - start >= 60:
        start, count = now, 0
    buckets[key] = (start, count + 1)
    if len(buckets) > 4096:
        buckets.popitem(last=False)
    if count >= 120:
        return JSONResponse({"detail": "Biroz kuting"}, 429)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 6 or int(size) > 65536:
            return JSONResponse({"detail": "So‘rov hajmi noto‘g‘ri"}, 413)
    result = await call_next(request)
    result.headers["Cache-Control"] = "no-store"
    return result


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


class RoundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    case_id: str = Field(
        pattern=r"^(DAILY-[0-9]{4}-[0-9]{2}-[0-9]{2}|PRAC-[0-9]{6,9})$"
    )


class ClueRequest(RoundRequest):
    clue_id: Literal["old_boundary", "doc_areas", "conflict_zone"]


class VerdictRequest(RoundRequest):
    winner: Literal["A", "B", "BOTH_WRONG"]
    estimated_dispute_area_m2: float = Field(ge=0, le=1e9)


class Geometry(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    type: Literal["Polygon"]
    coordinates: list[list[tuple[float, float]]] = Field(min_length=1, max_length=1)

    @model_validator(mode="after")
    def check_ring(self):
        ring = self.coordinates[0]
        if (
            not 4 <= len(ring) <= 512
            or ring[0] != ring[-1]
            or any(not (66 < x < 67 and 38 < y < 40) for x, y in ring)
        ):
            raise ValueError("Chizma chegaralari noto‘g‘ri")
        return self


class DuelCheckRequest(RoundRequest):
    target_parcel: Literal["A", "B"] = "A"
    mode: Literal["clean", "trick"] = "clean"
    geometry: Geometry


def restore(case_id):
    case = (
        generate_case("practice", custom_seed=int(case_id[5:]))
        if case_id.startswith("PRAC-")
        else generate_case("daily")
    )
    if case.case_id != case_id:
        raise HTTPException(409, "Yangi kun uchun raundni yangilang")
    return case


def points(state):
    return state.get("verdict", {}).get("subtotal_score", 0) + state.get("duel", 0)


@app.get("/game/case/today")
def get_today_case(
    mode: Literal["daily", "practice"] = "daily", user=Depends(get_current_user)
):
    case = generate_case(mode)
    with round_state(user["id"], case.case_id, create=True) as (state, _):
        return dict(
            **case.to_public_payload(),
            story=_build_story_text(case.story_context),
            state=state,
            points=points(state),
        )


@app.post("/game/clue/unlock")
def unlock_clue(req: ClueRequest, user=Depends(get_current_user)):
    case = restore(req.case_id)
    with round_state(user["id"], req.case_id) as (state, _):
        clues = state.setdefault("clues", [])
        if req.clue_id not in clues:
            if "verdict" in state:
                raise HTTPException(409, "Hukm chiqarilgan")
            clues.append(req.clue_id)
        return {"data": case.clues[req.clue_id]}


@app.post("/game/verdict")
def verdict(req: VerdictRequest, user=Depends(get_current_user)):
    case = restore(req.case_id)
    with round_state(user["id"], req.case_id) as (state, _):
        if "verdict" not in state:
            state["verdict"] = evaluate(req, case, len(state.get("clues", [])))
        return dict(**state["verdict"], points=points(state))


def evaluate(req, case, used_count):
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
def check_duel(req: DuelCheckRequest, user=Depends(get_current_user)):
    case = restore(req.case_id)
    with round_state(user["id"], req.case_id) as (state, _):
        if "saved" in state:
            raise HTTPException(409, "Natija saqlangan")
        result = evaluate_duel(req, case)
        state["duel"] = max(state.get("duel", 0), result["score_delta"])
        return dict(**result, points=points(state))


def evaluate_duel(req, case):
    drawn_poly = wgs84_to_meters(
        req.geometry.model_dump(),
        offset_x=case.truth.offset_x,
        offset_y=case.truth.offset_y,
    )

    feat_a = case.clues["old_boundary"]["geojson"]["features"][0]["geometry"]
    feat_b = case.clues["old_boundary"]["geojson"]["features"][1]["geometry"]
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
def post_score(req: RoundRequest, user=Depends(get_current_user)):
    case = restore(req.case_id)
    with round_state(user["id"], req.case_id) as (state, conn):
        if "verdict" not in state:
            raise HTTPException(409, "Avval hukm chiqaring")
        if "saved" not in state:
            state["saved"] = save_score(
                conn,
                user["id"],
                user.get("username") or "Detektiv",
                case.case_id,
                points(state),
                case.mode,
            )
        return state["saved"]


@app.get("/game/leaderboard")
def leaderboard(user=Depends(get_current_user)):
    return {"items": get_leaderboard()}
