from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

import ezdxf
import shapefile
from shapely.geometry import LineString, Point, Polygon, mapping, shape

WGS84_PRJ = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)


def utm_prj(zone: int, north: bool = True) -> str:
    hemi = "N" if north else "S"
    fn = "0.0" if north else "10000000.0"
    cm = (zone - 1) * 6 - 180 + 3
    return (
        f'PROJCS["WGS_1984_UTM_Zone_{zone}{hemi}",{WGS84_PRJ},'
        f'PROJECTION["Transverse_Mercator"],'
        f'PARAMETER["False_Easting",500000.0],'
        f'PARAMETER["False_Northing",{fn}],'
        f'PARAMETER["Central_Meridian",{cm}.0],'
        f'PARAMETER["Scale_Factor",0.9996],'
        f'PARAMETER["Latitude_Of_Origin",0.0],'
        f'UNIT["Meter",1.0]]'
    )


def detect_utm_zone_from_coords(lon: float, lat: float) -> tuple[int, bool]:
    zone = min(60, max(1, int(math.floor((lon + 180.0) / 6.0)) + 1))
    return zone, lat >= 0.0


def utm_to_wgs84(x: float, y: float, zone: int, north: bool = True) -> tuple[float, float]:
    a = 6378137.0
    f = 1.0 / 298.257223563
    k0 = 0.9996
    e2 = f * (2.0 - f)
    ep2 = e2 / (1.0 - e2)
    e1 = (1.0 - math.sqrt(1.0 - e2)) / (1.0 + math.sqrt(1.0 - e2))

    xx = x - 500000.0
    yy = y - (10000000.0 if not north else 0.0)
    m = yy / k0
    mu = m / (
        a
        * (
            1.0
            - e2 / 4.0
            - 3.0 * e2 * e2 / 64.0
            - 5.0 * (e2 ** 3) / 256.0
        )
    )
    phi1 = (
        mu
        + (3.0 * e1 / 2.0 - 27.0 * (e1 ** 3) / 32.0) * math.sin(2.0 * mu)
        + (21.0 * (e1 ** 2) / 16.0 - 55.0 * (e1 ** 4) / 32.0) * math.sin(4.0 * mu)
        + (151.0 * (e1 ** 3) / 96.0) * math.sin(6.0 * mu)
    )
    sin1 = math.sin(phi1)
    cos1 = math.cos(phi1)
    tan1 = math.tan(phi1)
    n1 = a / math.sqrt(1.0 - e2 * sin1 * sin1)
    r1 = a * (1.0 - e2) / ((1.0 - e2 * sin1 * sin1) ** 1.5)
    t1 = tan1 * tan1
    c1 = ep2 * cos1 * cos1
    d = xx / (n1 * k0)

    lat_rad = phi1 - (n1 * tan1 / r1) * (
        d * d / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * ep2) * (d ** 4) / 24.0
        + (61.0 + 90.0 * t1 + 298.0 * c1 + 45.0 * t1 * t1 - 252.0 * ep2 - 3.0 * c1 * c1)
        * (d ** 6)
        / 720.0
    )
    lon0_rad = math.radians((zone - 1) * 6 - 180 + 3)
    lon_rad = lon0_rad + (
        d
        - (1.0 + 2.0 * t1 + c1) * (d ** 3) / 6.0
        + (5.0 - 2.0 * c1 + 28.0 * t1 - 3.0 * c1 * c1 + 8.0 * ep2 + 24.0 * t1 * t1)
        * (d ** 5)
        / 120.0
    ) / cos1
    return math.degrees(lon_rad), math.degrees(lat_rad)


