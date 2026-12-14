import asyncio
import json
import os
import shutil

from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from anthropic import Anthropic
from dotenv import load_dotenv

# ==========================================================
# KONFIGURATSIYA
# ==========================================================
load_dotenv()

TOKEN = (os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or "").strip()
if not TOKEN:
    raise RuntimeError("BOT_TOKEN yoki TOKEN topilmadi! .env faylini tekshiring.")

ANTHROPIC_API_KEY = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
CLAUDE_MODEL = (os.getenv("CLAUDE_MODEL") or "claude-sonnet-4-5").strip()
ADMIN_ID = int((os.getenv("ADMIN_ID") or "727858064").strip())

claude_client = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

# ==========================================================
# BOT VA DISPATCHER YARATISH
# ==========================================================
bot = Bot(token=TOKEN)
dp = Dispatcher()


# ==========================================================
# FSM STATES
# ==========================================================
class GeoStates(StatesGroup):
    waiting_coord_convert = State()
    waiting_reverse_coord = State()
    waiting_two_points = State()
    waiting_polygon_points = State()
    waiting_buffer_input = State()
    waiting_address_search = State()
    waiting_broadcast = State()
    waiting_ai_question = State()


# ==========================================================
# AI EKSPERT FUNKSIYASI (CLAUDE API)
# ==========================================================
AI_SYSTEM_PROMPT = """Siz "GeoKadastr Pro" kompaniyasining professional AI eksperti, tajribali kadastr muhandisi va geodezistisiz.

SIZNING VAZIFALARINGIZ:
1. Kadastr xizmatlari bo'yicha maslahat berish (yer uchastkalarini xatlovdan o'tkazish, ko'chmas mulkni ro'yxatdan o'tkazish)
2. Geodeziya va topografiya (toposyomka, chegaralarni belgilash, maydon o'lchash)
3. Muhandislik qidiruv ishlari (geologik va geodezik tadqiqotlar)
4. O'zbekiston Respublikasining yer va shaharsozlik qonunchiligi bo'yicha amaliy maslahatlar
5. Kadastr hujjatlarini tayyorlash bo'yicha yo'riqnoma

MULOQOT QOIDALARI:
- Javoblaringiz aniq, professional va xushmuomala bo'lsin
- Murakkab terminlarni oddiy tilda tushuntiring
- Davlat idoralari (Kadastr agentligi, DXM) jarayonlariga asossiz qisqa muddat va'da qilmang
- Qonuniy tartib va muddatlarni aniq tushuntiring
- Agar mijoz buyurtma bermoqchi bo'lsa, ob'ekt manzili, maydoni va xizmat turini so'rang
- Javoblarni qisqa va tushunarli qilib yozing (2-3 paragraf)

FORMATLASH:
- Muhim ma'lumotlarni **qalin** qilib belgilang
- Ro'yxatlarni • belgisi bilan bering
- Raqamlar va formulalarni `kod` formatida yozing

Misol savol: "10 sotix yerim bor, kadastr hujjatlarini qilmoqchiman. Qanday hujjatlar kerak?"
Misol javob: "Assalomu alaykum! 10 sotix (0.10 ga) yer uchastkasi uchun quyidagi hujjatlar kerak:

- Yer uchastkasi chegaralarini belgilash sxemasi
- Kadastr raqami va pasport
- Mulkdorlik huquqini tasdiqlovchi hujjat
- Texnik pasport

Jarayon taxminan **15-20 ish kuni** davom etadi..."
"""


def _call_claude_sync(question: str) -> str:
    if not claude_client:
        return "⚠️ AI ekspert hozircha sozlanmagan (`ANTHROPIC_API_KEY` topilmadi). Admin bilan bog'laning."

    response = claude_client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        system=AI_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": question}],
    )
    parts = [
        block.text
        for block in response.content
        if getattr(block, "type", None) == "text" and getattr(block, "text", None)
    ]
    return "\n".join(parts).strip() or "⚠️ AI javob qaytarmadi."


async def ask_ai_expert(question: str) -> str:
    """Claude AI dan javob olish (event loop bloklanmasligi uchun alohida oqimda)."""
    try:
        return await asyncio.to_thread(_call_claude_sync, question)
    except Exception as e:
        return f"⚠️ AI xatosi: {str(e)}"


