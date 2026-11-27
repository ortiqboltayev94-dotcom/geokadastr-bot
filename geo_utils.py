import os
import re
import time
import math
import base64
import zipfile
import requests
import ezdxf
import pandas as pd
import geopandas as gpd
from io import BytesIO
from datetime import datetime
from urllib.parse import quote
from PIL import Image, ImageDraw, ImageFont
from pyproj import Transformer
from geographiclib.geodesic import Geodesic
from shapely.geometry import Polygon, Point, box
from geopy.geocoders import Nominatim
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH


# ==============================================================================
# 1. KOORDINATA TIZIMLARI VA GEODEZIK HISOB-KITOBLAR (WGS84 / DMS / UTM / SK-42)
# ==============================================================================

def get_zones_by_lon(lon: float) -> dict:
    """Uzunlik (Longitude) bo'yicha O'zbekiston uchun UTM va SK-42 zonalarini aniqlaydi."""
    if lon < 66.0:
        return {
            "utm_epsg": "EPSG:32641",
            "utm_name": "UTM Zone 41N",
            "sk42_epsg": "EPSG:28411",
            "sk42_name": "SK-42 (11-zona)"
        }
    return {
        "utm_epsg": "EPSG:32642",
        "utm_name": "UTM Zone 42N",
        "sk42_epsg": "EPSG:28412",
        "sk42_name": "SK-42 (12-zona)"
    }


def convert_wgs_to_all(lat: float, lon: float) -> dict:
    """WGS84 (Lat, Lon) ni UTM va SK-42 (Gauss-Kryuger) koordinatalariga o'giradi."""
    zones = get_zones_by_lon(lon)
    t_utm = Transformer.from_crs("EPSG:4326", zones["utm_epsg"], always_xy=True)
    utm_x, utm_y = t_utm.transform(lon, lat)

    t_sk42 = Transformer.from_crs("EPSG:4326", zones["sk42_epsg"], always_xy=True)
    sk_y_east, sk_x_north = t_sk42.transform(lon, lat)

    return {
        "lat": lat, "lon": lon,
        "utm_name": zones["utm_name"], "utm_x": utm_x, "utm_y": utm_y,
        "sk42_name": zones["sk42_name"], "sk42_x": sk_x_north, "sk42_y": sk_y_east
    }


def convert_metric_to_wgs(x: float, y: float, system: str = "utm", zone: int = 42) -> tuple[float, float]:
    """Metrik koordinatalarni (UTM yoki SK-42) WGS84 (Lat, Lon) ga qaytaradi."""
    if system.lower() == "utm":
        transformer = Transformer.from_crs(f"EPSG:326{zone}", "EPSG:4326", always_xy=True)
        lon, lat = transformer.transform(x, y)
    else:
        transformer = Transformer.from_crs(f"EPSG:284{zone - 30}", "EPSG:4326", always_xy=True)
        lon, lat = transformer.transform(y, x)
    return lat, lon


def dd_to_dms(deg: float, is_lat: bool = True) -> str:
    """O'nlik gradusni Gradus-Minut-Sekund (DMS) formatiga o'tkazadi."""
    direction = ('N' if deg >= 0 else 'S') if is_lat else ('E' if deg >= 0 else 'W')
    deg = abs(deg)
    d = int(deg)
    m_float = (deg - d) * 60
    m = int(m_float)
    s = (m_float - m) * 60
    return f"{d}°{m:02d}'{s:05.2f}\"{direction}"


def parse_dms_or_dd(text: str) -> tuple[float, float]:
    """O'nlik gradus yoki DMS matnidan (Lat, Lon) juftligini ajratib oladi."""
    clean = text.strip()
    if "°" not in clean and "'" not in clean:
        parts = [p.strip() for p in re.split(r'[,\s;]+', clean) if p.strip()]
        if len(parts) == 2:
            return float(parts[0]), float(parts[1])

    pattern = r'(\d+)[°\s]+(\d+)[\'\s]+([\d.]+)[\"”\s]*([NSEWnsew]?)'
    matches = re.findall(pattern, clean)
    if len(matches) == 2:
        coords = []
        for d, m, s, hemi in matches:
            val = float(d) + float(m) / 60.0 + float(s) / 3600.0
            if hemi.upper() in ('S', 'W'):
                val = -val
            coords.append(val)
        return coords[0], coords[1]
    raise ValueError("Koordinata formati noto'g'ri.")


def calc_distance_azimuth(lat1: float, lon1: float, lat2: float, lon2: float) -> dict:
    """WGS84 ellipsoidi bo'yicha aniq geodezik masofa, to'g'ri va teskari azimutni hisoblaydi."""
    geod = Geodesic.WGS84
    g = geod.Inverse(lat1, lon1, lat2, lon2)
    az1 = g['azi1'] if g['azi1'] >= 0 else g['azi1'] + 360
    az2 = g['azi2'] if g['azi2'] >= 0 else g['azi2'] + 360
    return {
        "distance_m": g['s12'],
        "distance_km": g['s12'] / 1000.0,
        "forward_azimuth": az1,
        "back_azimuth": az2
    }


# ==============================================================================
# 2. POLIGON, AUTOCAD DXF, WORD VEDOMOST, EXCEL VA GNSS/RTK QAYTA ISHLASH
# ==============================================================================