def wgs84_to_utm(lon: float, lat: float, zone: int, north: bool = True) -> tuple[float, float]:
    a = 6378137.0
    f = 1.0 / 298.257223563
    k0 = 0.9996
    e2 = f * (2.0 - f)
    ep2 = e2 / (1.0 - e2)
    phi = math.radians(lat)
    lam = math.radians(lon)
    lam0 = math.radians((zone - 1) * 6 - 180 + 3)
    s = math.sin(phi)
    c = math.cos(phi)
    n = a / math.sqrt(1.0 - e2 * s * s)
    t = math.tan(phi) ** 2
    cc = ep2 * c * c
    aa = c * (lam - lam0)
    m = a * (
        (1.0 - e2 / 4.0 - 3.0 * e2 * e2 / 64.0 - 5.0 * (e2 ** 3) / 256.0) * phi
        - (3.0 * e2 / 8.0 + 3.0 * e2 * e2 / 32.0 + 45.0 * (e2 ** 3) / 1024.0) * math.sin(2.0 * phi)
        + (15.0 * e2 * e2 / 256.0 + 45.0 * (e2 ** 3) / 1024.0) * math.sin(4.0 * phi)
        - (35.0 * (e2 ** 3) / 3072.0) * math.sin(6.0 * phi)
    )
    x = k0 * n * (
        aa
        + (1.0 - t + cc) * (aa ** 3) / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * cc - 58.0 * ep2) * (aa ** 5) / 120.0
    ) + 500000.0
    y = k0 * (
        m
        + n
        * math.tan(phi)
        * (
            aa * aa / 2.0
            + (5.0 - t + 9.0 * cc + 4.0 * cc * cc) * (aa ** 4) / 24.0
            + (61.0 - 58.0 * t + t * t + 600.0 * cc - 330.0 * ep2) * (aa ** 6) / 720.0
        )
    )
    if not north:
        y += 10000000.0
    return x, y


def _transform_coords(geom: dict[str, Any], fn) -> dict[str, Any]:
    g = json.loads(json.dumps(geom))

    def walk(arr: Any) -> Any:
        if isinstance(arr, (list, tuple)) and arr and isinstance(arr[0], (int, float)):
            tx_x, tx_y = fn(float(arr[0]), float(arr[1]))
            return [tx_x, tx_y] + list(arr[2:])
        if isinstance(arr, (list, tuple)):
            return [walk(item) for item in arr]
        return arr

    if "coordinates" in g:
        g["coordinates"] = walk(g["coordinates"])
    elif "geometries" in g:
        g["geometries"] = [_transform_coords(sub, fn) for sub in g["geometries"]]
    return g


def to_wgs84_features(
    features: list[dict[str, Any]],
    source_crs: str = "wgs84",
    utm_zone: int = 42,
    utm_north: bool = True,
) -> list[dict[str, Any]]:
    if source_crs != "utm":
        return features
    out: list[dict[str, Any]] = []
    for f in features:
        g = f.get("geometry")
        if not g:
            continue
        out.append(
            {
                "type": "Feature",
                "properties": dict(f.get("properties") or {}),
                "geometry": _transform_coords(
                    g, lambda x, y: utm_to_wgs84(x, y, utm_zone, utm_north)
                ),
            }
        )
    return out


def parse_dxf_bytes(data: bytes) -> list[dict[str, Any]]:
    with tempfile.NamedTemporaryFile(suffix=".dxf", delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        doc = ezdxf.readfile(tmp.name)

    msp = doc.modelspace()
    features: list[dict[str, Any]] = []
    idx = 0

    for ent in msp:
        etype = ent.dxftype()
        layer = getattr(ent.dxf, "layer", "0")
        if etype == "POINT":
            p = ent.dxf.location
            idx += 1
            features.append(
                {
                    "type": "Feature",
                    "properties": {"name": f"Point_{idx}", "layer": layer},
                    "geometry": {"type": "Point", "coordinates": [float(p.x), float(p.y)]},
                }
            )
        elif etype == "LINE":
            s, e = ent.dxf.start, ent.dxf.end
            idx += 1
            features.append(
                {
                    "type": "Feature",
                    "properties": {"name": f"Line_{idx}", "layer": layer},
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[float(s.x), float(s.y)], [float(e.x), float(e.y)]],
                    },
                }
            )
        elif etype == "LWPOLYLINE":
            pts = [[float(v[0]), float(v[1])] for v in ent.get_points()]
            if len(pts) < 2:
                continue
            idx += 1
            if ent.closed and len(pts) >= 3:
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"name": f"Polygon_{idx}", "layer": layer},
                        "geometry": {"type": "Polygon", "coordinates": [pts]},
                    }
                )
            else:
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"name": f"Polyline_{idx}", "layer": layer},
                        "geometry": {"type": "LineString", "coordinates": pts},
                    }
                )
        elif etype == "POLYLINE":
            pts = [[float(v.dxf.location.x), float(v.dxf.location.y)] for v in ent.vertices]
            if len(pts) < 2:
                continue
            idx += 1
            if ent.is_closed and len(pts) >= 3:
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"name": f"Polygon_{idx}", "layer": layer},
                        "geometry": {"type": "Polygon", "coordinates": [pts]},
                    }
                )
            else:
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"name": f"Polyline_{idx}", "layer": layer},
                        "geometry": {"type": "LineString", "coordinates": pts},
                    }
                )

    return features


