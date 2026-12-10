import hashlib
import math
import random
from dataclasses import dataclass
from datetime import date
from typing import Dict, Any

from shapely.geometry import Polygon, mapping
from shapely.affinity import rotate


# Yakkabog' / Uchtepa hududi atrofidagi tayanch nuqta (sintetik kadastr o'yini uchun)
BASE_LON = 66.7700
BASE_LAT = 38.9200
METERS_PER_DEG_LAT = 111_320.0
METERS_PER_DEG_LON = 111_320.0 * math.cos(math.radians(BASE_LAT))


def _meters_to_wgs84(poly_m: Polygon, offset_x: float = 0.0, offset_y: float = 0.0) -> Dict[str, Any]:
    """Mahalliy metr koordinatalarini xarita (Leaflet/MapLibre) uchun GeoJSON WGS84 ga o'giradi."""
    def _transform_coords(coords):
        res = []
        for x, y in coords:
            lon = BASE_LON + (x + offset_x) / METERS_PER_DEG_LON
            lat = BASE_LAT + (y + offset_y) / METERS_PER_DEG_LAT
            res.append((round(lon, 9), round(lat, 9)))
        return res

    exterior = _transform_coords(poly_m.exterior.coords)
    interiors = [_transform_coords(ring.coords) for ring in poly_m.interiors]
    return mapping(Polygon(exterior, interiors))


def wgs84_to_meters(geojson_geom: Dict[str, Any], offset_x: float = 0.0, offset_y: float = 0.0) -> Polygon:
    """Frontenddan kelgan WGS84 GeoJSON poligonni aniq hisob-kitob uchun metr tekisligiga qaytaradi."""
    coords = geojson_geom.get("coordinates", [])
    if not coords:
        return Polygon()

    def _inv_coords(ring):
        res = []
        for lon, lat in ring:
            x = (lon - BASE_LON) * METERS_PER_DEG_LON - offset_x
            y = (lat - BASE_LAT) * METERS_PER_DEG_LAT - offset_y
            res.append((x, y))
        return res

    exterior = _inv_coords(coords[0])
    interiors = [_inv_coords(r) for r in coords[1:]]
    return Polygon(exterior, interiors)


@dataclass
class CaseTruth:
    """Faqat serverda qoladigan maxfiy javoblar (Anti-Cheat)."""
    winner: str  # "A" | "B" | "BOTH_WRONG"
    dispute_type: str  # "overlap" | "gap" | "boundary_shift"
    dispute_area_m2: float
    true_area_a_m2: float
    true_area_b_m2: float
    offset_x: float
    offset_y: float


@dataclass
class GeneratedCase:
    case_id: str
    mode: str  # "daily" | "practice"
    seed_int: int
    neighbors: Dict[str, str]
    # Frontendga darhol ko'rinadigan boshlang'ich xarita (faktik holat)
    public_geojson: Dict[str, Any]
    # O'yinchi ball sarflab ochadigan 3 ta dalil
    clues: Dict[str, Any]
    # LLM ga hikoya generatsiyasi uchun beriladigan strukturalangan kontekst
    story_context: Dict[str, Any]
    # Serverda saqlanadigan haqiqat
    truth: CaseTruth

    def to_public_payload(self) -> Dict[str, Any]:
        """Frontendga yuboriladigan xavfsiz JSON (truth va ochilmagan dalillar yashirilgan)."""
        return {
            "case_id": self.case_id,
            "mode": self.mode,
            "neighbors": self.neighbors,
            "geojson": self.public_geojson,
            "available_clues": [
                {"id": "old_boundary", "title": "1998-yilgi arxiv chegara chizmasi", "cost": 30},
                {"id": "doc_areas", "title": "Kadastr pasportidagi rasmiy maydonlar", "cost": 30},
                {"id": "conflict_zone", "title": "Geodezik kesishma / bo'shliq zonasi", "cost": 30},
            ],
            "story_context": self.story_context,
        }


def _date_to_seed(target_date: date) -> int:
    digest = hashlib.sha256(f"kadastr-detektivi-{target_date.isoformat()}".encode()).hexdigest()
    return int(digest[:12], 16)


