"""Build GeoPoyga's compact local map. Requires osmium and shapely, only at build time."""

import gzip
import json
import re
import sys
from pathlib import Path

import osmium
from shapely.geometry import LineString, Polygon, box

ROOT = Path(__file__).resolve().parents[1]
FRAME = box(-4800, -4810, 1900, 1700)
ROAD = {
    "motorway": 24,
    "trunk": 18,
    "primary": 15,
    "secondary": 12,
    "tertiary": 10,
    "residential": 7,
    "unclassified": 7,
    "living_street": 5,
    "service": 4,
    "pedestrian": 5,
    "footway": 2,
    "path": 2,
    "cycleway": 2,
}
SKIP = {"roof", "garages", "garage", "shed", "carport", "construction", "ruins", "no"}


def meters(p):
    return round((p.lon - 69.2797) * 83616), round((41.3117 - p.lat) * 111100)


def ways(source):
    fp = (
        osmium.FileProcessor(source)
        .with_locations("flex_mem")
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(
            osmium.filter.KeyFilter(
                "highway",
                "building",
                "natural",
                "landuse",
                "leisure",
                "waterway",
                "water",
            )
        )
    )
    for w in fp:
        if not w.nodes or not w.nodes[0].location.valid():
            continue
        n = w.nodes[0]
        if 69.213 < n.lon < 69.306 and 41.291 < n.lat < 41.357:
            yield w.id, dict(w.tags), [meters(q) for q in w.nodes if q.location.valid()]


def numeric(text):
    match = re.match(r"^(\d+(?:[.,]\d+)?)", text or "")
    return float(match[1].replace(",", ".")) if match else 0


def pack(geometry):
    return [round(a) for p in geometry.coords for a in p]


def build(features):
    city = {
        "buildings": [],
        "roads": [],
        "parks": [],
        "water": [],
        "streams": [],
        "source": "© OpenStreetMap contributors, ODbL 1.0 https://opendatacommons.org/licenses/odbl/1-0/",
        "center": [69.2797, 41.3117],
        "bounds": list(FRAME.bounds),
    }
    for ident, t, p in features:
        if len(p) < 2:
            continue
        x, z = p[0]
        far = z < -1500 and (x < -1200 or x > 1350) or x < -3500 or z > 1100
        if "building" in t:
            if len(p) < 4 or p[0] != p[-1] or t["building"] in SKIP:
                continue
            poly = Polygon(p)
            if not FRAME.intersects(poly) or poly.area < (320 if far else 78):
                continue
            poly = poly.simplify(1.7 if far else 1.1)
            if not poly.is_valid:
                continue
            height = numeric(t.get("height"))
            levels = numeric(t.get("building:levels"))
            source = 2 if height else (1 if levels else 0)
            h = (
                height
                or levels * 3.3
                or (6 if poly.area < 190 else (12 if poly.area < 650 else 19))
            )
            if ident == 878651866:
                h = 195
            if ident == 325125766:
                h = 375
            if ident == 31972619:
                h = 14
            city["buildings"].append(
                [round(min(375, max(3, h))), source, *pack(poly.exterior)[:-2]]
            )
            continue
        if "highway" in t and t.get("tunnel") != "yes":
            width = ROAD.get(t["highway"].replace("_link", ""), 0)
            if width == 0 or (width <= 4 and far):
                continue
            key = "roads"
        elif t.get("waterway") in ("stream", "river", "canal", "ditch", "drain"):
            width = {"river": 26, "canal": 16, "stream": 6}.get(t["waterway"], 3)
            key = "streams"
        else:
            if len(p) < 4 or p[0] != p[-1]:
                continue
            if (
                t.get("natural") == "water"
                or t.get("waterway") == "riverbank"
                or "water" in t
            ):
                key = "water"
            elif (
                t.get("landuse")
                in ("grass", "forest", "recreation_ground", "orchard", "meadow")
                or t.get("leisure") in ("garden", "park", "pitch", "stadium")
                or t.get("natural") in ("wood", "grassland", "scrub")
            ):
                key = "parks"
            else:
                continue
            poly = Polygon(p)
            if poly.area > 110 and FRAME.intersects(poly):
                city[key].append(pack(poly.simplify(1.8).exterior)[:-2])
            continue
        path = LineString(p).simplify(1.4)
        if path.length >= 5 and FRAME.intersects(path):
            city[key].append([width, *pack(path)])
    return city


if __name__ == "__main__":
    data = build(ways(sys.argv[1]))
    target = ROOT / "frontend/tashkent.json.gz"
    target.write_bytes(
        gzip.compress(
            json.dumps(data, separators=(",", ":")).encode(), compresslevel=9, mtime=0
        )
    )
    print({k: len(v) for k, v in data.items()})
