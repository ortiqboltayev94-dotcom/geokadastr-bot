import json
import math
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent
USER_AGENT = "GeoKadastrProBot/1.0 (Ortiq Boltayev · GIS_OLAMI)"

_BOUNDARIES_CACHE: list[dict[str, Any]] | None = None


def _resolve_boundaries_file() -> Path | None:
    candidates = [
        BASE_DIR / "data" / "uz_admin_boundaries.geojson",
        Path("data/uz_admin_boundaries.geojson"),
        BASE_DIR / "uz_admin_boundaries.geojson",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None


def load_admin_boundaries(force_reload: bool = False) -> list[dict[str, Any]]:
    global _BOUNDARIES_CACHE
    if _BOUNDARIES_CACHE is not None and not force_reload:
        return _BOUNDARIES_CACHE

    path = _resolve_boundaries_file()
    if not path:
        _BOUNDARIES_CACHE = []
        return _BOUNDARIES_CACHE

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        feats = raw.get("features") if isinstance(raw, dict) else []
        _BOUNDARIES_CACHE = feats if isinstance(feats, list) else []
    except Exception:
        _BOUNDARIES_CACHE = []
    return _BOUNDARIES_CACHE


def _point_in_ring(lon: float, lat: float, ring: list[Any]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = float(ring[i][0]), float(ring[i][1])
        x2, y2 = float(ring[(i + 1) % n][0]), float(ring[(i + 1) % n][1])
        if (y1 > lat) != (y2 > lat):
            x_inter = x1 + (lat - y1) * (x2 - x1) / ((y2 - y1) or 1e-12)
            if lon < x_inter:
                inside = not inside
    return inside


def _point_in_polygon(lon: float, lat: float, poly_coords: list[Any]) -> bool:
    if not poly_coords:
        return False
    if not _point_in_ring(lon, lat, poly_coords[0]):
        return False
    for hole in poly_coords[1:]:
        if _point_in_ring(lon, lat, hole):
            return False
    return True


def find_admin_region(lat: float, lon: float) -> str:
    """Berilgan (lat, lon) nuqtasi qaysi ma'muriy hudud poligoniga tushishini aniqlaydi."""
    for feat in load_admin_boundaries():
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        props = feat.get("properties") or {}
        label = (
            props.get("name:uz")
            or props.get("name_uz")
            or props.get("ADM1_EN")
            or props.get("shapeName")
            or props.get("name")
        )
        matched = False
        if gtype == "Polygon":
            matched = _point_in_polygon(lon, lat, coords)
        elif gtype == "MultiPolygon":
            matched = any(_point_in_polygon(lon, lat, p) for p in coords)
        if matched and label:
            return str(label)

    if 38.0 <= lat <= 40.2 and 65.0 <= lon <= 68.0:
        return "Qashqadaryo viloyati"
    if 40.8 <= lat <= 41.6 and 68.8 <= lon <= 70.2:
        return "Toshkent viloyati / Toshkent shahri"
    return f"{lat:.5f}, {lon:.5f}"


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Ikki koordinata nuqtasi orasidagi masofani metrda hisoblaydi."""
    earth_r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return earth_r * c


def calculate_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """1-nuqtadan 2-nuqtaga yo'nalish azimutini (0..360 gradus) hisoblaydi."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)

    y = math.sin(d_lambda) * math.cos(phi2)
    x = (
        math.cos(phi1) * math.sin(phi2)
        - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    )
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360.0) % 360.0


def parse_coordinates(text: str) -> list[tuple[float, float]]:
    """Matndan (lat, lon) koordinatalar juftligini ajratib oladi."""
    import re

    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]
    coords: list[tuple[float, float]] = []
    for i in range(0, len(nums) - 1, 2):
        lat, lon = nums[i], nums[i + 1]
        if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
            coords.append((lat, lon))
    return coords


def _nominatim_search(query: str, country_bias: bool = True) -> dict[str, Any] | None:
    suffix = "&countrycodes=uz" if country_bias else ""
    url = (
        f"https://nominatim.openstreetmap.org/search"
        f"?q={quote(query)}&format=json&limit=1&addressdetails=1{suffix}"
    )
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "uz,ru,en",
        },
    )
    try:
        with urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not isinstance(payload, list) or not payload:
            return None
        top = payload[0]
        lat = float(top["lat"])
        lon = float(top["lon"])
        return {
            "lat": lat,
            "lon": lon,
            "display_name": top.get("display_name") or query,
            "region": find_admin_region(lat, lon),
        }
    except Exception:
        return None


def geocode_text_address(query: str) -> dict[str, Any] | None:
    """
    Matn ko'rinishidagi manzil yoki hudud nomini (masalan: 'Yakkabog' tumani')
    koordinatalarga (lat, lon) o'tkazadi.
    """
    cleaned = " ".join((query or "").strip().split())
    if not cleaned:
        return None

    candidates = [cleaned]
    # Apostrof / tutuq belgisi farqlarini ham sinab ko'rish
    alt = cleaned.replace("ʻ", "'").replace("ʼ", "'").replace("`", "'")
    if alt != cleaned:
        candidates.append(alt)
    if "tumani" not in cleaned.lower() and "viloyati" not in cleaned.lower() and "shahri" not in cleaned.lower():
        candidates.append(f"{cleaned} tumani")
        candidates.append(f"{cleaned}, O'zbekiston")

    for cand in candidates:
        res = _nominatim_search(cand, country_bias=True)
        if res:
            return res

    for cand in candidates:
        res = _nominatim_search(cand, country_bias=False)
        if res:
            return res

    return None
