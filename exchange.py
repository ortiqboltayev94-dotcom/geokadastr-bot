"""Bounded WGS84 vector interchange for Telegram."""

import io
import json
import zipfile
import tempfile
import csv
from pathlib import Path
import geopandas as gpd
import shapely as sh
import ezdxf

from defusedxml import ElementTree as xml
from safe_files import check_archive, unpack_shapes
from geo_converter import parse_dxf_bytes, build_kml_bytes
from survey import metric, gnss

MAX_BYTES = 5 * 1024 * 1024


def kml(raw):
    root = xml.fromstring(raw)
    rows = []

    def coords(node):
        return [
            tuple(map(float, s.split(",")[:2]))
            for s in node.findtext(".//{*}coordinates", "").split()
        ]

    for placemark in root.iterfind(".//{*}Placemark"):
        name = placemark.findtext("{*}name", "")
        for item in placemark.iter():
            tag = item.tag.split("}")[-1]
            if tag == "Point":
                geom = sh.Point(coords(item)[0])
            elif tag == "LineString":
                geom = sh.LineString(coords(item))
            elif tag == "Polygon":
                shell = coords(item.find("{*}outerBoundaryIs"))
                geom = sh.Polygon(
                    shell, [coords(h) for h in item.findall("{*}innerBoundaryIs")]
                )
            else:
                continue
            rows.append(dict(name=name, geometry=geom))
    if not rows:
        raise ValueError("KML")
    return gpd.GeoDataFrame(rows, crs=4326)


def read_vector(name, data, epsg=None):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("size")
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        frame = gnss(data)
    elif suffix in (".geojson", ".json"):
        obj = json.loads(data)
        if "crs" in obj:
            crs = obj["crs"]["properties"]["name"]
            if crs not in (
                "EPSG:4326",
                "urn:ogc:def:crs:EPSG::4326",
                "urn:ogc:def:crs:OGC:1.3:CRS84",
                "OGC:CRS84",
            ):
                raise ValueError("WGS84 only")
        features = obj["features"] if obj["type"] == "FeatureCollection" else [obj]
        if obj["type"] in (
            "Polygon",
            "MultiPolygon",
            "Point",
            "MultiPoint",
            "LineString",
            "MultiLineString",
        ):
            features = [{"type": "Feature", "geometry": obj, "properties": {}}]
        if not 1 <= len(features) <= 5000:
            raise ValueError("count")
        if any(
            f["type"] != "Feature" or "geometry" in (f.get("properties") or {})
            for f in features
        ):
            raise ValueError("features")
        frame = gpd.GeoDataFrame.from_features(features, crs=4326)
    elif suffix == ".dxf":
        if epsg not in (4326, 32640, 32641, 32642, 32643):
            raise ValueError("DXF requires CRS")
        frame = gpd.GeoDataFrame.from_features(parse_dxf_bytes(data), crs=epsg).to_crs(
            4326
        )
    elif suffix == ".kml":
        frame = kml(data)
    elif suffix == ".kmz":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            check_archive(z)
            (layer,) = [
                entry
                for entry in z.infolist()
                if entry.filename.lower().endswith(".kml")
            ]
            if layer.file_size > MAX_BYTES:
                raise ValueError("KML size")
            frame = kml(z.read(layer))
    elif suffix == ".zip":
        with tempfile.TemporaryDirectory() as folder:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                unpack_shapes(z, folder)
            (shp,) = [p for p in Path(folder).rglob("*") if p.suffix.lower() == ".shp"]
            if shp.read_bytes()[:4] != b"\x00\x00\x27\x0a":
                raise ValueError("SHP")
            frame = gpd.read_file(shp, engine="pyogrio", rows=5001)
            if frame.crs is None:
                raise ValueError("missing .prj")
            frame = frame.to_crs(4326)
    else:
        raise ValueError("format")
    if (
        frame.empty
        or len(frame) > 5000
        or frame.geometry.isna().any()
        or frame.is_empty.any()
        or sh.get_num_coordinates(frame.geometry).sum() > 100000
    ):
        raise ValueError("geometry")
    if not frame.geom_type.isin(
        [
            "Point",
            "LineString",
            "Polygon",
            "MultiPoint",
            "MultiLineString",
            "MultiPolygon",
        ]
    ).all():
        raise ValueError("geometry type")
    import numpy as np

    xy = sh.get_coordinates(frame.geometry)
    if not np.isfinite(xy).all() or (np.abs(xy) > [180, 90]).any():
        raise ValueError("range")
    return frame


def dxf(frame):
    doc = ezdxf.new("R2010", units=6)
    space = doc.modelspace()
    for _, row in frame.explode(index_parts=False).iterrows():
        geom = row.geometry
        if geom.geom_type == "Point":
            xyz = (
                geom.x,
                geom.y,
                float(row.get("h") or 0)
                if "lat" in row
                and "lon" in row
                and str(row.get("h")) not in ("nan", "None")
                else 0,
            )
            space.add_point(xyz)
            if "id" in row:
                space.add_text(
                    str(row.id)[:64], dxfattribs={"height": 0.3}
                ).set_placement(xyz)
        elif geom.geom_type == "LineString":
            space.add_lwpolyline([p[:2] for p in geom.coords])
        else:
            for ring in [geom.exterior, *geom.interiors]:
                space.add_lwpolyline(
                    [p[:2] for p in list(ring.coords)[:-1]], close=True
                )
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf8")


def export(frame, fmt):
    if not frame.is_valid.all():
        raise ValueError("invalid")
    wgs = frame.to_crs(4326)
    if fmt == "geojson":
        return "map.geojson", wgs.to_json(
            drop_id=True, ensure_ascii=False, allow_nan=False
        ).encode()
    if fmt == "dxf":
        utm = metric(frame)
        return f"map_EPSG{utm.crs.to_epsg()}.dxf", dxf(utm)
    if fmt == "csv":
        text = io.StringIO()
        writer = csv.writer(text)

        def safe(value):
            if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                return "'" + value
            return value

        writer.writerow(
            [*(safe(k) for k in wgs.columns.drop("geometry")), "WKT_EPSG4326"]
        )
        for _, row in wgs.iterrows():
            writer.writerow(
                [*(safe(v) for v in row.drop("geometry")), row.geometry.wkt]
            )
        return "map.csv", text.getvalue().encode("utf-8-sig")
    out = io.BytesIO()
    if fmt in ("kml", "kmz"):
        raw = build_kml_bytes(list(wgs.iterfeatures()))
        if fmt == "kml":
            return "map.kml", raw
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("doc.kml", raw)
        return "map.kmz", out.getvalue()
    if fmt == "shp":
        if wgs.geom_type.nunique() != 1:
            raise ValueError("mixed SHP")
        with tempfile.TemporaryDirectory() as folder:
            wgs.to_file(
                Path(folder) / "map.shp",
                driver="ESRI Shapefile",
                encoding="UTF-8",
                index=False,
            )
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                for file in Path(folder).iterdir():
                    z.write(file, file.name)
        return "map.zip", out.getvalue()
    raise ValueError("format")
