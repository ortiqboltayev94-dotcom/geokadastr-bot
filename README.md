# GeoKadastr Bot — development-v2

## Render Web Service

1. GitHub repozitoriysini ulang. Render sozlamalarida `Branch` uchun `development-v2` ni tanlang. Loyiha repozitoriy ildizida. Python versiyasi `.python-version` orqali 3.12 ga sozlangan. Eski `PYTHON_VERSION` qiymati bu sozlamadan ustun keladi.
2. `Build Command` maydoniga `python -m pip install -r requirements.txt`, `Start Command` maydoniga `python geokadastr_bot.py`, `Health Check Path` maydoniga `/healthz` kiriting.
3. `Environment` bo‘limida `BOT_TOKEN` ni saqlang. Token oshkor bo‘lgan bo‘lsa, avval BotFather orqali yangilang. Bir tokenni bir vaqtda faqat bitta xizmatda ishlating. Bot boshqa webhook manziliga ulangan bo‘lsa, dastur uni o‘zgartirmay to‘xtaydi.
4. Yangi deployni ishga tushiring. `Live` holatida xizmat manzilining `/healthz` sahifasi `{"ok":true}` qaytarishini tekshiring. Telegramda botning shaxsiy chatiga `/start` yuboring.

Render bergan `RENDER_EXTERNAL_URL` mavjud bo‘lsa, bot `0.0.0.0:$PORT` da ishlaydi. Telegram webhook va Mini App avtomatik sozlanadi. `GAME_APP_URL` va `GAME_BASE_URL` bo‘sh bo‘lsa Mini App shu xizmatning `/game/app` manzilida ochiladi. Preview uchun jonli bot ishga tushirilmaydi.

Render Free uyqu rejimidan chiqqanda birinchi javob kechikishi mumkin. Mahalliy SQLite bazalari uyqu, qayta ishga tushish yoki yangi deploy paytida yo‘qoladi. Doimiy ma’lumot kerak bo‘lsa, quyidagi disk sozlamalarini qo‘llang.

## Kompyuterda ishga tushirish

Python 3.12. Loyiha papkasida virtual muhit oching va faollashtiring.

1. `python -m pip install -r requirements-dev.txt` (server uchun `requirements.txt`).
2. `.env.example` dan mahalliy `.env` nusxasini oling. BOT_TOKEN va kerakli sozlamalarni kiriting. Tokenlarni Git’ga yuklamang. ADMIN_IDS — vergul bilan ajratilgan Telegram ID lar, bo‘sh qiymatda admin yo‘q. AI sozlamalari quyida berilgan.
3. `python -m pytest -q`, `python check_imports.py` va `python check_bot_imports.py` ni bajaring.
4. Botni `python geokadastr_bot.py` bilan ishga tushiring. Sinov uchun alohida bot tokenidan foydalaning.
5. Mini App uchun shu katalogda alohida jarayonda `python -m uvicorn game_api.main:app --host 127.0.0.1 --port 8000` ni ishga tushiring. HTTPS proksi orqali /game/ yo‘llarini bitta domenda saqlang. GAME_APP_URL qiymatini https://your-domain.example/game/app ko‘rinishida haqiqiy manzilga sozlang. /game buyrug‘i bilan Telegramdan oching.

## Saqlash va cheklovlar

DB_PATH va GAME_DB_PATH ni doimiy diskda saqlang. Migratsiyadan avval mavjud SQLite bazalarini zaxiralang. Eski ballar o‘chirilmaydi. API va interfeysni birga yangilang. Telegram imzosi bir soat amal qiladi. Har IP uchun bir jarayonda 120 so‘rov/minut, POST 64 KiB. Ko‘p nusxali serverda umumiy limitni proksida ham sozlang. Mashq raundi oxirgi faoliyatdan 24 soat o‘tib tozalanadi. Bir raundda birinchi hukm va eng yaxshi duel natijasi saqlanadi.

