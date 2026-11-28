import json
from pathlib import Path
from functools import lru_cache
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

BASE_DIR = Path(__file__).resolve().parent


def _resolve_boundaries_path() -> Path | None:
    candidates = [
        BASE_DIR / "uz_admin_boundaries.geojson",
        BASE_DIR / "data" / "uz_admin_boundaries.geojson",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


@lru_cache(maxsize=1)
def _load_admin_index():
    path = _resolve_boundaries_path()
    if not path:
        return [], None

    with path.open("r", encoding="utf-8") as f:
        gj = json.load(f)

    records = []
    geometries = []

    for feat in gj.get("features", []):
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        try:
            geom = shape(geom_raw)
            if geom.is_empty:
                continue
            if not geom.is_valid:
                geom = geom.buffer(0)
            if geom.is_empty:
                continue
        except Exception:
            continue

        props = feat.get("properties") or {}
        name = (
            props.get("name:uz")
            or props.get("name")
            or props.get("name:en")
            or "Noma'lum hudud"
        )
        admin_level = str(props.get("admin_level") or "")
        records.append({
            "name": name,
            "admin_level": admin_level,
            "geometry": geom,
        })
        geometries.append(geom)

    tree = STRtree(geometries) if geometries else None
    return records, tree


def find_admin_region_by_point(lat: float, lon: float) -> dict | None:
    """Berilgan (lat, lon) nuqta qaysi ma'muriy hudud chegarasiga tushishini qaytaradi."""
    records, tree = _load_admin_index()
    if not records or tree is None:
        return None

    pt = Point(float(lon), float(lat))
    candidate_indices = tree.query(pt)

    matches = []
    for idx in candidate_indices:
        rec = records[idx]
        if rec["geometry"].covers(pt):
            matches.append({"name": rec["name"], "admin_level": rec["admin_level"]})

    if not matches:
        return None

    # Eng aniq/quyi darajadagi chegarani (masalan, tuman/shahar) ustun qo'yamiz
    matches.sort(key=lambda item: int(item["admin_level"]) if item["admin_level"].isdigit() else 99, reverse=True)
    return matches[0]


def detect_region_for_geojson(fc: dict) -> str | None:
    """GeoJSON FeatureCollection markaziy nuqtasi bo'yicha hudud nomini aniqlaydi."""
    features = (fc or {}).get("features") or []
    if not features:
        return None

    for feat in features:
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        try:
            geom = shape(geom_raw)
            if geom.is_empty:
                continue
            centroid = geom.centroid
            info = find_admin_region_by_point(centroid.y, centroid.x)
            if info:
                level_txt = f" (level {info['admin_level']})" if info["admin_level"] else ""
                return f"{info['name']}{level_txt}"
        except Exception:
            continue

    return None