def parse_shp_zip_bytes(data: bytes) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory() as tmpdir:
        zip_path = os.path.join(tmpdir, "input.zip")
        with open(zip_path, "wb") as f:
            f.write(data)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmpdir)

        shp_files: list[str] = []
        for root, _, files in os.walk(tmpdir):
            for fname in files:
                if fname.lower().endswith(".shp"):
                    shp_files.append(os.path.join(root, fname))

        features: list[dict[str, Any]] = []
        for shp_path in shp_files:
            sf = shapefile.Reader(shp_path)
            field_names = [fld[0] for fld in sf.fields[1:]]
            for sr in sf.shapeRecords():
                if sr.shape.shapeType == shapefile.NULL:
                    continue
                props = {
                    field_names[i]: sr.record[i]
                    for i in range(min(len(field_names), len(sr.record)))
                }
                features.append(
                    {
                        "type": "Feature",
                        "properties": props,
                        "geometry": sr.shape.__geo_interface__,
                    }
                )
        return features


def _parse_coord_tuple(token: str) -> list[float] | None:
    parts = [p.strip() for p in token.split(",") if p.strip()]
    if len(parts) < 2:
        return None
    try:
        lon = float(parts[0])
        lat = float(parts[1])
        if len(parts) >= 3:
            return [lon, lat, float(parts[2])]
        return [lon, lat]
    except ValueError:
        return None


def _parse_coord_list(text: str) -> list[list[float]]:
    coords: list[list[float]] = []
    for raw_tok in re.split(r"\s+", (text or "").strip()):
        if not raw_tok:
            continue
        pt = _parse_coord_tuple(raw_tok)
        if pt:
            coords.append(pt)
    return coords


def parse_kml_bytes(data: bytes) -> list[dict[str, Any]]:
    root = ET.fromstring(data)
    placemarks = [el for el in root.iter() if el.tag.endswith("Placemark")]
    features: list[dict[str, Any]] = []

    for idx, pm in enumerate(placemarks, start=1):
        name_el = next((el for el in pm.iter() if el.tag.endswith("name")), None)
        name = (name_el.text or "").strip() if name_el is not None else f"Placemark_{idx}"

        point_el = next((el for el in pm.iter() if el.tag.endswith("Point")), None)
        line_el = next((el for el in pm.iter() if el.tag.endswith("LineString")), None)
        poly_el = next((el for el in pm.iter() if el.tag.endswith("Polygon")), None)

        geom: dict[str, Any] | None = None
        if point_el is not None:
            c_el = next((el for el in point_el.iter() if el.tag.endswith("coordinates")), None)
            pts = _parse_coord_list(c_el.text or "") if c_el is not None else []
            if pts:
                geom = {"type": "Point", "coordinates": pts[0]}
        elif line_el is not None:
            c_el = next((el for el in line_el.iter() if el.tag.endswith("coordinates")), None)
            pts = _parse_coord_list(c_el.text or "") if c_el is not None else []
            if len(pts) >= 2:
                geom = {"type": "LineString", "coordinates": pts}
        elif poly_el is not None:
            rings: list[list[list[float]]] = []
            for r_el in poly_el.iter():
                if r_el.tag.endswith("LinearRing"):
                    c_el = next((el for el in r_el.iter() if el.tag.endswith("coordinates")), None)
                    ring = _parse_coord_list(c_el.text or "") if c_el is not None else []
                    if len(ring) >= 3:
                        if ring[0] != ring[-1]:
                            ring.append(ring[0])
                        rings.append(ring)
            if rings:
                geom = {"type": "Polygon", "coordinates": rings}

        if geom:
            features.append(
                {
                    "type": "Feature",
                    "properties": {"name": name},
                    "geometry": geom,
                }
            )
    return features


