import math
from typing import List, Tuple
import ezdxf
import geopandas as gpd
from shapely.geometry import Polygon


def calc_brick_masonry(
    length_m: float,
    height_m: float,
    wall_thickness_m: float,
    brick_l_m: float = 0.25,
    brick_w_m: float = 0.12,
    brick_h_m: float = 0.065,
    joint_m: float = 0.01,
    openings_area_m2: float = 0.0,
    reserve_pct: float = 0.0,
) -> dict:
    if length_m <= 0 or height_m <= 0 or wall_thickness_m <= 0:
        raise ValueError("Uzunlik, balandlik va qalinlik 0 dan katta bo'lishi kerak.")
    if brick_l_m <= 0 or brick_w_m <= 0 or brick_h_m <= 0:
        raise ValueError("G'isht/blok o'lchamlari 0 dan katta bo'lishi kerak.")
    if openings_area_m2 < 0 or reserve_pct < 0:
        raise ValueError("Bo'shliq maydoni va zaxira foizi manfiy bo'lmasligi kerak.")

    gross_area_m2 = length_m * height_m
    net_area_m2 = gross_area_m2 - openings_area_m2
    if net_area_m2 <= 0:
        raise ValueError("Teshik/deraza/eshik maydoni umumiy devor maydonidan katta yoki teng.")

    net_volume_m3 = net_area_m2 * wall_thickness_m
    unit_with_joint_vol = (brick_l_m + joint_m) * (brick_w_m + joint_m) * (brick_h_m + joint_m)
    unit_pure_vol = brick_l_m * brick_w_m * brick_h_m

    exact_units = net_volume_m3 / unit_with_joint_vol
    units_with_reserve = exact_units * (1.0 + reserve_pct / 100.0)
    mortar_volume_m3 = max(0.0, net_volume_m3 - (math.ceil(units_with_reserve) * unit_pure_vol))

    return {
        "gross_area_m2": round(gross_area_m2, 4),
        "net_area_m2": round(net_area_m2, 4),
        "net_volume_m3": round(net_volume_m3, 4),
        "exact_units": round(exact_units, 2),
        "recommended_units": math.ceil(units_with_reserve),
        "mortar_volume_m3": round(mortar_volume_m3, 4),
        "reserve_pct": reserve_pct,
    }


def calc_concrete_volume(
    length_m: float,
    width_m: float,
    height_m: float,
    count: int = 1,
    reserve_pct: float = 0.0,
) -> dict:
    if length_m <= 0 or width_m <= 0 or height_m <= 0 or count <= 0:
        raise ValueError("Barcha o'lchamlar va elementlar soni 0 dan katta bo'lishi kerak.")
    if reserve_pct < 0:
        raise ValueError("Zaxira foizi manfiy bo'lmasligi kerak.")

    base_volume_m3 = length_m * width_m * height_m * count
    total_volume_m3 = base_volume_m3 * (1.0 + reserve_pct / 100.0)

    return {
        "single_element_m3": round(length_m * width_m * height_m, 4),
        "base_volume_m3": round(base_volume_m3, 4),
        "total_volume_m3": round(total_volume_m3, 4),
        "reserve_pct": reserve_pct,
    }


def calc_rebar_weight(
    diameter_mm: float,
    total_length_m: float,
    reserve_pct: float = 0.0,
) -> dict:
    if diameter_mm <= 0 or total_length_m <= 0:
        raise ValueError("Diametr va umumiy uzunlik 0 dan katta bo'lishi kerak.")
    if reserve_pct < 0:
        raise ValueError("Zaxira foizi manfiy bo'lmasligi kerak.")

    kg_per_meter = (diameter_mm ** 2) / 162.2
    base_weight_kg = total_length_m * kg_per_meter
    total_weight_kg = base_weight_kg * (1.0 + reserve_pct / 100.0)

    return {
        "diameter_mm": diameter_mm,
        "kg_per_meter": round(kg_per_meter, 4),
        "total_length_m": round(total_length_m, 3),
        "base_weight_kg": round(base_weight_kg, 2),
        "total_weight_kg": round(total_weight_kg, 2),
        "reserve_pct": reserve_pct,
    }


