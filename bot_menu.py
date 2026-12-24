from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

LANGS = {"uz": "O‘zbekcha", "ru": "Русский", "en": "English"}
LABELS = {
    "survey": "📐 Geodeziya|📐 Геодезия|📐 Survey",
    "land": "🏡 Kadastr|🏡 Кадастр|🏡 Parcels",
    "files": "📂 Konvertor|📂 Конвертер|📂 Converter",
    "ai": "🤖 GeoAI|🤖 GeoAI|🤖 GeoAI",
    "game": "🎮 Detektiv|🎮 Детектив|🎮 Detective",
    "account": "👤 Profil|👤 Профиль|👤 Profile",
    "language": "🌐 Til|🌐 Язык|🌐 Language",
    "home": "🏠 Bosh menyu|🏠 Главное меню|🏠 Main menu",
    "coord_convert": "WGS84 → UTM / SK42",
    "reverse_coord": "UTM / SK42 → WGS84",
    "two_points": "Masofa va azimut|Расстояние и азимут|Distance & bearing",
    "gnss": "GNSS / RTK · CSV",
    "location": "📍 Joylashuvim|📍 Геопозиция|📍 My location",
    "address_search": "Manzil qidirish|Поиск адреса|Address search",
    "polygon_points": "Maydon · DXF · Word|Площадь · DXF · Word|Area · DXF · Word",
    "buffer_input": "Bufer zona|Буферная зона|Buffer",
    "split": "Teng bo‘lish|Равные части|Equal areas",
    "topology": "Topologiya|Топология|Topology",
    "pdf": "PDF hisobot|Отчёт PDF|PDF report",
    "back": "⬅️ Orqaga|⬅️ Назад|⬅️ Back",
    **LANGS,
    **{k: k.upper() for k in ("geojson", "kml", "kmz", "shp", "dxf", "csv")},
}
GROUPS = {
    "home": ["survey", "land", "files", "ai", "game", "account", "language"],
    "survey": [
        "coord_convert",
        "reverse_coord",
        "two_points",
        "gnss",
        "location",
        "address_search",
    ],
    "land": ["polygon_points", "buffer_input", "split", "topology", "pdf"],
    "files": ["geojson", "shp", "kml", "kmz", "dxf", "csv"],
    "language": list(LANGS),
}
HINTS = {
    "home": "Bo‘lim tanlang.|Выберите раздел.|Choose a section.",
    "files": "Natija formatini tanlang.|Выберите формат результата.|Choose an output format.",
    "coord_convert": "Kenglik, uzunlik (DD / DMS)|Широта, долгота (DD / DMS)|Latitude, longitude (DD / DMS)",
    "reverse_coord": "UTM E, N, zona yoki SK42 X, Y, zona|UTM E, N, зона или SK42 X, Y, зона|UTM E, N, zone or SK42 X, Y, zone",
    "two_points": "Ikki nuqtani alohida qatorlarda yuboring.|Введите две точки по одной на строку.|Send two points on separate lines.",
    "address_search": "Manzilni yozing. So‘rov OpenStreetMap xizmatiga yuboriladi.|Введите адрес для поиска в OpenStreetMap.|Enter an address for OpenStreetMap.",
    "buffer_input": "Kenglik, uzunlik, radius (m)|Широта, долгота, радиус (м)|Latitude, longitude, radius (m)",
    "polygon_points": "Kamida 3 nuqta, har qatorda kenglik va uzunlik.|От 3 точек, широта и долгота на каждой строке.|At least 3 points, latitude and longitude per line.",
    "vector": "Fayl yuboring yoki nuqtalarni qatorlab yozing.|Отправьте файл или точки по строкам.|Send a file or one point per line.",
    "split": "Fayl izohida yoki birinchi qatorda qismlar sonini (2–50) va yo‘nalishni yozing. E — g‘arbdan sharqqa, N — janubdan shimolga.|В подписи к файлу или первой строке укажите число частей (2–50) и ось E или N.|In the file caption or first line give the part count (2–50) and axis E or N.",
    "gnss": "UTF-8 CSV yuboring. h — ixtiyoriy balandlik, metr.|Отправьте CSV UTF-8. h — необязательная высота в метрах.|Upload UTF-8 CSV. Optional h is height in metres.",
    "upload": "5 MB gacha. DXF uchun izohga EPSG yozing.|До 5 МБ. Для DXF укажите EPSG в подписи.|Up to 5 MB. Put the EPSG code in the caption for DXF.",
    "ai": "Savolingiz {provider} xizmatiga yuboriladi. Maxfiy ma’lumot yozmang.|Вопрос будет отправлен в {provider}. Не указывайте личные данные.|Your question goes to {provider}. Omit confidential data.",
    "off": "Xizmat hali sozlanmagan.|Сервис не настроен.|Service not configured.",
    "limit": "Kunlik AI limiti tugadi.|Дневной лимит исчерпан.|Daily AI quota reached.",
    "error": "Natija olinmadi. Format, koordinatalar va CRS ni tekshiring.|Проверьте формат, координаты и систему координат.|Check the format, coordinates and CRS.",
    "failed": "Xizmat javob bermadi. Qayta urinib ko‘ring.|Сервис недоступен. Повторите позже.|Service unavailable. Please retry.",
    "issues": "Tekshiruv qaydlari|Замечания|Findings",
    "count": "Obyektlar|Объекты|Features",
    "multipart": "Ayrim qismlar bir nechta bo‘lakdan iborat.|Есть составные участки.|Some parts are disconnected.",
    "distance": "Masofa|Расстояние|Distance",
    "azimuth": "Azimut|Азимут|Bearing",
    "backaz": "Teskari|Обратный|Reverse",
    "perimeter": "Perimetr|Периметр|Perimeter",
    "zone": "Chiqish CRS|Выходная СК|Output CRS",
    "quota": "AI so‘rovlari, bugun|Запросы ИИ сегодня|AI requests today",
    "open": "O‘yinni ochish|Открыть игру|Open game",
    "busy": "Hisoblanmoqda…|Обработка…|Processing…",
}


