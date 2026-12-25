import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from game_api import db
from game_api.auth import get_current_user
from game_engine.race import COURSES, HZ, REGION, replay

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
ASSETS = {
    "app": ("index.html", "text/html"),
    "surface.js": ("surface.js", "text/javascript"),
    "panorama.js": ("panorama.js", "text/javascript"),
    "race.css": ("race.css", "text/css"),
    "city.js": ("city.js", "text/javascript"),
    "race.js": ("race.js", "text/javascript"),
    "physics.js": ("physics.js", "text/javascript"),
    "atlas.js": ("atlas.js", "text/javascript"),
    "region.json": ("region.json", "application/json"),
    "routes.json": ("routes.json", "application/json"),
    "three.js": ("vendor/three-170.js.gz", "text/javascript"),
    "tashkent.json": ("tashkent.json.gz", "application/json"),
    "three-license": ("vendor/THREE-LICENSE.txt", "text/plain"),
}


for tile_id in (*range(12), "wide"):
    name = f"ground-{tile_id}.webp"
    ASSETS[name] = (f"surface/{name}", "image/webp")


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    yield


app = FastAPI(title="Toshkent · GeoPoyga 3D", lifespan=lifespan, openapi_url=None)
buckets = OrderedDict()


@app.middleware("http")
async def limits(request: Request, call_next):
    if request.url.path.startswith("/game/api/"):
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
            if not size.isdecimal() or len(size) > 5 or int(size) > 8192:
                return JSONResponse({"detail": "So‘rov hajmi noto‘g‘ri"}, 413)
    result = await call_next(request)
    if "Cache-Control" not in result.headers:
        result.headers["Cache-Control"] = "no-store"
    return result


@app.api_route("/game/{asset}", methods=["GET", "HEAD"])
def serve(asset: str):
    if asset not in ASSETS:
        raise HTTPException(404)
    path, mime = ASSETS[asset]
    headers = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
    if path.endswith(".webp"):
        headers["Cache-Control"] = "public, max-age=86400"
    if path.endswith(".gz"):
        headers["Content-Encoding"] = "gzip"
        headers["Cache-Control"] = "public, max-age=86400"
    return FileResponse(FRONTEND / path, media_type=mime, headers=headers)


@app.get("/game/tiles/{key}")
def get_tile(key: str):
    record = REGION["index"].get(key)
    if not record:
        raise HTTPException(404)
    bundle, offset, length = record
    with (FRONTEND / "tiles" / f"{bundle}.ndjson.gz").open("rb") as source:
        source.seek(offset)
        data = source.read(length)
    return Response(
        data,
        media_type="application/json",
        headers={
            "Content-Encoding": "gzip",
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


PILOT = Depends(get_current_user)


class Flight(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    course: int = Field(ge=0, lt=len(COURSES))
    controls: str = Field(
        min_length=1,
        max_length=max(r["duration"] for r in COURSES) * HZ,
        pattern="^[0-8]+$",
    )


@app.post("/game/api/finish")
def finish(data: Flight, user=PILOT):
    ticks = replay(data.course, data.controls)
    if ticks is None:
        raise HTTPException(422, "Parvoz yakunlanmagan")
    return db.save_best(user, data.course, ticks, data.controls)


@app.get("/game/api/board")
def board(course: int = Query(ge=0, lt=len(COURSES)), user=PILOT):
    return {"items": db.bests(course)}


@app.get("/game/api/challenge")
def challenge(code: str = Query(pattern="^[A-Za-z0-9_-]{16}$"), user=PILOT):
    race = db.opponent(code)
    if race is None:
        raise HTTPException(404, "Raqib rekordi topilmadi")
    return race