def parse_kmz_bytes(data: bytes) -> list[dict[str, Any]]:
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        kml_names = [n for n in zf.namelist() if n.lower().endswith(".kml")]
        if not kml_names:
            raise ValueError("KMZ arxiv ichida .kml fayl topilmadi.")
        kml_bytes = zf.read(kml_names[0])
    return parse_kml_bytes(kml_bytes)


def parse_geojson_bytes(data: bytes) -> list[dict[str, Any]]:
    obj = json.loads(data.decode("utf-8"))
    gtype = obj.get("type")
    if gtype == "FeatureCollection":
        return [f for f in (obj.get("features") or []) if isinstance(f, dict) and f.get("geometry")]
    if gtype == "Feature" and obj.get("geometry"):
        return [obj]
    if gtype in ("Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon"):
        return [{"type": "Feature", "properties": {}, "geometry": obj}]
    raise ValueError("Yaroqsiz GeoJSON tuzilmasi.")


def parse_uploaded_file(filename: str, data: bytes) -> list[dict[str, Any]]:
    low = (filename or "").lower()
    if low.endswith(".dxf"):
        return parse_dxf_bytes(data)
    if low.endswith(".zip"):
        return parse_shp_zip_bytes(data)
    if low.endswith(".kml"):
        return parse_kml_bytes(data)
    if low.endswith(".kmz"):
        return parse_kmz_bytes(data)
    if low.endswith(".geojson") or low.endswith(".json"):
        return parse_geojson_bytes(data)
    raise ValueError("Qo'llab-quvvatlanadigan formatlar: .dxf, .zip (SHP), .kml, .kmz, .geojson")


def build_geojson_bytes(features: list[dict[str, Any]]) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, indent=2).encode("utf-8")


def build_kml_bytes(features: list[dict[str, Any]], doc_name: str = "GeoKadastr_Export") -> bytes:
    ET.register_namespace("", "http://www.opengis.net/kml/2.2")
    kml_el = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    doc_el = ET.SubElement(kml_el, "Document")
    ET.SubElement(doc_el, "name").text = doc_name

    def fmt_pt(c: list[float]) -> str:
        return f"{c[0]},{c[1]},{c[2]}" if len(c) >= 3 else f"{c[0]},{c[1]}"

    def add_geom(parent: ET.Element, g: dict[str, Any]) -> None:
        gt = g.get("type")
        coords = g.get("coordinates")
        if gt == "Point":
            pt_el = ET.SubElement(parent, "Point")
            ET.SubElement(pt_el, "coordinates").text = fmt_pt(coords)
        elif gt == "LineString":
            ls_el = ET.SubElement(parent, "LineString")
            ET.SubElement(ls_el, "coordinates").text = " ".join(fmt_pt(c) for c in coords)
        elif gt == "Polygon":
            poly_el = ET.SubElement(parent, "Polygon")
            if coords:
                outer = ET.SubElement(poly_el, "outerBoundaryIs")
                lr = ET.SubElement(outer, "LinearRing")
                ET.SubElement(lr, "coordinates").text = " ".join(fmt_pt(c) for c in coords[0])
                for inner_ring in coords[1:]:
                    inner = ET.SubElement(poly_el, "innerBoundaryIs")
                    ilr = ET.SubElement(inner, "LinearRing")
                    ET.SubElement(ilr, "coordinates").text = " ".join(fmt_pt(c) for c in inner_ring)
        elif gt == "MultiPoint":
            mg = ET.SubElement(parent, "MultiGeometry")
            for c in coords:
                add_geom(mg, {"type": "Point", "coordinates": c})
        elif gt == "MultiLineString":
            mg = ET.SubElement(parent, "MultiGeometry")
            for line in coords:
                add_geom(mg, {"type": "LineString", "coordinates": line})
        elif gt == "MultiPolygon":
            mg = ET.SubElement(parent, "MultiGeometry")
            for poly in coords:
                add_geom(mg, {"type": "Polygon", "coordinates": poly})

    for idx, f in enumerate(features, start=1):
        g = f.get("geometry")
        if not g:
            continue
        props = f.get("properties") or {}
        name = str(props.get("name") or f"Feature_{idx}")
        pm = ET.SubElement(doc_el, "Placemark")
        ET.SubElement(pm, "name").text = name
        add_geom(pm, g)

    return ET.tostring(kml_el, encoding="utf-8", xml_declaration=True)