Botdagi WGS84 kiritish tartibi kenglik, uzunlik. UTM uchun E, N, zona (40–43), SK42 uchun X shimol, Y sharq, zona (10–13). SK42 natijalarini rasmiy ishda qo‘llashdan oldin hududiy etalonlar bilan tekshiring. O‘yin ma’lumotlari sintetik. AI maslahati rasmiy xulosa emas.

## Telegram botida ishlash

Shaxsiy chatda /start menyuni ochadi. /lang tilni saqlaydi (UZ, RU, EN). /cancel amalni bekor qiladi. /ask matnli AI maslahati, /game alohida Mini App. Bot menyusi va PDF uch tilda. Ruscha PDF uchun Linux serveriga fonts-dejavu-core o‘rnating. Kirill shrifti bo‘lmasa PDF inglizcha chiqadi. Word vedomosti hamda o‘yin o‘zbekcha.

### Kadastr

Teng bo‘lish uchun quyidagi matnni bitta xabarda yuboring.

```
3 E
41.3100, 69.2400
41.3100, 69.2410
41.3110, 69.2410
41.3110, 69.2400
```

Fayl yuklasangiz izohga faqat `3 E` yozing. DXF uchun `3 E EPSG:32642` kabi yozing. 2–50 qism. E bo‘yicha g‘arbdan sharqqa, N bo‘yicha janubdan shimolga. Kesimlar parallel, maydon UTM tekisligida tenglashtiriladi. Botiq shakllarda bitta qism bir nechta bo‘lakdan iborat bo‘lishi mumkin. GeoJSON qism raqami va maydonini saqlaydi. DXF chiziqlar uchun. Yo‘lga chiqish yoki normativ cheklovlar tekshirilmaydi.

Topologiya 500 tagacha poligonda yaroqsiz shakllar, ichki halqalar, to‘liq o‘ralgan bo‘shliqlar, dublikatlar va ustma-ust tushgan maydonlarni CSV jadvalda beradi. Raqamlar 1 dan boshlanadi. Ichki halqa tekshirishga belgi, avtomatik xato emas. PDF uchun ichki halqasiz bitta poligon va 500 tagacha nuqta kiriting.

### Fayllar va GNSS

5 MiB gacha. WGS84 GeoJSON, KML, bir KML ichiga olgan KMZ, bitta SHP (.shp, .dbf, .shx, .prj) ZIP arxivi, DXF (POINT, LINE va oddiy poliliniyalar) yoki GNSS CSV. DXF izohida EPSG:4326 yoki EPSG:32640–32643 kerak. Murakkab CAD elementlari, balandlik va atributlar barcha formatlarda birdek saqlanmaydi. Shapefile bitta geometriya turini talab qiladi va ustun nomlari qisqarishi mumkin. Konvertordagi CSV natijasi WKT, GNSS kirish jadvalidan farq qiladi.

GNSS/RTK uchun 5000 tagacha eksport qilingan nuqta. UTF-8, vergul yoki nuqtali vergul, o‘nlik nuqta. `id,lat,lon,h` yoki `id,e,n,zone,h`. h ixtiyoriy, metrda, vertikal datum o‘zgartirilmaydi. Natijalar CSV, DXF, GeoJSON. Xom GNSS signallari hisoblanmaydi. Metrik amallar uchun 54°–78° sharqiy uzunlik, shimoliy UTM 40–43, bitta mahalliy zona. Zonalardan o‘tgan katta obyektlarni alohida tekshiring.

### AI

AI_PROVIDER qiymatiga mos bitta kalitni serverda sozlang. anthropic uchun ANTHROPIC_API_KEY, openai uchun OPENAI_API_KEY, gemini uchun GEMINI_API_KEY. Modelni CLAUDE_MODEL, OPENAI_MODEL yoki GEMINI_MODEL orqali tanlang. Faqat savol matni tanlangan xizmatga yuboriladi. Fayllar AI xizmatiga yuborilmaydi. Limit so‘rov yuborilganda sarflanadi. Provayder testlarida tarmoq o‘rniga sintetik javoblar ishlatiladi.