def tr(lang, key):
    s = (HINTS[key] if key in HINTS else LABELS[key]).split("|")
    return s[list(LANGS).index(lang)] if len(s) > 1 else s[0]


def name(lang, key):
    items = LABELS[key].split("|")
    return items[list(LANGS).index(lang)] if len(items) > 1 else items[0]


def menu(lang, group="home"):
    keys = GROUPS.get(group, [])
    rows = [
        [
            KeyboardButton(
                text=name(lang, k), request_location=True if k == "location" else None
            )
            for k in keys[i : i + 2]
        ]
        for i in range(0, len(keys), 2)
    ]
    if group != "home":
        rows.append(
            [
                KeyboardButton(text=name(lang, k))
                for k in (["back", "home"] if not keys else ["home"])
            ]
        )
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def prompt(lang, key):
    polygon = "41.3100, 69.2400\n41.3100, 69.2410\n41.3110, 69.2410\n41.3110, 69.2400"
    examples = {
        "coord_convert": "41.31, 69.24",
        "reverse_coord": "UTM 500000, 4538757, 42\nSK42 4305120, 11741520, 11",
        "two_points": "41.31, 69.24\n41.32, 69.25",
        "buffer_input": "41.31, 69.24, 100",
        "polygon_points": polygon,
        "gnss": "id,lat,lon,h\nP1,41.31,69.24,440.2\n\nid,e,n,zone,h\nP1,500000,4538757,42,440.2",
    }
    if key in GROUPS["files"] or key in ("split", "pdf", "topology"):
        lines = [
            tr(lang, "upload"),
            "GeoJSON · KML · KMZ · SHP (.zip + .prj) · DXF"
            + (" · GNSS CSV" if key in GROUPS["files"] else ""),
            "DXF: EPSG:32642",
        ]
        if key in ("split", "pdf", "topology"):
            lines.extend(
                [
                    tr(lang, "vector"),
                    tr(lang, "split") + "\n3 E" if key == "split" else "",
                    polygon,
                ]
            )
        return "\n".join(filter(bool, lines))
    return tr(lang, key) + "\n" + examples.get(key, "")
