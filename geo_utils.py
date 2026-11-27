import os
import re
import math
import base64
import zipfile
import requests
import ezdxf
import pandas as pd
import geopandas as gpd
from io import BytesIO
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont
from pyproj import Transformer
from geographiclib.geodesic import Geodesic
from shapely.geometry import Polygon, Point, box
from geopy.geocoders import Nominatim
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH


def get_zones_by_lon(lon: float) -> dict:
    """Uzunlik (Longitude) bo'yicha UTM va SK-42 zonalarini aniqlaydi."""
    if lon < 66.0:
        return {
            "utm_epsg": "EPSG:32641",
            "utm_name": "UTM Zone 41N",
            "sk42_epsg": "EPSG:28411",
            "sk42_name": "SK-42 (11-zona)"
        }
    else:
        return {
            "utm_epsg": "EPSG:32642",
            "utm_name": "UTM Zone 42N",
            "sk42_epsg": "EPSG:28412",
            "sk42_name": "SK-42 (12-zona)"
        }


def convert_wgs_to_all(lat: float, lon: float) -> dict:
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
    if system.lower() == "utm":
        transformer = Transformer.from_crs(f"EPSG:326{zone}", "EPSG:4326", always_xy=True)
        lon, lat = transformer.transform(x, y)
    else:
        transformer = Transformer.from_crs(f"EPSG:284{zone - 30}", "EPSG:4326", always_xy=True)
        lon, lat = transformer.transform(y, x)
    return lat, lon


def dd_to_dms(deg: float, is_lat: bool = True) -> str:
    direction = ('N' if deg >= 0 else 'S') if is_lat else ('E' if deg >= 0 else 'W')
    deg = abs(deg)
    d = int(deg)
    m_float = (deg - d) * 60
    m = int(m_float)
    s = (m_float - m) * 60
    return f"{d}°{m:02d}'{s:05.2f}\"{direction}"


def parse_dms_or_dd(text: str) -> tuple[float, float]:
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


def build_polygon_and_dxf(points_latlon: list[tuple[float, float]], file_path: str) -> dict:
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
    utm_coords = list(gdf_utm.geometry.iloc[0].exterior.coords)
    msp.add_lwpolyline(utm_coords, close=True, dxfattribs={'color': 1})

    for idx, (x, y) in enumerate(utm_coords[:-1], start=1):
        msp.add_circle((x, y), radius=0.5, dxfattribs={'color': 3})
        msp.add_text(f"N{idx}", dxfattribs={'height': 1.2, 'color': 2}).set_placement((x + 0.7, y + 0.7))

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
    headers = ["№", "WGS84 Lat", "WGS84 Lon", "UTM X (m)",