def build_polygon_and_dxf(points_latlon: list[tuple[float, float]], file_path: str) -> dict:
    """Burchak koordinatalaridan yopiq poligon, maydon/perimetr va AutoCAD DXF chizma yaratadi."""
    lonlat_pts = [(lon, lat) for lat, lon in points_latlon]
    poly = Polygon(lonlat_pts)
    if not poly.is_valid:
        poly = poly.buffer(0)

    center_lon = poly.centroid.x
    zones = get_zones_by_lon(center_lon)

    gdf = gpd.GeoDataFrame(index=[0], crs="EPSG:4326", geometry=[poly])
    gdf_utm = gdf.to_crs(zones["utm_epsg"])

    area_sqm = gdf_utm.geometry.area.sum()
    perimeter_m = gdf_utm.geometry.length.sum()

    doc = ezdxf.new('R2010')
    msp = doc.modelspace()
    doc.layers.add("CHEGARA", color=1)
    doc.layers.add("BURCHAK_NUQTALAR", color=3)

    utm_coords = list(gdf_utm.geometry.iloc[0].exterior.coords)
    msp.add_lwpolyline(utm_coords, close=True, dxfattribs={'layer': 'CHEGARA', 'color': 1})

    for idx, (x, y) in enumerate(utm_coords[:-1], start=1):
        msp.add_circle((x, y), radius=0.5, dxfattribs={'layer': 'BURCHAK_NUQTALAR', 'color': 3})
        msp.add_text(
            f"N{idx}",
            dxfattribs={'layer': 'BURCHAK_NUQTALAR', 'height': 1.2, 'color': 2}
        ).set_placement((x + 0.7, y + 0.7))

    doc.saveas(file_path)

    return {
        "area_sqm": area_sqm,
        "area_sotix": area_sqm / 100.0,
        "area_ha": area_sqm / 10000.0,
        "perimeter_m": perimeter_m,
        "utm_name": zones["utm_name"],
        "points_count": len(points_latlon),
        "gdf": gdf
    }


def process_excel_batch(input_path: str, output_path: str) -> int:
    """Excel jadvalidagi Lat/Lon ustunlarini ommaviy UTM va SK-42 ga o'giradi."""
    df = pd.read_excel(input_path)
    cols_lower = {c.lower().strip(): c for c in df.columns}
    lat_col = next((cols_lower[k] for k in ['lat', 'latitude', 'kenglik', 'y'] if k in cols_lower), df.columns[0])
    lon_col = next((cols_lower[k] for k in ['lon', 'lng', 'longitude', 'uzunlik', 'x'] if k in cols_lower), df.columns[1])

    utm_x_list, utm_y_list, sk_x_list, sk_y_list, zone_list = [], [], [], [], []
    for _, row in df.iterrows():
        res = convert_wgs_to_all(float(row[lat_col]), float(row[lon_col]))
        utm_x_list.append(round(res['utm_x'], 3))
        utm_y_list.append(round(res['utm_y'], 3))
        sk_x_list.append(round(res['sk42_x'], 3))
        sk_y_list.append(round(res['sk42_y'], 3))
        zone_list.append(res['utm_name'])

    df['Proyeksiya'] = zone_list
    df['UTM_X_Easting'] = utm_x_list
    df['UTM_Y_Northing'] = utm_y_list
    df['SK42_X_Shimol'] = sk_x_list
    df['SK42_Y_Sharq'] = sk_y_list
    df.to_excel(output_path, index=False)
    return len(df)


def generate_word_vedomost(gdf: gpd.GeoDataFrame, docx_path: str):
    """Rasmiy Word (.docx) formatida koordinatalar katalogi (Vedomost) tayyorlaydi."""
    if gdf.crs is None:
        gdf.set_crs("EPSG:4326", inplace=True)
    else:
        gdf = gdf.to_crs("EPSG:4326")

    poly = gdf.geometry.iloc[0]
    if poly.geom_type == 'MultiPolygon':
        poly = list(poly.geoms)[0]

    zones = get_zones_by_lon(poly.centroid.x)
    gdf_utm = gdf.to_crs(zones["utm_epsg"])
    gdf_sk42 = gdf.to_crs(zones["sk42_epsg"])

    area_sqm = gdf_utm.geometry.area.sum()
    perimeter_m = gdf_utm.geometry.length.sum()

    wgs_coords = list(poly.exterior.coords)[:-1]
    utm_coords = list(gdf_utm.geometry.iloc[0].exterior.coords)[:-1]
    sk_coords = list(gdf_sk42.geometry.iloc[0].exterior.coords)[:-1]

    doc = Document()
    title = doc.add_heading("YER UCHASTKASI BURCHAK NUQTALARI KATALOGI (VEDOMOST)", level=1)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    p_info = doc.add_paragraph()
    p_info.add_run("Koordinata tizimi: ").bold = True
    p_info.add_run(f"{zones['utm_name']} / {zones['sk42_name']}\n")
    p_info.add_run("Umumiy maydon: ").bold = True
    p_info.add_run(f"{area_sqm:,.2f} m² ({area_sqm/100:,.2f} sotix | {area_sqm/10000:,.4f} ga)\n")
    p_info.add_run("Perimetri: ").bold = True
    p_info.add_run(f"{perimeter_m:,.2f} m")

    table = doc.add_table(rows=1, cols=7)
    table.style = 'Table Grid'
    headers = ["№", "WGS84 Lat", "WGS84 Lon", "UTM X (m)", "UTM Y (m)", "SK-42 X (m)", "Tomon (m)"]
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        cell.paragraphs[0].runs[0].bold = True

    n = len(wgs_coords)
    for i in range(n):
        lon, lat = wgs_coords[i]
        ux, uy = utm_coords[i]
        sky, skx = sk_coords[i]
        next_lon, next_lat = wgs_coords[(i + 1) % n]
        dist = calc_distance_azimuth(lat, lon, next_lat, next_lon)['distance_m']

        row_cells = table.add_row().cells
        row_cells[0].text = f"N{i+1}"
        row_cells[1].text = f"{lat:.6f}"
        row_cells[2].text = f"{lon:.6f}"
        row_cells[3].text = f"{ux:.2f}"
        row_cells[4].text = f"{uy:.2f}"
        row_cells[5].text = f"{skx:.2f}"
        row_cells[6].text = f"{dist:.2f}"

    doc.add_paragraph("\nHujjat GeoKadastr Pro (@kadastr_geo_bot) tizimida avtomatik shakllantirildi.")
    doc.save(docx_path)