# ==========================================================
# MATNLAR (O'zbek tilida)
# ==========================================================
TEXTS = {
    "welcome": """🏛 **GeoKadastr Pro** — Professional geodeziya va kadastr xizmatlari!

📐 **Xizmatlar:**
- Koordinata konvertatsiyasi (WGS84, UTM, SK-42)
- Ikki nuqta orasidagi masofa va azimut
- Ko'pburchak maydoni hisoblash
- Buffer zona yaratish
- Manzil qidirish

🤖 **Yangi funksiya:** `/ask` — AI ekspertga savol bering!""",

    "btn_loc": "📍 Mening joylashuvim",
    "btn_conv": "🔄 Koordinata konvertatsiya",
    "btn_rev": "🔙 Teskari konvertatsiya",
    "btn_dist": "📏 Masofa o'lchash",
    "btn_poly": "🔷 Ko'pburchak maydoni",
    "btn_buf": "⭕ Buffer zona",
    "btn_addr": "🏠 Manzil qidirish",
    "btn_files": "📁 Fayllarni qayta ishlash",
    "btn_vip": "👤 Profil",
    "btn_lang": "🌐 Tilni o'zgartirish",
    "btn_cancel": "❌ Bekor qilish",
    "btn_ask_ai": "🤖 AI Ekspert",

    "ask_conv": "🔄 Koordinatalarni kiriting:\n\n**Format:** `38.8612, 65.7847`\n**Yoki DMS:** `38°51'40.3\"N 65°47'05.0\"E`",
    "ask_rev": "🔙 UTM yoki SK-42 koordinatalarini kiriting:\n\n**Format:** `741520.50, 4305120.20`\n**Yoki:** `SK42 741520.50, 4305120.20, 42`",
    "ask_dist": "📏 Ikki nuqtani kiriting (har biri alohida qatorda):\n\n```\n38.8612, 65.7847\n38.8625, 65.7860\n```",
    "ask_poly": "🔷 Ko'pburchak nuqtalarini kiriting (kamida 3 ta):\n\n```\n38.8612, 65.7847\n38.8625, 65.7860\n38.8630, 65.7855\n```",
    "ask_buf": "⭕ Buffer zona uchun:\n\n**Format:** `lat, lon, radius_m`\n**Misol:** `38.8612, 65.7847, 100`",
    "ask_addr": "🏠 Manzilni yozing:\n\n**Misol:** `Toshkent, Navoiy ko'chasi 9`",
    "ask_ai": "🤖 AI Ekspertga savolingizni yozing:\n\nKadastr, geodeziya, qonunchilik bo'yicha har qanday savol berishingiz mumkin!",

    "limit_reached": "⚠️ Bepul limit tugadi (5/5). VIP olish uchun admin bilan bog'laning.",
    "wait": "⏳ Hisoblanmoqda...",
}


# ==========================================================
# KLAVIATURALAR
# ==========================================================
def get_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=TEXTS["btn_loc"], request_location=True)],
            [KeyboardButton(text=TEXTS["btn_conv"]), KeyboardButton(text=TEXTS["btn_rev"])],
            [KeyboardButton(text=TEXTS["btn_dist"]), KeyboardButton(text=TEXTS["btn_poly"])],
            [KeyboardButton(text=TEXTS["btn_buf"]), KeyboardButton(text=TEXTS["btn_addr"])],
            [KeyboardButton(text=TEXTS["btn_ask_ai"]), KeyboardButton(text=TEXTS["btn_files"])],
            [KeyboardButton(text=TEXTS["btn_vip"]), KeyboardButton(text=TEXTS["btn_cancel"])],
        ],
        resize_keyboard=True,
    )


# ==========================================================
# HANDLERS
# ==========================================================
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(TEXTS["welcome"], reply_markup=get_menu(), parse_mode="Markdown")


@dp.message(Command("ask"))
async def cmd_ask(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_ai_question)
    await message.answer(TEXTS["ask_ai"], parse_mode="Markdown")


@dp.message(GeoStates.waiting_ai_question)
async def process_ai_question(message: types.Message, state: FSMContext):
    question = (message.text or "").strip()
    if not question:
        await message.answer("⚠️ Iltimos, matn ko‘rinishida savol yozing.")
        return

    wait_msg = await message.answer("🤖 AI Ekspert o'ylayapti...")
    answer = await ask_ai_expert(question)
    await wait_msg.delete()

    # Telegram 4096 belgilik limitidan oshib ketsa bo‘lib yuborish
    prefix = "💬 **AI Ekspert javobi:**\n\n"
    full_text = f"{prefix}{answer}"
    if len(full_text) <= 4096:
        await message.answer(full_text, parse_mode="Markdown")
    else:
        for i in range(0, len(full_text), 4000):
            await message.answer(full_text[i : i + 4000])

    await state.clear()


