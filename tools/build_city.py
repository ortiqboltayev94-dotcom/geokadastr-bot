"""Rebuild streamed GeoPoyga map from the Geofabrik Uzbekistan PBF."""

import gzip
import json
import math
import re
import sys
from pathlib import Path

import osmium
import shapely as sh
from shapely.geometry import LineString, Polygon, box
from shapely.ops import linemerge, polygonize

ROOT = Path(__file__).resolve().parents[1]
REGION = 2216724
SIZE = 2048
LAYERS = ("buildings", "roads", "parks", "water", "streams")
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


def region(source):
    members = set()
    for r in osmium.FileProcessor(source, osmium.osm.RELATION).with_filter(
        osmium.filter.IdFilter([REGION])
    ):
        members = {m.ref for m in r.members if m.type == "w" and m.role == "outer"}
    ways = {}
    for w in (
        osmium.FileProcessor(source)
        .with_locations("flex_mem")
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.IdFilter(list(members)))
    ):
        ways[w.id] = [
            (round((n.lon - 69.2797) * 83616, 3), round((41.3117 - n.lat) * 111100, 3))
            for n in w.nodes
        ]
    if not members or members != set(ways):
        raise ValueError("Incomplete Toshkent boundary")
    lines = linemerge(list(ways.values()))
    if not all(line.is_ring for line in sh.get_parts(lines)):
        raise ValueError("Unclosed border")
    return sh.union_all(list(polygonize(lines)))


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
                "aeroway",
            )
        )
    )
    for w in fp:
        if not w.nodes or not w.nodes[0].location.valid():
            continue
        n = w.nodes[0]
        if 68.99 < n.lon < 69.75 and 41.1 < n.lat < 41.53:
            yield w.id, dict(w.tags), [meters(q) for q in w.nodes if q.location.valid()]


def numeric(text):
    match = re.match(r"^(\d+(?:[.,]\d+)?)", text or "")
    return float(match[1].replace(",", ".")) if match else 0


def pack(geometry):
    return [round(a) for p in geometry.coords for a in p]


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def build(features, boundary):
    frame = boundary.buffer(570)
    sh.prepare(frame)
    chunks = {}
    counts = {k: 0 for k in LAYERS}
    overview = {k: [] for k in LAYERS[1:]}
    x0, z0, x1, z1 = frame.bounds
    for i in range(math.floor(x0 / SIZE), math.ceil(x1 / SIZE)):
        for j in range(math.floor(z0 / SIZE), math.ceil(z1 / SIZE)):
            if frame.intersects(
                box(i * SIZE, j * SIZE, (i + 1) * SIZE, (j + 1) * SIZE)
            ):
                chunks[i, j] = {k: [] for k in LAYERS}
    for ident, t, p in features:
        if len(p) < 2:
            continue
        x, z = p[0]
        if (x // SIZE, z // SIZE) not in chunks and len(p) < 5:
            continue
        if "building" in t:
            dest = chunks.get((x // SIZE, z // SIZE))
            if dest is None or len(p) < 4 or p[0] != p[-1] or t["building"] in SKIP:
                continue
            if not sh.intersects_xy(frame, x, z):
                continue
            poly = Polygon(p)
            area = poly.area
            if area < 48:
                continue
            poly = poly.simplify(1.0 if area > 210 else 1.5)
            if not poly.is_valid:
                continue
            height = numeric(t.get("height"))
            levels = numeric(t.get("building:levels"))
            source = 2 if height else (1 if levels else 0)
            h = (
                height
                or levels * 3.3
                or (5 if area < 140 else 7 if area < 240 else 12 if area < 650 else 19)
            )
            h = {878651866: 195, 325125766: 375, 31972619: 14}.get(ident, h)
            dest["buildings"].append(
                [round(min(375, max(3, h))), source, *pack(poly.exterior)[:-2]]
            )
            counts["buildings"] += 1
            continue
        if "highway" in t and t.get("tunnel") != "yes":
            width = ROAD.get(t["highway"].replace("_link", ""), 0)
            if width == 0:
                continue
            key = "roads"
        elif t.get("aeroway") in ("runway", "taxiway"):
            width = 52 if t["aeroway"] == "runway" else 17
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
                in (
                    "grass",
                    "forest",
                    "recreation_ground",
                    "orchard",
                    "meadow",
                    "farmland",
                )
                or t.get("leisure") in ("garden", "park", "pitch", "stadium")
                or t.get("natural") in ("wood", "grassland", "scrub")
            ):
                key = "parks"
            else:
                continue
            width = 0
        shape = LineString(p) if width else Polygon(p)
        if (
            not frame.intersects(shape)
            or (width and shape.length < 5)
            or (not width and shape.area < 105)
        ):
            continue
        shape = shape.simplify(1.6)
        entry = [width, *pack(shape)] if width else pack(shape.exterior)[:-2]
        if (width >= 10 and shape.length >= 45) or (not width and shape.area > 14000):
            reduced = shape.simplify(16)
            overview[key].append(
                [width, *pack(reduced)] if width else pack(reduced.exterior)[:-2]
            )
        ax, az, bx, bz = shape.bounds
        for i in range(math.floor((ax - 13) / SIZE), math.floor((bx + 13) / SIZE) + 1):
            for j in range(
                math.floor((az - 13) / SIZE), math.floor((bz + 13) / SIZE) + 1
            ):
                if (i, j) in chunks:
                    chunks[i, j][key].append(entry)
        counts[key] += 1

    root = ROOT / "frontend"
    tiles = root / "tiles"
    tiles.mkdir(exist_ok=True)
    manifest = {
        "size": SIZE,
        "bounds": [math.floor(x0), math.floor(z0), math.ceil(x1), math.ceil(z1)],
        "center": [69.2797, 41.3117],
        "region": REGION,
        "rings": [
            [[round(x, 1), round(z, 1)] for x, z in poly.exterior.coords]
            for poly in sh.get_parts(boundary)
        ],
        "area": round(boundary.area / 1e6, 2),
        "counts": counts,
        "index": {},
        "source": "© OpenStreetMap contributors, ODbL 1.0 https://opendatacommons.org/licenses/odbl/1-0/",
    }
    bundle = bytearray()
    group = 0
    for (i, j), data in sorted(chunks.items()):
        raw = gzip.compress(encode(data) + b"\n", compresslevel=7, mtime=0)
        if len(bundle) + len(raw) > 485000 and bundle:
            (tiles / f"{group}.ndjson.gz").write_bytes(bundle)
            group += 1
            bundle = bytearray()
        manifest["index"][f"{i}_{j}"] = [group, len(bundle), len(raw)]
        bundle.extend(raw)
    (tiles / f"{group}.ndjson.gz").write_bytes(bundle)
    (root / "region.json").write_bytes(encode(manifest))
    (root / "tashkent.json.gz").write_bytes(gzip.compress(encode(overview), mtime=0))
    print(counts, group + 1, len(chunks), manifest["area"])


if __name__ == "__main__":
    pbf = sys.argv[1]
    build(ways(pbf), region(pbf))