def read_any_spatial_file(file_path: str, temp_dir: str) -> gpd.GeoDataFrame:
    """Shapefile (.zip), GeoJSON, KML va GPX fayllarni o'qiydi."""
    lower = file_path.lower()
    if lower.endswith('.zip'):
        with zipfile.ZipFile(file_path, 'r') as z:
            z.extractall(temp_dir)
        for root, _, files in os.walk(temp_dir):
            for f in files:
                if f.lower().endswith('.shp'):
                    return gpd.read_file(os.path.join(root, f))
        raise ValueError("ZIP arxiv ichidan .shp fayl topilmadi.")
    elif lower.endswith('.kml'):
        return gpd.read_file(file_path, driver='KML')
    elif lower.endswith('.gpx'):
        return gpd.read_file(file_path, layer='tracks')
    return gpd.read_file(file_path)


def create_buffer_zone(lat: float, lon: float, radius_m: float, geojson_path: str, dxf_path: str) -> dict:
    """Nuqta atrofida aniq metrli bufer (muhofaza) zonasi yaratadi."""
    zones = get_zones_by_lon(lon)
    gdf_pt = gpd.GeoDataFrame(index=[0], crs="EPSG:4326", geometry=[Point(lon, lat)])
    gdf_utm = gdf_pt.to_crs(zones["utm_epsg"])
    gdf_utm['geometry'] = gdf_utm.geometry.buffer(radius_m, resolution=64)

    area_sqm = gdf_utm.geometry.area.sum()
    gdf_wgs = gdf_utm.to_crs("EPSG:4326")
    gdf_wgs.to_file(geojson_path, driver="GeoJSON")

    doc = ezdxf.new('R2010')
    msp = doc.modelspace()
    coords = list(gdf_utm.geometry.iloc[0].exterior.coords)
    msp.add_lwpolyline(coords, close=True, dxfattribs={'color': 5})
    doc.saveas(dxf_path)

    return {
        "area_sqm": area_sqm,
        "area_ha": area_sqm / 10000.0,
        "utm_name": zones["utm_name"]
    }


def process_rtk_survey_file(in_path: str, out_dxf: str, out_xlsx: str) -> dict:
    """GNSS/RTK (LandStar, Trimble, Leica CSV/TXT/DAT) faylini qatlamli AutoCAD DXF va Excelga o'giradi."""
    rows = []
    with open(in_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in re.split(r"[,;\t]+", line) if p.strip()]
            if len(parts) < 3:
                continue
            try:
                name = parts[0]
                v1 = float(parts[1])
                v2 = float(parts[2])
                z_val = float(parts[3]) if len(parts) > 3 and re.match(r"^-?\d+(\.\d+)?$", parts[3]) else 0.0
                code = parts[4] if len(parts) > 4 else (parts[3] if len(parts) > 3 and z_val == 0.0 else "NUQTA")
            except ValueError:
                try:
                    v1 = float(parts[0])
                    v2 = float(parts[1])
                    name = f"P{len(rows)+1}"
                    z_val = float(parts[2]) if len(parts) > 2 else 0.0
                    code = parts[3] if len(parts) > 3 else "NUQTA"
                except ValueError:
                    continue

            if -90 <= v1 <= 90 and -180 <= v2 <= 180:
                conv = convert_wgs_to_all(v1, v2)
                lat, lon = v1, v2
                utm_x, utm_y = conv["utm_x"], conv["utm_y"]
            else:
                if v1 > 1000000:
                    utm_x, utm_y = v1, v2
                else:
                    utm_x, utm_y = v2, v1
                lat, lon = convert_metric_to_wgs(utm_x, utm_y, "utm", 42)

            rows.append({
                "Nuqta": name, "Lat": round(lat, 7), "Lon": round(lon, 7),
                "UTM_X_North": round(utm_x, 3), "UTM_Y_East": round(utm_y, 3),
                "Balandlik_Z": round(z_val, 3), "Kod": code.upper()
            })

    if not rows:
        raise ValueError("Fayldan koordinatalar topilmadi! Format: Nuqta, Lat/X, Lon/Y, Z, Kod")

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    codes = set(r["Kod"] for r in rows)
    for idx, c in enumerate(codes):
        if c not in doc.layers:
            doc.layers.add(c, color=(idx % 7) + 1)

    for r in rows:
        x_cad, y_cad, z_cad = r["UTM_Y_East"], r["UTM_X_North"], r["Balandlik_Z"]
        msp.add_point((x_cad, y_cad, z_cad), dxfattribs={"layer": r["Kod"]})
        msp.add_text(
            f"{r['Nuqta']} ({r['Kod']})",
            dxfattribs={"layer": r["Kod"], "height": 0.8}
        ).set_placement((x_cad + 0.4, y_cad + 0.4))

    doc.saveas(out_dxf)
    pd.DataFrame(rows).to_excel(out_xlsx, index=False)
    return {"count": len(rows), "layers": list(codes)}