def build_kmz_bytes(features: list[dict[str, Any]], doc_name: str = "GeoKadastr_Export") -> bytes:
    kml_data = build_kml_bytes(features, doc_name=doc_name)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml_data)
    return out.getvalue()


def build_dxf_bytes(
    features: list[dict[str, Any]],
    target_crs: str = "wgs84",
    utm_zone: int = 42,
    utm_north: bool = True,
) -> bytes:
    doc = ezdxf.new(dxfversion="R2010")
    msp = doc.modelspace()

    def tx_pt(pt: list[float]) -> tuple[float, float]:
        lon, lat = float(pt[0]), float(pt[1])
        if target_crs == "utm":
            return wgs84_to_utm(lon, lat, utm_zone, utm_north)
        return lon, lat

    for f in features:
        g = f.get("geometry")
        if not g:
            continue
        props = f.get("properties") or {}
        layer = re.sub(r"[^A-Za-z0-9_]", "_", str(props.get("layer") or "GEOKADASTR"))[:31] or "GEOKADASTR"
        if layer not in doc.layers:
            doc.layers.add(layer)

        s_geom = shape(g)
        geoms = list(s_geom.geoms) if hasattr(s_geom, "geoms") else [s_geom]
        for sg in geoms:
            if isinstance(sg, Point):
                x, y = tx_pt([sg.x, sg.y])
                msp.add_point((x, y), dxfattribs={"layer": layer})
            elif isinstance(sg, LineString):
                pts = [tx_pt([c[0], c[1]]) for c in sg.coords]
                if len(pts) >= 2:
                    msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})
            elif isinstance(sg, Polygon):
                pts = [tx_pt([c[0], c[1]]) for c in sg.exterior.coords]
                if len(pts) >= 3:
                    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})

    with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        doc.saveas(tmp_path)
        with open(tmp_path, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def build_shp_zip_bytes(
    features: list[dict[str, Any]],
    base_name: str = "geokadastr_shp",
    target_crs: str = "wgs84",
    utm_zone: int = 42,
    utm_north: bool = True,
) -> bytes:
    def tx_pt(pt: list[float]) -> list[float]:
        lon, lat = float(pt[0]), float(pt[1])
        if target_crs == "utm":
            ux, uy = wgs84_to_utm(lon, lat, utm_zone, utm_north)
            return [ux, uy]
        return [lon, lat]

    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {
        "POINT": [],
        "POLYLINE": [],
        "POLYGON": [],
    }

    for f in features:
        g = f.get("geometry")
        if not g:
            continue
        props = dict(f.get("properties") or {})
        s_geom = shape(g)
        geoms = list(s_geom.geoms) if hasattr(s_geom, "geoms") else [s_geom]
        for sg in geoms:
            tg = _transform_coords(mapping(sg), lambda x, y: tx_pt([x, y]))
            if isinstance(sg, Point):
                grouped["POINT"].append((props, tg))
            elif isinstance(sg, LineString):
                grouped["POLYLINE"].append((props, tg))
            elif isinstance(sg, Polygon):
                grouped["POLYGON"].append((props, tg))

    prj_text = utm_prj(utm_zone, utm_north) if target_crs == "utm" else WGS84_PRJ
    active_types = [k for k, v in grouped.items() if v]
    if not active_types:
        raise ValueError("Shapefile yaratish uchun yaroqli geometriya topilmadi.")

    out_zip = io.BytesIO()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for g_key in active_types:
            items = grouped[g_key]
            suffix = "" if len(active_types) == 1 else f"_{g_key.lower()}"
            part_base = f"{base_name}{suffix}"

            shp_io = io.BytesIO()
            shx_io = io.BytesIO()
            dbf_io = io.BytesIO()

            shp_type = (
                shapefile.POINT
                if g_key == "POINT"
                else shapefile.POLYLINE
                if g_key == "POLYLINE"
                else shapefile.POLYGON
            )
            w = shapefile.Writer(shp=shp_io, shx=shx_io, dbf=dbf_io, shapeType=shp_type)
            w.field("NAME", "C", 80)
            w.field("LAYER", "C", 50)

            for idx, (props, tg) in enumerate(items, start=1):
                if g_key == "POINT":
                    c = tg["coordinates"]
                    w.point(float(c[0]), float(c[1]))
                elif g_key == "POLYLINE":
                    w.line([tg["coordinates"]])
                elif g_key == "POLYGON":
                    w.poly(tg["coordinates"])

                rec_name = str(props.get("name") or f"{g_key.title()}_{idx}")[:80]
                rec_layer = str(props.get("layer") or "0")[:50]
                w.record(NAME=rec_name, LAYER=rec_layer)

            w.close()

            zf.writestr(f"{part_base}.shp", shp_io.getvalue())
            zf.writestr(f"{part_base}.shx", shx_io.getvalue())
            zf.writestr(f"{part_base}.dbf", dbf_io.getvalue())
            zf.writestr(f"{part_base}.prj", prj_text.encode("utf-8"))
            zf.writestr(f"{part_base}.cpg", b"UTF-8")

    return out_zip.getvalue()


def build_csv_wkt_bytes(features: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "name", "layer", "geom_type", "wkt"])
    for idx, f in enumerate(features, start=1):
        g = f.get("geometry")
        if not g:
            continue
        props = f.get("properties") or {}
        sg = shape(g)
        writer.writerow(
            [
                idx,
                props.get("name") or f"Feature_{idx}",
                props.get("layer") or "",
                g.get("type") or "",
                sg.wkt,
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def convert_features(
    features: list[dict[str, Any]],
    target_fmt: str,
    source_crs: str = "wgs84",
    target_crs: str = "wgs84",
    utm_zone: int = 42,
    utm_north: bool = True,
    base_name: str = "geokadastr_converted",
) -> tuple[bytes, str, str]:
    if not features:
        raise ValueError("Fayldan hech qanday geometriya o'qilmadi.")

    wgs_feats = to_wgs84_features(
        features,
        source_crs=source_crs,
        utm_zone=utm_zone,
        utm_north=utm_north,
    )

    if target_crs == "utm" and source_crs != "utm":
        first_pt = shape(wgs_feats[0]["geometry"]).centroid
        utm_zone, utm_north = detect_utm_zone_from_coords(float(first_pt.x), float(first_pt.y))

    fmt = target_fmt.lower().strip()
    if fmt == "shp":
        data = build_shp_zip_bytes(
            wgs_feats,
            base_name=base_name,
            target_crs=target_crs,
            utm_zone=utm_zone,
            utm_north=utm_north,
        )
        return data, f"{base_name}.zip", "application/zip"
    if fmt == "kml":
        data = build_kml_bytes(wgs_feats, doc_name=base_name)
        return data, f"{base_name}.kml", "application/vnd.google-earth.kml+xml"
    if fmt == "kmz":
        data = build_kmz_bytes(wgs_feats, doc_name=base_name)
        return data, f"{base_name}.kmz", "application/vnd.google-earth.kmz"
    if fmt == "dxf":
        data = build_dxf_bytes(
            wgs_feats,
            target_crs=target_crs,
            utm_zone=utm_zone,
            utm_north=utm_north,
        )
        return data, f"{base_name}.dxf", "application/dxf"
    if fmt == "geojson":
        data = build_geojson_bytes(wgs_feats)
        return data, f"{base_name}.geojson", "application/geo+json"
    if fmt == "csv":
        data = build_csv_wkt_bytes(wgs_feats)
        return data, f"{base_name}.csv", "text/csv; charset=utf-8"

    raise ValueError(f"Noma'lum chiqish formati: {target_fmt}")
