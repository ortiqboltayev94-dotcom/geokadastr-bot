"""A4 vector plan with paginated vertex schedule."""

import math
from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from datetime import datetime, timezone


from pathlib import Path
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONT_PAIR = ("Helvetica", "Helvetica-Bold")
for directory, regular, bold in [
    ("/usr/share/fonts/truetype/dejavu", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts", "arial.ttf", "arialbd.ttf"),
    ("/System/Library/Fonts/Supplemental", "Arial.ttf", "Arial Bold.ttf"),
]:
    if all((Path(directory) / f).is_file() for f in [regular, bold]):
        FONT_PAIR = ("SurveyRegular", "SurveyBold")
        for key, f in zip(FONT_PAIR, (regular, bold)):
            pdfmetrics.registerFont(TTFont(key, str(Path(directory) / f)))
        break


def report(frame, lang="en"):
    if lang == "ru" and FONT_PAIR[0] == "Helvetica":
        lang = "en"

    def t(uz, ru, en):
        return {"uz": uz, "ru": ru, "en": en}[lang]

    if len(frame) != 1 or not frame.crs.is_projected:
        raise ValueError("projected parcel")
    p = frame.geometry.iloc[0]
    if (
        p.geom_type != "Polygon"
        or not p.is_valid
        or p.interiors
        or p.area <= 0
        or len(p.exterior.coords) > 501
    ):
        raise ValueError("single simple parcel")
    pts = list(p.exterior.coords)[:-1]
    stream = BytesIO()
    c = canvas.Canvas(stream, pagesize=A4)
    c.setTitle("GeoKadastr | Parcel survey")
    ink = "#123046"
    green = "#007866"

    def label(x, y, s, size=10, color=ink, bold=False):
        c.setFillColor(HexColor(color))
        font = FONT_PAIR[int(bold)]
        c.setFont(
            font,
            min(
                size,
                (556 - x) * size / max(1, pdfmetrics.stringWidth(str(s), font, size)),
            ),
        )
        c.drawString(x, y, str(s))

    def page():
        label(
            38,
            794,
            "GeoKadastr   /   " + t("YER UCHASTKASI", "ПЛАН УЧАСТКА", "PARCEL SURVEY"),
            14,
            green,
            True,
        )
        label(405, 796, datetime.now(timezone.utc).strftime("%Y-%m-%d  %H:%M UTC"))
        label(
            38,
            768,
            f"WGS 84   /   UTM {frame.crs.utm_zone}     EPSG:{frame.crs.to_epsg()}     |     "
            + t(
                "Koordinatalar metrda",
                "Координаты в метрах",
                "Grid coordinates in metres",
            ),
        )
        label(
            38,
            32,
            t(
                "Kiritilgan nuqtalar asosida tuzildi. Rasmiy kadastr rejasi emas.",
                "По введённым координатам. Не является официальным планом.",
                "Calculated from supplied coordinates. Not a registered cadastral plan.",
            ),
            9,
        )
        label(516, 32, f"{c.getPageNumber():02d}", 10, green, True)

    page()
    for x, k, v in [
        (38, t("MAYDON", "ПЛОЩАДЬ", "AREA"), f"{p.area:,.2f} m²"),
        (228, t("GEKTAR", "ГЕКТАРЫ", "HECTARES"), f"{p.area / 10000:.5f} ha"),
        (406, t("PERIMETR", "ПЕРИМЕТР", "PERIMETER"), f"{p.length:,.2f} m"),
    ]:
        label(x, 725, k, 9, green, True)
        label(x, 700, v, 16, ink, True)
    x, y, X, Y = p.bounds
    scale = min(416 / (X - x), 414 / (Y - y))
    points = [
        (295 + (a - (X + x) / 2) * scale, 425 + (b - (Y + y) / 2) * scale)
        for a, b in pts
    ]
    c.setStrokeColor(HexColor(green))
    c.setFillColor(HexColor("#DBF4EE"))
    path = c.beginPath()
    path.moveTo(*points[0])
    for pt in points[1:]:
        path.lineTo(*pt)
    path.close()
    c.drawPath(path, fill=1)
    for i, (a, b) in enumerate(points):
        c.setFillColor(HexColor(green))
        c.circle(a, b, 2, fill=1)
        if len(pts) <= 24 and all(
            (a - u) ** 2 + (b - v) ** 2 > 26**2 for u, v in points[:i]
        ):
            label(a + 4, b + 4, f"P{i + 1}", 9, green, True)
    label(526, 658, "N", 11, green, True)
    c.line(530, 650, 530, 618)
    c.line(530, 650, 525, 640)
    c.line(530, 650, 535, 640)
    length = 10 ** math.floor(math.log10(140 / scale))
    c.line(40, 147, 40 + length * scale, 147)
    for a in (40, 40 + length * scale):
        c.line(a, 142, a, 152)
    label(40, 124, f"{length:g} m")
    label(
        380,
        124,
        f"{len(pts)} "
        + t(
            "nuqta   /   to‘r shimoli",
            "точек   /   север сетки",
            "vertices   /   grid north",
        ),
    )
    c.showPage()
    for start in range(0, len(pts), 30):
        page()
        for pos, title in zip(
            [38, 110, 270, 430],
            [
                t("NUQTA", "ТОЧКА", "POINT"),
                t("SHARQ (m)", "ВОСТОК (м)", "EASTING (m)"),
                t("SHIMOL (m)", "СЕВЕР (м)", "NORTHING (m)"),
                t("TOMON (m)", "СТОРОНА (м)", "NEXT SIDE (m)"),
            ],
        ):
            label(pos, 725, title, 10, green, True)
        for i, (a, b) in enumerate(pts[start : start + 30], start):
            u, v = pts[(i + 1) % len(pts)]
            for pos, val in zip(
                [38, 110, 270, 430],
                [
                    f"P{i + 1}",
                    f"{a:.3f}",
                    f"{b:.3f}",
                    f"{((a - u) ** 2 + (b - v) ** 2) ** 0.5:.3f}",
                ],
            ):
                label(pos, 698 - 20 * (i - start), val)
        c.showPage()
    c.save()
    return stream.getvalue()