def split_polygon_equal_parts(pts: list[tuple[float, float]], num_parts: int, out_dxf: str) -> dict:
    """Poligonni teng maydonli N ta qismga ajratadi va AutoCAD DXF fayl yaratadi."""
    if num_parts < 2 or num_parts > 20:
        raise ValueError("Bo'laklar soni 2 dan 20 gacha bo'lishi kerak.")

    poly_wgs = Polygon([(lon, lat) for lat, lon in pts])
    if not poly_wgs.is_valid:
        poly_wgs = poly_wgs.buffer(0)

    zones = get_zones_by_lon(poly_wgs.centroid.x)
    gdf_wgs = gpd.GeoDataFrame(geometry=[poly_wgs], crs="EPSG:4326")
    gdf_utm = gdf_wgs.to_crs(zones["utm_epsg"])
    poly_utm = gdf_utm.geometry.iloc[0]

    total_area = poly_utm.area
    target_area = total_area / num_parts
    minx, miny, maxx, maxy = poly_utm.bounds

    parts_utm = []
    remaining = poly_utm

    for _ in range(num_parts - 1):
        low, high = minx, maxx
        best_cut = minx
        for _ in range(45):
            mid = (low + high) / 2.0
            blade = box(minx - 10, miny - 10, mid, maxy + 10)
            if remaining.intersection(blade).area < target_area:
                low = mid
            else:
                high = mid
            best_cut = mid

        blade = box(minx - 10, miny - 10, best_cut, maxy + 10)
        parts_utm.append(remaining.intersection(blade))
        remaining = remaining.difference(blade)
        minx = best_cut

    parts_utm.append(remaining)

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    part_summaries = []

    for idx, geom_utm in enumerate(parts_utm, start=1):
        layer_name = f"QISM_{idx}"
        doc.layers.add(layer_name, color=idx)
        if geom_utm.geom_type == "MultiPolygon":
            geom_utm = max(geom_utm.geoms, key=lambda g: g.area)
        coords = list(geom_utm.exterior.coords)
        msp.add_lwpolyline(coords, close=True, dxfattribs={"layer": layer_name})
        c_pt = geom_utm.centroid
        msp.add_text(
            f"#{idx}: {geom_utm.area:.1f} m2",
            dxfattribs={"layer": layer_name, "height": 1.2}
        ).set_placement((c_pt.x, c_pt.y))

        part_summaries.append({
            "part": idx,
            "area_sqm": geom_utm.area,
            "area_sotix": geom_utm.area / 100.0
        })

    doc.saveas(out_dxf)
    return {
        "total_sqm": total_area,
        "parts": part_summaries,
        "utm_name": zones["utm_name"]
    }


# ==============================================================================
# 3. KOSMIK XARITA, GEOTAG FOTO SHTAMP, RELYEF BALANDLIGI VA MANZIL
# ==============================================================================

def render_satellite_map(lat: float, lon: float, polygon_coords: list = None) -> BytesIO:
    """Google Hybrid (Kosmik surat + yo'llar va joy nomlari) ni yuklab poligon yoki nuqtani chizadi."""
    zoom = 17
    if polygon_coords and len(polygon_coords) >= 3:
        lats = [p[0] for p in polygon_coords]
        lons = [p[1] for p in polygon_coords]
        lat = sum(lats) / len(lats)
        lon = sum(lons) / len(lons)
        span = max(max(lats) - min(lats), max(lons) - min(lons))
        if span > 0.05:
            zoom = 13
        elif span > 0.01:
            zoom = 15
        elif span > 0.003:
            zoom = 16

    def deg2num(lt, ln, zm):
        lat_rad = math.radians(lt)
        n = 2.0 ** zm
        xtile = (ln + 180.0) / 360.0 * n
        ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
        return xtile, ytile

    cx, cy = deg2num(lat, lon, zoom)
    center_tx, center_ty = int(cx), int(cy)

    grid_size = 3
    tile_px = 256
    canvas = Image.new("RGB", (grid_size * tile_px, grid_size * tile_px), (230, 230, 230))
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    for dx in range(-1, 2):
        for dy in range(-1, 2):
            tx = center_tx + dx
            ty = center_ty + dy
            url = f"https://mt1.google.com/vt/lyrs=y&x={tx}&y={ty}&z={zoom}"
            try:
                r = requests.get(url, headers=headers, timeout=5)
                if r.status_code == 200:
                    tile_img = Image.open(BytesIO(r.content)).convert("RGB")
                    canvas.paste(tile_img, ((dx + 1) * tile_px, (dy + 1) * tile_px))
            except Exception:
                pass

    draw = ImageDraw.Draw(canvas, "RGBA")

    def to_pixel(lt, ln):
        x_f, y_f = deg2num(lt, ln, zoom)
        px = (x_f - (center_tx - 1)) * tile_px
        py = (y_f - (center_ty - 1)) * tile_px
        return (px, py)

    if polygon_coords and len(polygon_coords) >= 3:
        pts_px = [to_pixel(p[0], p[1]) for p in polygon_coords]
        draw.polygon(pts_px, fill=(255, 190, 11, 80), outline=(255, 0, 110, 255))
        draw.line(pts_px + [pts_px[0]], fill=(255, 0, 110, 255), width=4)
    else:
        px, py = to_pixel(lat, lon)
        draw.ellipse((px - 10, py - 10, px + 10, py + 10), fill=(255, 0, 85, 230), outline=(255, 255, 255, 255), width=3)

    mx, my = to_pixel(lat, lon)
    left = max(0, min(canvas.width - 700, int(mx - 350)))
    top = max(0, min(canvas.height - 500, int(my - 250)))
    cropped = canvas.crop((left, top, left + 700, top + 500))

    bio = BytesIO()
    cropped.save(bio, format="PNG")
    bio.seek(0)
    return bio


def get_address_and_elevation(lat: float, lon: float) -> dict:
    """Reverse Geocoding (manzil) va 2 bosqichli DEM (Open-Meteo + OpenTopoData SRTM) orqali balandlikni aniqlaydi."""
    address = "Aniqlanmadi"
    try:
        geolocator = Nominatim(user_agent="geokadastr_pro_bot_uz_v3")
        loc = geolocator.reverse((lat, lon), language="uz", timeout=6)
        if loc and loc.address:
            address = loc.address
    except Exception:
        pass

    elevation = None
    # 1-manba: Open-Meteo Elevation API
    try:
        resp = requests.get(
            f"https://api.open-meteo.com/v1/elevation?latitude={lat}&longitude={lon}",
            timeout=6
        )
        if resp.status_code == 200:
            val = resp.json().get("elevation", [None])[0]
            if val is not None:
                elevation = round(float(val), 1)
    except Exception:
        pass

    # 2-manba (zaxira): OpenTopoData SRTM 30m DEM
    if elevation is None:
        try:
            resp2 = requests.get(
                f"https://api.opentopodata.org/v1/srtm30m?locations={lat},{lon}",
                timeout=6
            )
            if resp2.status_code == 200:
                res_list = resp2.json().get("results", [])
                if res_list and res_list[0].get("elevation") is not None:
                    elevation = round(float(res_list[0]["elevation"]), 1)
        except Exception:
            pass

    return {"address": address, "elevation_m": elevation}


