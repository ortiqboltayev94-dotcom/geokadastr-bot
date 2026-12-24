"""Planar survey operations. Input WGS84, calculations in one local UTM zone."""

import io
import csv
import math

import geopandas as gpd
import shapely as sh
from shapely.geometry import Polygon, box
from geo_utils import get_zones_by_lon, parse_dms_or_dd, convert_metric_to_wgs


def metric(frame):
    if frame.empty or frame.crs is None:
        raise ValueError("CRS")
    wgs = frame.to_crs(4326)
    x, y, X, Y = wgs.total_bounds
    if not (0 <= y <= Y <= 84 and 54 <= x <= X < 78 and X - x <= 6):
        raise ValueError("extent")
    epsg = get_zones_by_lon((x + X) / 2)["utm_epsg"]
    return wgs.to_crs(epsg)


def parcel(text):
    coords = [parse_dms_or_dd(line)[::-1] for line in text.splitlines() if line.strip()]
    if not 3 <= len(coords) <= 500:
        raise ValueError("vertices")
    return gpd.GeoDataFrame(geometry=[Polygon(coords)], crs=4326)


def parts(poly, n, axis="E"):
    """Find cumulative area quantiles by bisecting a projected coordinate."""
    if (
        not poly.is_valid
        or poly.geom_type != "Polygon"
        or not 2 <= n <= 50
        or axis not in ("E", "N")
        or poly.area < 0.01
    ):
        raise ValueError("parcel")
    x, y, X, Y = poly.bounds
    start, end = (x, X) if axis == "E" else (y, Y)

    def strip(a, b):
        return box(a, y - 1, b, Y + 1) if axis == "E" else box(x - 1, a, X + 1, b)

    cuts = [start]
    for i in range(1, n):
        lo, hi = cuts[-1], end
        for _ in range(48):
            mid = (lo + hi) / 2
            if poly.intersection(strip(start, mid)).area < poly.area * i / n:
                lo = mid
            else:
                hi = mid
        cuts.append((lo + hi) / 2)
    cuts.append(end)
    result = []
    for a, b in zip(cuts, cuts[1:]):
        clipped = poly.intersection(strip(a, b))
        part = sh.union_all([p for p in sh.get_parts(clipped) if p.area > 0])
        if not part.is_valid or abs(part.area - poly.area / n) > max(
            1e-5, poly.area * 1e-8
        ):
            raise ValueError("precision")
        result.append(part)
    return result


def check(frame):
    if len(frame) > 500 or not frame.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError("polygons")
    rows = []
    polygons = list(frame.geometry)
    tree = sh.STRtree(polygons)
    for i, p in enumerate(polygons):
        if not p.is_valid or p.is_empty:
            rows.append([i + 1, "invalid", None, None, sh.is_valid_reason(p)])
            continue
        if sum(len(q.interiors) for q in sh.get_parts(p)):
            rows.append([i + 1, "interior_ring", None, None, "review"])
        for j in tree.query(p):
            j = int(j)
            if j <= i or not polygons[j].is_valid:
                continue
            common = p.intersection(polygons[j]).area
            if common > 1e-6:
                rows.append(
                    [
                        i + 1,
                        "duplicate" if p.equals(polygons[j]) else "overlap",
                        j + 1,
                        round(common, 6),
                        "",
                    ]
                )
            if len(rows) > 5000:
                raise ValueError("too many pairs")
    # Only enclosed voids can be inferred without a reference coverage boundary.
    if len(polygons) > 1 and all(p.is_valid for p in polygons):
        coverage = sh.union_all(polygons)
        for component in sh.get_parts(coverage):
            for ring in component.interiors:
                void = Polygon(ring).difference(coverage)
                if void.area > 1e-6:
                    point = void.representative_point()
                    rows.append(
                        [
                            None,
                            "enclosed_gap",
                            None,
                            round(void.area, 6),
                            f"review E={point.x:.3f} N={point.y:.3f}",
                        ]
                    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["feature", "issue", "other", "area_m2", "detail"])
    writer.writerows(rows)
    return len(rows), out.getvalue().encode("utf-8-sig")


def gnss(data):
    """Parse exported measurements, not raw receiver signals."""
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(
        io.StringIO(text), delimiter=";" if ";" in text.splitlines()[0] else ","
    )
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or "id" not in fields:
        raise ValueError("header")
    geo = {"lat", "lon"} <= set(fields)
    utm = {"e", "n", "zone"} <= set(fields)
    if geo == utm:
        raise ValueError("CRS")
    records = []
    seen = set()
    for row in reader:
        ident = row["id"].strip()
        if (
            len(records) >= 5000
            or not ident
            or ident in seen
            or len(ident) > 64
            or ident[0] in "=+-@"
            or None in row
        ):
            raise ValueError("id")
        seen.add(ident)
        if geo:
            lat, lon = float(row["lat"]), float(row["lon"])
        else:
            lat, lon = convert_metric_to_wgs(
                float(row["e"]), float(row["n"]), zone=int(row["zone"])
            )
        height = float(row["h"]) if row.get("h") else None
        if not (54 <= lon < 78 and 0 <= lat <= 84) or (
            height is not None and not math.isfinite(height)
        ):
            raise ValueError("bounds")
        records.append(dict(id=ident, lat=lat, lon=lon, h=height))
    if not records:
        raise ValueError("empty")
    return gpd.GeoDataFrame(
        records,
        geometry=gpd.points_from_xy(
            [r["lon"] for r in records], [r["lat"] for r in records]
        ),
        crs=4326,
    )


def split_frame(frame, count, axis):
    if len(frame) != 1:
        raise ValueError("single polygon")
    result = parts(frame.geometry.iloc[0], count, axis)
    return gpd.GeoDataFrame(
        {
            "part": range(1, count + 1),
            "area_m2": [round(p.area, 6) for p in result],
            "utm_epsg": frame.crs.to_epsg(),
        },
        geometry=result,
        crs=frame.crs,
    )
