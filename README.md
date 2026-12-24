# GeoKadastr Bot — development-v2

Python 3.12. Loyiha papkasida virtual muhit oching va faollashtiring.

1. `python -m pip install -r requirements-dev.txt` (server uchun `requirements.txt`).
2. `.env.example` dan mahalliy `.env` nusxasini oling. BOT_TOKEN va kerakli sozlamalarni kiriting. Tokenlarni Git’ga yuklamang. ADMIN_IDS — vergul bilan ajratilgan Telegram ID lar, bo‘sh qiymatda admin yo‘q. AI uchun ANTHROPIC_API_KEY kerak.
3. `python -m pytest -q`, `python check_imports.py` va `python check_bot_imports.py` ni bajaring.
4. Botni `python geokadastr_bot.py` bilan ishga tushiring. Sinov uchun alohida bot tokenidan foydalaning.
5. Mini App uchun shu katalogda alohida jarayonda `python -m uvicorn game_api.main:app --host 127.0.0.1 --port 8000` ni ishga tushiring. HTTPS proksi orqali /game/ yo‘llarini bitta domenda saqlang. GAME_APP_URL qiymatini https://your-domain.example/game/app ko‘rinishida haqiqiy manzilga sozlang. /game buyrug‘i bilan Telegramdan oching.

## Saqlash va cheklovlar

DB_PATH va GAME_DB_PATH ni doimiy diskda saqlang. Migratsiyadan avval mavjud SQLite bazalarini zaxiralang. Eski ballar o‘chirilmaydi. API va interfeysni birga yangilang. Telegram imzosi bir soat amal qiladi. Har IP uchun bir jarayonda 120 so‘rov/minut, POST 64 KiB. Ko‘p nusxali serverda umumiy limitni proksida ham sozlang. Mashq raundi oxirgi faoliyatdan 24 soat o‘tib tozalanadi. Bir raundda birinchi hukm va eng yaxshi duel natijasi saqlanadi.

Botdagi WGS84 kiritish tartibi kenglik, uzunlik. UTM uchun E, N, zona (40–43), SK42 uchun X shimol, Y sharq, zona (10–13). SK42 natijalarini rasmiy ishda qo‘llashdan oldin hududiy etalonlar bilan tekshiring. O‘yin ma’lumotlari sintetik. AI maslahati rasmiy xulosa emas.