def geocode_text_address(query: str) -> tuple[float, float, str]:
    """Matnli manzildan koordinata topadi."""
    geolocator = Nominatim(user_agent="geokadastr_pro_bot_uz_v3")
    loc = geolocator.geocode(query, timeout=6)
    if not loc:
        raise ValueError("Manzil topilmadi.")
    return loc.latitude, loc.longitude, loc.address


def stamp_geotag_photo(photo_bytes: bytes, lat: float, lon: float) -> BytesIO:
    """Rasm burchagiga rasmiy kadastr GPS shtampi (koordinata, yer toifasi, manzil, vaqt) tushiradi."""
    img = Image.open(BytesIO(photo_bytes)).convert("RGBA")
    w, h = img.size

    conv = convert_wgs_to_all(lat, lon)
    addr_elev = get_address_and_elevation(lat, lon)
    land_info = detect_land_category(lat, lon)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    box_h = max(170, int(h * 0.22))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle([(0, h - box_h), (w, h)], fill=(15, 23, 42, 210))
    draw.rectangle([(0, h - box_h), (w, h - box_h + 5)], fill=(16, 185, 129, 255))

    font_size = max(16, int(box_h * 0.13))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
    except Exception:
        font = ImageFont.load_default()

    lines = [
        f"GEOKADASTR PRO (@kadastr_geo_bot) | {now_str}",
        f"WGS84: {lat:.6f}, {lon:.6f}  |  {conv['utm_name']}: X={conv['utm_x']:.1f}, Y={conv['utm_y']:.1f}",
        f"Yer toifasi: {land_info['category']} ({land_info['sub_type']})",
        f"Manzil: {addr_elev['address'][:75]}"
    ]

    y_cursor = h - box_h + int(box_h * 0.10)
    for line in lines:
        draw.text((24, y_cursor), line, fill=(255, 255, 255, 255), font=font)
        y_cursor += int(font_size * 1.45)

    out_img = Image.alpha_composite(img, overlay).convert("RGB")
    out_bio = BytesIO()
    out_img.save(out_bio, format="JPEG", quality=92)
    out_bio.seek(0)
    return out_bio


# ==============================================================================
# 4. YER TOIFASI, QIZIL CHIZIQ MUHOFAZA ZONALARI VA KADASTR DEKODERI
# ==============================================================================

LAND_CATEGORY_UZ = {
    "farmland": ("🌾 Qishloq xo'jaligi yerlari", "Haydaladigan ekin yeri (Sug'oriladigan / lalmi)"),
    "orchard": ("🌾 Qishloq xo'jaligi yerlari", "Bog'dorchilik (ko'p yillik daraxtzor)"),
    "vineyard": ("🌾 Qishloq xo'jaligi yerlari", "Uzumzor"),
    "meadow": ("🌾 Qishloq xo'jaligi yerlari", "Yaylov va pichanzor"),
    "farmyard": ("🌾 Qishloq xo'jaligi yerlari", "Qishloq xo'jaligi ishlab chiqarish hududi"),
    "allotments": ("🌾 Qishloq xo'jaligi yerlari", "Tomorqa / bog'dorchilik uchastkasi"),
    "residential": ("🏠 Aholi punktlari (Turar-joy)", "Turar-joy zonasi (Mahalla / uy-joy)"),
    "apartments": ("🏠 Aholi punktlari (Turar-joy)", "Ko'p qavatli turar-joy binosi"),
    "house": ("🏠 Aholi punktlari (Turar-joy)", "Yakka tartibdagi turar-joy (Hovli)"),
    "detached": ("🏠 Aholi punktlari (Turar-joy)", "Yakka tartibdagi turar-joy"),
    "commercial": ("🏢 Noturar-joy (Tijorat)", "Savdo, ofis va xizmat ko'rsatish hududi"),
    "retail": ("🏢 Noturar-joy (Tijorat)", "Savdo va bozor hududi (Noturar)"),
    "office": ("🏢 Noturar-joy (Tijorat)", "Ma'muriy / ofis binosi (Noturar)"),
    "school": ("🏫 Ijtimoiy soha (Noturar)", "Ta'lim muassasasi (Maktab / bog'cha)"),
    "kindergarten": ("🏫 Ijtimoiy soha (Noturar)", "Maktabgacha ta'lim muassasasi (Noturar)"),
    "hospital": ("🏥 Ijtimoiy soha (Noturar)", "Tibbiyot muassasasi (Noturar)"),
    "public": ("🏛 Davlat / Jamoat binosi (Noturar)", "Davlat yoki jamoat tashkiloti"),
    "mosque": ("🕌 Diniy / Jamoat binosi (Noturar)", "Masjid / ziyoratgoh"),
    "industrial": ("🏭 Sanoat va ishlab chiqarish (Noturar)", "Sanoat / omborxona zonasi"),
    "warehouse": ("🏭 Sanoat va ishlab chiqarish (Noturar)", "Omborxona (Noturar)"),
    "construction": ("🚧 Qurilish ostidagi yerlar", "Yangi qurilish maydoni"),
    "forest": ("🌲 O'rmon fondi yerlari", "O'rmon va daraxtzorlar"),
    "water": ("💧 Suv fondi yerlari", "Daryo, kanal, ariq yoki suv ombori"),
    "riverbank": ("💧 Suv fondi yerlari", "Daryo o'zani va sohil bo'yi hududi"),
    "park": ("🌳 Umumiy foydalanishdagi yerlar", "Istirohat bog'i / yashil hudud"),
    "cemetery": ("🕌 Umumiy foydalanishdagi yerlar", "Qabriston hududi"),
}