def generate_case(mode: str = "daily", target_date: date | None = None, custom_seed: int | None = None) -> GeneratedCase:
    """
    Ikki qo'shni uchastka (A va B) o'rtasidagi sintetik kadastr nizosini yaratadi.
    - mode='daily': sana bo'yicha deterministik seed (hamma o'yinchilarga bir xil).
    - mode='practice': cheksiz tasodifiy case.
    """
    if mode == "daily":
        d = target_date or date.today()
        seed_int = _date_to_seed(d)
        case_id = f"DAILY-{d.isoformat()}"
    else:
        seed_int = custom_seed if custom_seed is not None else random.SystemRandom().randint(100_000, 999_999_999)
        case_id = f"PRAC-{seed_int}"

    rng = random.Random(seed_int)

    # Xarita joylashuvi biroz siljib turishi uchun ofset (metrda)
    offset_x = rng.uniform(-1200.0, 1200.0)
    offset_y = rng.uniform(-1200.0, 1200.0)

    # Asosiy o'lchamlar (metrda, o'rtacha hovli uchastkasi: 20-35m x 25-40m)
    width_a = round(rng.uniform(22.0, 32.0), 1)
    width_b = round(rng.uniform(22.0, 32.0), 1)
    height = round(rng.uniform(28.0, 38.0), 1)

    # Arxivdagi ideal (qonuniy) chegara: A [0..width_a], B [width_a..width_a+width_b]
    ideal_a = Polygon([(0, 0), (width_a, 0), (width_a, height), (0, height)])
    ideal_b = Polygon([(width_a, 0), (width_a + width_b, 0), (width_a + width_b, height), (width_a, height)])

    dispute_type = rng.choice(["overlap", "gap", "boundary_shift"])
    shift_m = round(rng.uniform(1.8, 5.5), 2)

    if dispute_type == "overlap":
        actual_a = ideal_a
        actual_b = Polygon([
            (width_a - shift_m, 0),
            (width_a + width_b, 0),
            (width_a + width_b, height),
            (width_a - shift_m, height),
        ])
        winner = "A"
        conflict_geom = actual_a.intersection(actual_b)
        dispute_area = round(conflict_geom.area, 2)

    elif dispute_type == "gap":
        actual_a = Polygon([
            (0, 0),
            (width_a - shift_m, 0),
            (width_a - shift_m, height),
            (0, height),
        ])
        actual_b = ideal_b
        gap_box = Polygon([
            (width_a - shift_m, 0),
            (width_a, 0),
            (width_a, height),
            (width_a - shift_m, height),
        ])
        winner = "B"
        conflict_geom = gap_box
        dispute_area = round(conflict_geom.area, 2)

    else:  # boundary_shift
        actual_a = Polygon([
            (0, 0),
            (width_a + shift_m, 0),
            (width_a + shift_m, height),
            (0, height),
        ])
        actual_b = Polygon([
            (width_a + shift_m, 0),
            (width_a + width_b, 0),
            (width_a + width_b, height),
            (width_a + shift_m, height),
        ])
        winner = "B"
        conflict_geom = Polygon([
            (width_a, 0),
            (width_a + shift_m, 0),
            (width_a + shift_m, height),
            (width_a, height),
        ])
        dispute_area = round(conflict_geom.area, 2)

    angle = round(rng.uniform(-25.0, 25.0), 1)
    origin = (width_a, height / 2.0)

    ideal_a_rot = rotate(ideal_a, angle, origin=origin)
    ideal_b_rot = rotate(ideal_b, angle, origin=origin)
    actual_a_rot = rotate(actual_a, angle, origin=origin)
    actual_b_rot = rotate(actual_b, angle, origin=origin)
    conflict_rot = rotate(conflict_geom, angle, origin=origin)

    names_pool = [
        ("Karim aka", "Botir aka"),
        ("Rustam aka", "Shuhrat aka"),
        ("Anvar aka", "Dilshod aka"),
        ("Olim aka", "Sanjar aka"),
        ("Jamshid aka", "Bobur aka"),
    ]
    neighbor_a, neighbor_b = rng.choice(names_pool)

    public_geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"parcel": "A", "owner": neighbor_a, "label": f"A uchastka ({neighbor_a})"},
                "geometry": _meters_to_wgs84(actual_a_rot, offset_x, offset_y),
            },
            {
                "type": "Feature",
                "properties": {"parcel": "B", "owner": neighbor_b, "label": f"B uchastka ({neighbor_b})"},
                "geometry": _meters_to_wgs84(actual_b_rot, offset_x, offset_y),
            },
        ],
    }

    clues = {
        "old_boundary": {
            "description": "1998-yilgi dastlabki inventarizatsiya chizmasidagi qizil chegara chizig'i.",
            "geojson": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"layer": "archive_a"},
                        "geometry": _meters_to_wgs84(ideal_a_rot, offset_x, offset_y),
                    },
                    {
                        "type": "Feature",
                        "properties": {"layer": "archive_b"},
                        "geometry": _meters_to_wgs84(ideal_b_rot, offset_x, offset_y),
                    },
                ],
            },
        },
        "doc_areas": {
            "description": "Davlat reyestridagi rasmiy maydon ko'rsatkichlari.",
            "parcel_a_doc_m2": round(ideal_a.area, 2),
            "parcel_b_doc_m2": round(ideal_b.area, 2),
            "parcel_a_measured_m2": round(actual_a.area, 2),
            "parcel_b_measured_m2": round(actual_b.area, 2),
        },
        "conflict_zone": {
            "description": "Faktik chegara va arxiv o'rtasidagi tortishuv hududi.",
            "geojson": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"layer": "conflict", "type": dispute_type},
                        "geometry": _meters_to_wgs84(conflict_rot, offset_x, offset_y),
                    },
                ],
            },
        },
    }

    story_context = {
        "neighbor_a": neighbor_a,
        "neighbor_b": neighbor_b,
        "dispute_type": dispute_type,
        "shift_meters": shift_m,
        "mahalla": rng.choice(["Chinor mahallasi", "Bog'iston MFY", "Yangiobod mahallasi", "Navbahor MFY"]),
    }

    truth = CaseTruth(
        winner=winner,
        dispute_type=dispute_type,
        dispute_area_m2=dispute_area,
        true_area_a_m2=round(actual_a.area, 2),
        true_area_b_m2=round(actual_b.area, 2),
        offset_x=offset_x,
        offset_y=offset_y,
    )

    return GeneratedCase(
        case_id=case_id,
        mode=mode,
        seed_int=seed_int,
        neighbors={"A": neighbor_a, "B": neighbor_b},
        public_geojson=public_geojson,
        clues=clues,
        story_context=story_context,
        truth=truth,
    )