def calc_roof_sheets(
    roof_area_m2: float,
    sheet_effective_width_m: float,
    sheet_length_m: float,
    reserve_pct: float = 0.0,
) -> dict:
    if roof_area_m2 <= 0 or sheet_effective_width_m <= 0 or sheet_length_m <= 0:
        raise ValueError("Maydon va list o'lchamlari 0 dan katta bo'lishi kerak.")
    if reserve_pct < 0:
        raise ValueError("Zaxira foizi manfiy bo'lmasligi kerak.")

    one_sheet_area_m2 = sheet_effective_width_m * sheet_length_m
    exact_sheets = roof_area_m2 / one_sheet_area_m2
    with_reserve = exact_sheets * (1.0 + reserve_pct / 100.0)

    return {
        "roof_area_m2": round(roof_area_m2, 3),
        "one_sheet_area_m2": round(one_sheet_area_m2, 4),
        "exact_sheets": round(exact_sheets, 2),
        "recommended_sheets": math.ceil(with_reserve),
        "reserve_pct": reserve_pct,
    }


def calc_rectangle_diagonal_and_dxf(
    width_m: float,
    length_m: float,
    dxf_path: str,
) -> dict:
    if width_m <= 0 or length_m <= 0:
        raise ValueError("Kenglik va uzunlik 0 dan katta bo'lishi kerak.")

    diagonal_m = math.hypot(width_m, length_m)
    perimeter_m = 2.0 * (width_m + length_m)
    area_m2 = width_m * length_m

    pts: List[Tuple[float, float]] = [
        (0.0, 0.0),
        (length_m, 0.0),
        (length_m, width_m),
        (0.0, width_m),
    ]

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_lwpolyline(pts, close=True, dxfattribs={"color": 1})
    msp.add_line((0.0, 0.0), (length_m, width_m), dxfattribs={"color": 3})
    msp.add_line((length_m, 0.0), (0.0, width_m), dxfattribs={"color": 3})

    for idx, (x, y) in enumerate(pts, start=1):
        msp.add_circle((x, y), radius=0.15, dxfattribs={"color": 2})
        msp.add_text(f"P{idx} ({x:.2f}, {y:.2f})", dxfattribs={"height": 0.25, "color": 7}).set_placement(
            (x + 0.2, y + 0.2)
        )

    doc.saveas(dxf_path)

    return {
        "width_m": round(width_m, 3),
        "length_m": round(length_m, 3),
        "diagonal_m": round(diagonal_m, 4),
        "perimeter_m": round(perimeter_m, 3),
        "area_m2": round(area_m2, 3),
    }


def calc_polygon_area_utm(points_latlon: List[Tuple[float, float]]) -> dict:
    if len(points_latlon) < 3:
        raise ValueError("Kamida 3 ta nuqta kiriting.")

    from geo_utils import get_zones_by_lon
    poly = Polygon([(p[1], p[0]) for p in points_latlon])
    if not poly.is_valid:
        raise ValueError("Poligon noto‘g‘ri")
    epsg=get_zones_by_lon(poly.centroid.x)["utm_epsg"]

    gdf_utm = gpd.GeoDataFrame(index=[0], crs="EPSG:4326", geometry=[poly]).to_crs(epsg)
    area_m2 = float(gdf_utm.geometry.area.iloc[0])
    perimeter_m = float(gdf_utm.geometry.length.iloc[0])

    return {
        "epsg": epsg,
        "area_m2": round(area_m2, 2),
        "area_sotix": round(area_m2 / 100.0, 4),
        "area_ha": round(area_m2 / 10000.0, 6),
        "perimeter_m": round(perimeter_m, 2),
    }