def detect_land_category(lat: float, lon: float) -> dict:
    """Jonli Overpass API orqali nuqtaning ma'muriy hududi (Viloyat/Tuman/Mahalla) va yer toifasini aniqlaydi."""
    query = f"""
    [out:json][timeout:14];
    is_in({lat},{lon})->.a;
    (
      relation.a["boundary"="administrative"];
      way(around:45,{lat},{lon})["landuse"];
      relation(around:45,{lat},{lon})["landuse"];
      way(around:20,{lat},{lon})["building"];
      way(around:20,{lat},{lon})["amenity"];
      way(around:60,{lat},{lon})["natural"="water"];
      way(around:60,{lat},{lon})["waterway"];
      way(around:40,{lat},{lon})["boundary"="protected_area"];
    );
    out tags;
    """
    admin_info = {}
    main_category = None
    sub_type = None
    extra_notes = []

    try:
        r = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, timeout=14)
        if r.status_code == 200:
            for el in r.json().get("elements", []):
                tags = el.get("tags", {})

                if tags.get("boundary") == "administrative":
                    lvl = str(tags.get("admin_level", ""))
                    name = tags.get("name:uz") or tags.get("name")
                    if name:
                        if lvl == "4":
                            admin_info["viloyat"] = name
                        elif lvl == "6":
                            admin_info["tuman"] = name
                        elif lvl in ("8", "9", "10"):
                            admin_info["mahalla"] = name

                if tags.get("boundary") == "protected_area":
                    p_name = tags.get("name:uz") or tags.get("name") or "Muhofaza hududi"
                    extra_notes.append(f"🛡 Muhofaza zonasi: `{p_name}`")

                if not main_category:
                    key_val = (
                        tags.get("landuse")
                        or tags.get("building")
                        or tags.get("amenity")
                        or tags.get("natural")
                    )
                    if tags.get("waterway") and not key_val:
                        key_val = "water"

                    if key_val in LAND_CATEGORY_UZ:
                        main_category, sub_type = LAND_CATEGORY_UZ[key_val]
                        obj_name = tags.get("name:uz") or tags.get("name")
                        if obj_name:
                            sub_type = f"{sub_type} ({obj_name})"
                    elif "building" in tags:
                        b_val = tags.get("building")
                        main_category = "🏘 Aholi punktlari / Qurilish hududi"
                        sub_type = (
                            "🏠 Turar-joy binosi"
                            if b_val in ("yes", "residential", "house", "apartments", "detached")
                            else f"🏢 Noturar-joy ({b_val})"
                        )
    except Exception:
        pass

    details = []
    if "viloyat" in admin_info:
        details.append(f"• 🇺🇿 Viloyat: `{admin_info['viloyat']}`")
    if "tuman" in admin_info:
        details.append(f"• 📍 Tuman: `{admin_info['tuman']}`")
    if "mahalla" in admin_info:
        details.append(f"• 🏘 Mahalla: `{admin_info['mahalla']}`")
    details.extend([f"• {n}" for n in extra_notes])

    return {
        "category": main_category or "❓ Ochiq xaritada toifa belgilanmagan",
        "sub_type": sub_type or "Aniqlanmadi (yangi o'zlashtirilgan yoki kadastrsiz hudud)",
        "details": "\n".join(details)
    }


def check_protection_zones(lat: float, lon: float) -> dict:
    """Nuqta atrofida (150m radiusda) daryo/kanal, ko'prik, elektr liniyasi, magistral yo'l yoki quvurlarni tekshiradi."""
    query = f"""
    [out:json][timeout:15];
    (
      way(around:150,{lat},{lon})["waterway"];
      relation(around:150,{lat},{lon})["waterway"];
      way(around:150,{lat},{lon})["natural"="water"];
      way(around:120,{lat},{lon})["power"~"line|minor_line"];
      way(around:100,{lat},{lon})["highway"~"trunk|primary|secondary|tertiary"];
      way(around:100,{lat},{lon})["bridge"];
      way(around:100,{lat},{lon})["man_made"="pipeline"];
      way(around:120,{lat},{lon})["railway"];
    );
    out tags;
    """
    warnings = []
    try:
        resp = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, timeout=15)
        if resp.status_code == 200:
            seen = set()
            for el in resp.json().get("elements", []):
                tags = el.get("tags", {})
                if ("waterway" in tags or tags.get("natural") == "water") and "waterway" not in seen:
                    wname = tags.get("name:uz") or tags.get("name") or tags.get("waterway", "Daryo / kanal")
                    warnings.append(f"🌊 **Suv fondi / Sohil bo'yi muhofaza zonasi:** {wname} (150 m radiusda) — qurilish va egalik qilish qat'iyan cheklangan!")
                    seen.add("waterway")
                elif "power" in tags and "power" not in seen:
                    volt = tags.get("voltage", "yuqori kuchlanishli")
                    warnings.append(f"⚡ **Elektr tarmog'i (LEP):** {volt} V liniya (120 m radiusda) — muhofaza zonasi talab etiladi!")
                    seen.add("power")
                elif ("highway" in tags or "bridge" in tags) and "highway" not in seen:
                    hname = tags.get("ref") or tags.get("name:uz") or tags.get("name") or "Avtomobil yo'li / ko'prik"
                    warnings.append(f"🛣 **Yo'l qizil chizig'i:** {hname} (100 m radiusda) — yo'l bo'yi muhofaza zonasi!")
                    seen.add("highway")
                elif "man_made" in tags and "pipeline" not in seen:
                    warnings.append("🔥 **Quvur tarmog'i (Gaz/Suv):** 100 m radiusda magistral quvur aniqlandi!")
                    seen.add("pipeline")
                elif "railway" in tags and "railway" not in seen:
                    warnings.append("🚆 **Temir yo'l muhofaza zonasi:** 120 m radiusda temir yo'l izi mavjud!")
                    seen.add("railway")
    except Exception:
        pass

    return {"has_warnings": len(warnings) > 0, "warnings": warnings}


