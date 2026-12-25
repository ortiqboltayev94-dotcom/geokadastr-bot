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

## GeoPoyga 3D

Shaxsiy chatda `/game`, `/poyga` yoki `🚁 GeoPoyga 3D` ni tanlang. `/start` yangi klaviaturani chiqaradi. Kompyuterda sinash uchun `http://127.0.0.1:8000/game/app` sahifasini oching. Brauzerda yakka o‘yin ishlaydi. Onlayn reyting va duelga Telegram orqali kiriladi.

- **Poyga** — Xiyobon (6 halqa), City sprint (8 halqa), Teleminora (10 halqa), Chilonzor (9 halqa) va Sharqiy parvoz (7 halqa). Yashil halqa energiyani tiklaydi. Qizil to‘siq 2 soniya jarima beradi. Maqsad barcha halqalardan tezroq o‘tish.
- **Boshqaruv** — telefon ekranidagi tugmalar yoki A/D, ←/→ bilan buriling. W yoki Space tezlashtiradi, S sekinlashtiradi. P pauza, erkin parvozda +/− balandlikni o‘zgartiradi.
- **360° kamera** — parvoz paytida tasvirni barmoq yoki sichqoncha bilan suring. Q/E gorizontal, R/F vertikal qarash burchagini o‘zgartiradi. Sichqoncha g‘ildiragi bilan yaqinlashtiring. C yoki kompas tugmasi kamerani oldinga qaytaradi. 3D rejimda V yoki FPV tugmasi bilan dron kamerasiga o‘ting. Kamerani aylantirish dron yo‘nalishi va qayta ijro yozuviga ta’sir qilmaydi.
- **Erkin parvoz** — bosh menyudagi joy belgisi yoki M tugmasi orqali xaritani oching. Yashil chegara ichidan nuqta yoki tayyor manzilni tanlab, “Shu yerdan uchish”ni bosing. Parvozda “Xarita” bilan boshqa hududga o‘ting. Poygada joy almashtirish o‘chirilgan. “Erkin parvoz” tugmasi Nest One yonida parvozni boshlaydi. WebGL 2 rejimida kamera drondan qaraydi, ekranda yo‘nalish, hudud va koordinatalar ko‘rinadi.
- **Kun va tun** — quyosh yoki oy belgisi, kompyuterda N tugmasi. Tanlov brauzer xotirasida saqlanadi. Ko‘cha yoritgichlari, avtomobil faralari, derazalar va osmon sun’iy chiziladi.
- **360° fayl** — xaritada “360° fayl” orqali qurilmangizdagi kengligi balandligidan ikki baravar katta sferik panoramani tanlang. WebGL 2, JPG, PNG, WebP yoki qurilma o‘qiy oladigan MP4/WebM kerak. Video ovozsiz ijro etiladi. Sichqoncha, barmoq yoki yo‘nalish tugmalari bilan atrofga qarang. C markazga qaytaradi, Space videoni boshqaradi, Esc xaritaga qaytaradi. Bu paytda o‘yin pauzada. Foto bitta nuqtani, video esa qayd etilgan yo‘nalishni ko‘rsatadi. Fayl qurilmada qoladi, serverga yuborilmaydi. Uzbekistan360 tasvirlari to‘plamga kiritilmagan.
- **Duel** — finishdan so‘ng do‘stga havola yuborish mumkin. Do‘st botdagi Start tugmasidan o‘sha yo‘nalishni ochadi va sizning eng yaxshi parvozingiz takrori bilan bellashadi. Havola joriy rekordga bog‘langan. Ikki o‘yinchi bir vaqtda onlayn bo‘lishi shart emas.
- **Reyting** — har bir yo‘nalish bo‘yicha eng tez 10 uchuvchi. Server imzolangan Telegram sessiyasini tekshiradi va bosilgan tugmalar bo‘yicha parvozni soniyasiga 30 qadam bilan qayta hisoblaydi. Shaxsiy rekord, Telegram ID, foydalanuvchi nomi, takror va taklif kodi `pilot_bests_v1` jadvalida saqlanadi. Reytingda taxallus va vaqt ko‘rsatiladi. Ilgari yig‘ilgan ma’lumotlar o‘chirilmaydi.
- **Xarita** — [OpenStreetMap’dagi Toshkent shahri chegarasi](https://www.openstreetmap.org/relation/2216724) asosida ikki qismdan iborat parvoz hududi. O‘yin proyeksiyasida jami taxminan 633 km². Shahar chegarasida dron ortga buriladi. WGS 84 koordinatalari 69.2797° E, 41.3117° N tayanch nuqtasiga nisbatan metrga aylantirilgan. Manzara uchun chegaradan 570 m tashqarigacha bo‘lgan joylar ham qo‘shilgan. To‘plamda 290 547 ta soddalashtirilgan bino konturi bor. Balandlik uchun OSM height, qavatlar soni yoki taxminiy qiymat olingan. Teleminora, muzey, stadion va ayrim binolar o‘yin uchun soddalashtirilgan. Daraxtlar va avtomobillar bezak. Model haqiqiy parvoz yoki kadastr o‘lchovlariga mo‘ljallanmagan.
- **Qurilmalar** — mahalliy Three.js va WebGL 2. WebGL 2 yo‘q qurilmalarda Canvas orqali yengil proyeksiya ishlaydi. Avval umumiy xarita va grafik modul yuklanadi. Parvoz davomida 208 ta bo‘lakdan faqat yaqin hududlar yuklanadi. Uzoqlashganda eski bo‘laklar xotiradan chiqariladi.

### Xarita ma’lumotlari va litsenziya

**Contains modified Copernicus Sentinel data 2025.** 2025-yil 1-iyuldagi [Sentinel-2 L2A tabiiy rangli tasvir](https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/42/T/WL/2025/7/S2A_42TWL_20250701_0_L2A/TCI.tif) yer qoplamasi uchun koordinatalarga moslandi. Manba aniqligi taxminan 10 m/piksel. O‘yin 12 ta WebP bo‘lagidan faqat yaqinlarini va bitta umumiy tasvirni o‘z serveridan yuklaydi. Bu sun’iy yo‘ldosh tasviri ustiga qurilgan 3D model. [Copernicus ma’lumotlaridan foydalanish shartlari](https://dataspace.copernicus.eu/terms-and-conditions). Tasvirlarni qayta tayyorlash uchun GDAL va WebP drayveri bilan `bash tools/build_surface.sh` buyrug‘ini bajaring. Birinchi argument sifatida mahalliy TCI.tif fayli yo‘lini ham berish mumkin.

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). [Geofabrik O‘zbekiston](https://download.geofabrik.de/asia/uzbekistan.html) manbasidan 2026-12-23 kungi OSM ma’lumotlari ishlatilgan. Hosila ma’lumotlar bazasi (`frontend/region.json`, `frontend/tashkent.json.gz` va `frontend/tiles/*.ndjson.gz`) [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) ostida tarqatiladi. Umumiy xarita `/game/tashkent.json`, chegara va indeks `/game/region.json` manzilida. Indeksdagi har bir `i_j` kaliti 2048 × 2048 m bo‘lakka tegishli. Qiymati to‘plam raqami, boshlang‘ich bayt va siqilgan uzunlikdan iborat. Har bir bo‘lak alohida gzip oqimi, `/game/tiles/i_j` orqali JSON sifatida ham olinadi. `buildings` satrlari balandlik, manba (2 — balandlik, 1 — qavat, 0 — taxmin) va x,z juftliklaridan iborat. `roads` va `streams` avval kenglikni saqlaydi. `parks` va `water` faqat x,z juftliklari. Sharq x musbat, janub z musbat.

Manba fayllarini qayta yig‘ish uchun xizmatdan tashqarida Python 3.12 va Node.js ishlatiladi. Tayyor fayllar repozitoriyda, Render uchun qo‘shimcha build talab qilinmaydi.

```bash
python -m pip install osmium==4.4.0 shapely==2.2.0
python tools/build_city.py uzbekistan-latest.osm.pbf
npm install --no-save three@0.170.0 esbuild@0.28.2
npx esbuild frontend/vendor/three-entry.js --bundle --minify --format=iife --global-name=T --legal-comments=none --outfile=three.min.js
gzip -9cn three.min.js > frontend/vendor/three-170.js.gz
```

Three.js r170 (MIT), litsenziya `frontend/vendor/THREE-LICENSE.txt`. Xarita yangilanganda interfeysdagi xarita URL versiyasini ham oshiring.

## Saqlash va cheklovlar

DB_PATH va GAME_DB_PATH ni doimiy diskda saqlang. Migratsiyadan avval mavjud SQLite bazalarini zaxiralang. Telegram imzosi bir soat amal qiladi. O‘yin API uchun har IP bo‘yicha bir jarayonda daqiqasiga 120 so‘rov, POST uchun 8 KiB. Ko‘p nusxali serverda umumiy limitni proksida ham sozlang.

Botdagi WGS84 kiritish tartibi kenglik, uzunlik. UTM uchun E, N, zona (40–43), SK42 uchun X shimol, Y sharq, zona (10–13). SK42 natijalarini rasmiy ishda qo‘llashdan oldin hududiy etalonlar bilan tekshiring. AI maslahati rasmiy xulosa emas.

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