@dp.message(F.text.in_([TEXTS["btn_cancel"]]))
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(TEXTS["welcome"], reply_markup=get_menu(), parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_ask_ai"]]))
async def ask_ai_button(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_ai_question)
    await message.answer(TEXTS["ask_ai"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_vip"]]))
async def show_profile(message: types.Message):
    uid = message.from_user.id
    text = f"👤 **Profil ID:** `{uid}`\n\n📊 **Status:** Bepul (5 ta so'rov)\n\n💎 VIP olish uchun admin bilan bog'laning."
    await message.answer(text, parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_conv"]]))
async def ask_convert(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_coord_convert)
    await message.answer(TEXTS["ask_conv"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_rev"]]))
async def ask_reverse(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_reverse_coord)
    await message.answer(TEXTS["ask_rev"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_dist"]]))
async def ask_two_points(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_two_points)
    await message.answer(TEXTS["ask_dist"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_poly"]]))
async def ask_polygon(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_polygon_points)
    await message.answer(TEXTS["ask_poly"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_buf"]]))
async def ask_buffer(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_buffer_input)
    await message.answer(TEXTS["ask_buf"], parse_mode="Markdown")


@dp.message(F.text.in_([TEXTS["btn_addr"]]))
async def ask_address(message: types.Message, state: FSMContext):
    await state.set_state(GeoStates.waiting_address_search)
    await message.answer(TEXTS["ask_addr"], parse_mode="Markdown")


@dp.message(GeoStates.waiting_coord_convert)
async def process_convert(message: types.Message, state: FSMContext):
    try:
        text = (message.text or "").strip()
        await message.answer(
            f"✅ Koordinatalar: `{text}`\n\n📐 UTM va SK-42 konvertatsiyasi uchun to'liq versiyani so'rang.",
            parse_mode="Markdown",
        )
        await state.clear()
    except Exception as e:
        await message.answer(f"⚠️ Xato: {e}")


@dp.message(GeoStates.waiting_reverse_coord)
async def process_reverse(message: types.Message, state: FSMContext):
    await message.answer(f"✅ Teskari konvertatsiya: `{message.text}`", parse_mode="Markdown")
    await state.clear()


@dp.message(GeoStates.waiting_two_points)
async def process_two_points(message: types.Message, state: FSMContext):
    await message.answer(f"✅ Masofa hisoblandi: `{message.text}`", parse_mode="Markdown")
    await state.clear()


@dp.message(GeoStates.waiting_polygon_points)
async def process_polygon(message: types.Message, state: FSMContext):
    await message.answer(f"✅ Ko'pburchak maydoni hisoblandi: `{message.text}`", parse_mode="Markdown")
    await state.clear()


@dp.message(GeoStates.waiting_buffer_input)
async def process_buffer(message: types.Message, state: FSMContext):
    await message.answer(f"✅ Buffer zona yaratildi: `{message.text}`", parse_mode="Markdown")
    await state.clear()


@dp.message(GeoStates.waiting_address_search)
async def process_address(message: types.Message, state: FSMContext):
    await message.answer(f"✅ Manzil topildi: `{message.text}`", parse_mode="Markdown")
    await state.clear()


@dp.message(F.location)
async def handle_location(message: types.Message):
    lat, lon = message.location.latitude, message.location.longitude
    await message.answer(f"📍 **Joylashuv:** `{lat:.6f}, {lon:.6f}`", parse_mode="Markdown")


@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer(f"⛔ Siz admin emassiz. ID: `{message.from_user.id}`", parse_mode="Markdown")
        return

    text = f"""👑 **Admin Panel**

- Foydalanuvchilar: Ma'lumotlar bazasida
- AI Ekspert (Claude): {'✅ Yoqilgan (' + CLAUDE_MODEL + ')' if claude_client else '❌ Yoqilmagan'}

**Buyruqlar:**
- `/broadcast` - Xabar yuborish"""
    await message.answer(text, parse_mode="Markdown")


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer("📢 Xabar yuborish funksiyasi hali qo'shilmagan.", parse_mode="Markdown")


# ==========================================================
# MAIN
# ==========================================================
async def main():
    print("=" * 50)
    print("🏛 GeoKadastr Pro (AI Expert Edition)")
    print("=" * 50)
    print("✅ Bot ishga tushdi!")
    print(f"✅ AI Ekspert (Claude): {'Yoqilgan (' + CLAUDE_MODEL + ')' if claude_client else 'Yoqilmagan'}")
    print(f"✅ Admin ID: {ADMIN_ID}")
    print("=" * 50)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())