def lookup_cadastre_number(cad_num: str) -> dict:
    """O'zbekiston kadastr raqamini tahlil qiladi va ochiq geoportallardan uchastka chegarasini qidiradi."""
    clean = re.sub(r"[^0-9:]", "", cad_num.strip())
    parts = clean.split(":")
    if len(parts) < 2:
        raise ValueError("Kadastr raqami formati noto'g'ri! Misol: 18:14:00:01:02:0123")

    regions = {
        "01": "Toshkent shahri", "02": "Andijon viloyati", "03": "Buxoro viloyati",
        "04": "Jizzax viloyati", "05": "Qashqadaryo viloyati", "06": "Navoiy viloyati",
        "07": "Namangan viloyati", "08": "Samarqand viloyati", "09": "Surxondaryo viloyati",
        "10": "Sirdaryo viloyati", "11": "Toshkent viloyati", "12": "Farg'ona viloyati",
        "13": "Xorazm viloyati", "14": "Qoraqalpog'iston Respublikasi",
        "18": "Qashqadaryo viloyati", "26": "Toshkent shahri"
    }
    reg_name = regions.get(parts[0], f"Hudud kodi ({parts[0]})")

    try:
        url = "https://geoportal.kadastr.uz/arcgis/rest/services/kadastr/MapServer/0/query"
        params = {
            "where": f"CAD_NUM='{clean}' OR KADASTR_RAQAMI='{clean}'",
            "outFields": "*",
            "outSR": "4326",
            "f": "json"
        }
        r = requests.get(url, params=params, timeout=6)
        if r.status_code == 200:
            feats = r.json().get("features", [])
            if feats and "geometry" in feats[0]:
                rings = feats[0]["geometry"].get("rings", [[]])[0]
                pts = [(lat, lon) for lon, lat in rings[:-1]]
                return {
                    "found_polygon": True,
                    "cad_num": clean,
                    "region": reg_name,
                    "pts": pts,
                    "attributes": feats[0].get("attributes", {})
                }
    except Exception:
        pass

    return {
        "found_polygon": False,
        "cad_num": clean,
        "region": reg_name,
        "zone": parts[1] if len(parts) > 1 else "-",
        "massiv": parts[2] if len(parts) > 2 else "-",
        "kvartal": parts[3] if len(parts) > 3 else "-",
        "uchastka": parts[-1]
    }


# ==============================================================================
# 5. BARQAROR GEMINI AI EKSPERT VA JONLI LEX.UZ QIDIRUV (RAG TIZIMI)
# ==============================================================================

def ask_gemini_kadastr(prompt: str, image_bytes: bytes = None, chat_history: list = None, extra_context: str = None) -> str:
    """Tezkor va barqaror Gemini API: 503 xatosida avtomatik stabil modellarga o'tadi."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return "⚠️ Serverda `GEMINI_API_KEY` sozlanmagan. Admin bilan bog'laning."

    models = [
        "gemini-3.8-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-3.8-flash"
    ]
    system_instruction = (
        "Sen O'zbekiston kadastr va geodeziya bo'yicha tezkor AI ekspertsan (@kadastr_geo_bot). "
        "Salomga samimiy alik ol. Javoblarni o'zbek tilida, lo'nda, aniq fakt va qonun moddalari "
        "(Yer kodeksi, O'RQ-937, VMQ-192, O'RQ-649, O'RQ-171) bilan qisqa punktlar ko'rinishida yoz."
    )

    contents = []
    if chat_history:
        for turn in chat_history[-4:]:
            contents.append({
                "role": turn["role"],
                "parts": [{"text": turn["text"][:600]}]
            })

    full_prompt = f"{extra_context}\n\nFoydalanuvchi so'rovi: {prompt}" if extra_context else prompt
    current_parts = [{"text": full_prompt}]
    if image_bytes:
        b64_img = base64.b64encode(image_bytes).decode("utf-8")
        current_parts.append({
            "inline_data": {
                "mime_type": "image/jpeg",
                "data": b64_img
            }
        })
    contents.append({"role": "user", "parts": current_parts})

    payload = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": 850,
            "temperature": 0.4
        }
    }

    last_error = ""
    for model_name in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        try:
            resp = requests.post(url, json=payload, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
            last_error = f"({resp.status_code})"
            if resp.status_code in (400, 404, 429, 500, 503):
                time.sleep(0.4)
                continue
        except Exception:
            last_error = "(timeout)"
            continue

    return f"⏳ AI serverlari vaqtincha band {last_error}. 10 soniyadan keyin qayta yozing."


CORE_LEX_DOCS = [
    {
        "keywords": ["937", "o'zboshimcha", "o'zboshimchalik", "e'tirof", "kadastrsiz", "uy-joy"],
        "title": "O'RQ-937-son Qonun (05.08.2024) — O'zboshimchalik bilan egallab olingan yer uchastkalariga hamda ularda qurilgan binolar va inshootlarga bo'lgan huquqlarni e'tirof etish to'g'risida",
        "url": "https://lex.uz/uz/docs/-7050339",
        "summary": "2018-yil 1-maygacha yakka tartibdagi uy-joy qurilgan o'zboshimchalik yerlariga ijara huquqi va binolarga mulk huquqini e'tirof etish tartibi va 3-moddadagi e'tirof shartlarini belgilaydi."
    },
    {
        "keywords": ["192", "kosmik", "monitoring", "noqonuniy", "sun'iy yo'ldosh", "uzcosmos"],
        "title": "VMQ-192-son Qaror — Davlat kosmik monitoringini amalga oshirish va noqonuniy qurilishlarni aniqlash tartibi",
        "url": "https://lex.uz/uz/docs/-5964266",
        "summary": "Kosmik suratlar orqali yer uchastkalarini o'zboshimchalik bilan egallash va noqonuniy qurilmalarni aniqlash hamda kadastr organlariga yuborish tartibi."
    },
    {
        "keywords": ["yer kodeksi", "kodeks", "yer toifasi", "toifa", "qishloq xo'jaligi", "sug'oriladigan"],
        "title": "O'zbekiston Respublikasining Yer kodeksi",
        "url": "https://lex.uz/uz/docs/-152653",
        "summary": "Yer fondi toifalari (8 ta toifa), yer uchastkalarini berish, olib qo'yish, yer tuzish va yer nazorati qoidalari."
    },
    {
        "keywords": ["649", "geodeziya", "kartografiya", "koordinata", "wgs", "sk-42", "gnss"],
        "title": "O'RQ-649-son Qonun (02.07.2020) — Geodeziya va kartografiya faoliyati to'g'risida",
        "url": "https://lex.uz/uz/docs/-4880229",
        "summary": "Davlat geodeziya tarmoqlari, koordinatalar tizimi, topografik syomka va kartografik ishlarni bajarish talablari."
    },
    {
        "keywords": ["171", "davlat yer kadastri", "kadastr", "hisobga olish"],
        "title": "O'RQ-171-son Qonun — Davlat yer kadastri to'g'risida",
        "url": "https://lex.uz/uz/docs/-63452",
        "summary": "Davlat yer kadastrini yuritish, yerlarni sifat va miqdor jihatidan baholash hamda kadastr hujjatlarini rasmiylashtirish."
    },
    {
        "keywords": ["463", "kadastr pasporti", "pasport", "ko'chmas mulk", "davlat xizmatlari"],
        "title": "VMQ-463-son Qaror — Ko'chmas mulk obyektlariga kadastr pasportini berish bo'yicha davlat xizmatlari ko'rsatish tartibi",
        "url": "https://lex.uz/uz/docs/-4977684",
        "summary": "Kadastr pasportini shakllantirish muddatlari, to'lov miqdorlari va my.gov.uz / DXM orqali ariza berish tartibi."
    }
]


def search_lex_uz_and_rag(query: str) -> dict:
    """Lex.uz saytidan jonli qidiruv qiladi, asosiy kadastr bazasi bilan birlashtiradi va AI RAG tahlil beradi."""
    q_low = query.lower()
    matched_docs = []

    for doc in CORE_LEX_DOCS:
        if any(kw in q_low for kw in doc["keywords"]):
            matched_docs.append(doc)

    search_url = f"https://lex.uz/uz/search/all?searchtitle={quote(query)}"
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        r = requests.get(search_url, headers=headers, timeout=6)
        if r.status_code == 200:
            found_links = re.findall(r'href="(/uz/docs/-?\d+)"[^>]*>([^<]{15,180})<', r.text)
            seen_urls = {d["url"] for d in matched_docs}
            for path, title in found_links[:4]:
                full_url = f"https://lex.uz{path}"
                clean_title = re.sub(r"\s+", " ", title).strip()
                if full_url not in seen_urls and not clean_title.isdigit():
                    matched_docs.append({
                        "title": clean_title,
                        "url": full_url,
                        "summary": "Lex.uz rasmiy bazasidan topilgan hujjat."
                    })
                    seen_urls.add(full_url)
    except Exception:
        pass

    if not matched_docs:
        matched_docs.append({
            "title": f"Lex.uz bo'yicha qidiruv natijalari: «{query}»",
            "url": search_url,
            "summary": "To'liq ro'yxatni ko'rish uchun Lex.uz havolasini oching."
        })

    rag_context = "Lex.uz dan topilgan tegishli normativ hujjatlar:\n" + "\n".join(
        [f"- {d['title']}: {d['summary']} ({d['url']})" for d in matched_docs[:4]]
    )
    ai_analysis = ask_gemini_kadastr(
        prompt=f"Ushbu savol bo'yicha O'zbekiston qonunchiligi va yuqoridagi Lex.uz hujjatlariga asoslanib aniq huquqiy-amaliy tushuntirish ber: {query}",
        extra_context=rag_context
    )

    return {
        "docs": matched_docs[:4],
        "search_url": search_url,
        "ai_analysis": ai_analysis
    }


# ==============================================================================
# 6. PDF BIRLASHTIRISH VA KERAKSIZ VARAQLARNI O'CHIRISH
# ==============================================================================

def parse_page_numbers(spec: str, total_pages: int) -> set[int]:
    """'2, 4-6' ko'rinishidagi matndan 0-indeksli sahifa raqamlarini ajratib oladi."""
    pages = set()
    for part in re.split(r"[,;\s]+", spec.strip()):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            if a.isdigit() and b.isdigit():
                for p in range(int(a), int(b) + 1):
                    if 1 <= p <= total_pages:
                        pages.add(p - 1)
        elif part.isdigit():
            p = int(part)
            if 1 <= p <= total_pages:
                pages.add(p - 1)
    return pages


def get_pdf_page_count(pdf_path: str) -> int:
    from pypdf import PdfReader
    return len(PdfReader(pdf_path).pages)


def merge_pdf_files(pdf_items: list[dict], out_pdf_path: str) -> int:
    """Keraksiz sahifalarni tashlab, qolganlarini bitta PDF ga birlashtiradi."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for item in pdf_items:
        reader = PdfReader(item["path"])
        skip = item.get("skip_pages", set())
        for idx, page in enumerate(reader.pages):
            if idx not in skip:
                writer.add_page(page)

    if len(writer.pages) == 0:
        raise ValueError("Barcha sahifalar o'chirib yuborildi! Kamida 1 ta sahifa qolishi kerak.")

    with open(out_pdf_path, "wb") as f_out:
        writer.write(f_out)

    total_pages = len(writer.pages)
    writer.close()
    return total_pages
