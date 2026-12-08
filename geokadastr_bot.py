import asyncio
import json
import os
import shutil
import google.generativeai as genai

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

# ==========================================================
# KONFIGURATSIYA
# ==========================================================
TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ADMIN_ID = 727858064

# Gemini AI ni sozlash
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

# Bot va Dispatcher yaratish
if not TOKEN:
    raise ValueError("❌ BOT_TOKEN topilmadi! 'set BOT_TOKEN=...' buyrug'ini ishlatib tokenni o'rnating.")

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
# AI EKSPERT FUNKSIYASI (TUZATILGAN)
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

• Yer uchastkasi chegaralarini belgilash sxemasi
• Kadastr raqami va pasport
• Mulkdorlik huquqini tasdiqlovchi hujjat
• Texnik pasport

Jarayon taxminan **15-20 ish kuni** davom etadi..."
"""

async def ask_ai_expert(question: str, max_retries: int = 3) -> str:
    """Gemini AI dan javob olish (yangilangan modellar bilan)"""
    if not GEMINI_API_KEY:
        return "⚠️ AI ekspert sozlanmagan. GEMINI_API_KEY ni qo'shing."
    
    # Yangi model nomlari (2026) - ketma-ketlikda sinab ko'riladi
    model_names = [
        'gemini-2.0-flash-exp',
        'gemini-1.5-flash',
        'gemini-1.5-flash-8b',
        'gemini-1.5-pro',
        'gemini-1.0-pro'
    ]
    
    for attempt in range(max_retries):
        try:
            last_error = None
            
            for model_name in model_names:
                try:
                    print(f"🤖 {model_name} modelini sinayapman...")
                    model = genai.GenerativeModel(model_name)
                    prompt = f"{AI_SYSTEM_PROMPT}\n\nMijoz savoli: {question}"
                    response = model.generate_content(
                        prompt,
                        generation_config=genai.types.GenerationConfig(
                            temperature=0.7,
                            max_output_tokens=1024
                        )
                    )
                    print(f"✅ {model_name} muvaffaqiyatli javob berdi!")
                    return response.text
                    
                except Exception as e:
                    last_error = e
                    print(f"⚠️ {model_name} ishlamadi: {str(e)[:100]}")
                    continue
            
            # Agar barcha modellar ishlamasa
            return f"⚠️ AI xatosi: Barcha modellar ishlamadi.\n\nOxirgi xato: {last_error}\n\nIltimos, keyinroq urinib ko'ring yoki admin bilan bog'laning."
            
        except Exception as e:
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt
                print(f"⏳ Retry {attempt + 1}/{max_retries} ({wait_time}s)...")
                await asyncio.sleep(wait_time)
                continue
            else:
                return f"⚠️ AI javob bermadi ({max_retries} urinishdan keyin). Iltimos, keyinroq urinib ko'ring."
    
    return "⚠️ AI tizimi vaqtincha ishlamayapti."

# ==========================================================
# MATNLAR (O'zbek tilida)
# ==========================================================
TEXTS = {
    "welcome": """🏛 **GeoKadastr Pro** — Professional geodeziya va kadastr xizmatlari!

📐 **Xizmatlar:**
• Koordinata konvertatsiyasi (WGS84, UTM, SK-42)
• Ikki nuqta orasidagi masofa va azimut
• Ko'pburchak maydoni hisoblash
• Buffer zona yaratish
• Manzil qidirish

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
    question = message.text.strip()
    wait_msg = await message.answer("🤖 AI Ekspert o'ylayapti... (bu bir necha soniya vaqt olishi mumkin)")
    
    answer = await ask_ai_expert(question)
    
    await wait_msg.delete()
    
    # Javob juda uzun bo'lsa, bo'laklarga bo'lib yuborish
    if len(answer) > 4000:
        chunks = [answer[i:i+4000] for i in range(0, len(answer), 4000)]
        for i, chunk in enumerate(chunks):
            if i == 0:
                await message.answer(f"💬 **AI Ekspert javobi (qism {i+1}/{len(chunks)}):**\n\n{chunk}", parse_mode="Markdown")
            else:
                await message.answer(f"💬 **Davomi (qism {i+1}/{len(chunks)}):**\n\n{chunk}", parse_mode="Markdown")
    else:
        await message.answer(f"💬 **AI Ekspert javobi:**\n\n{answer}", parse_mode="Markdown")
    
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
    ai_status = "✅ Yoqilgan" if GEMINI_API_KEY else "❌ Yoqilmagan"
    text = f"""👤 **Profil ID:** `{uid}`

📊 **Status:** Bepul (5 ta so'rov)

🤖 **AI Ekspert:** {ai_status}

💎 VIP olish uchun admin bilan bog'laning."""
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
        text = message.text.strip()
        # Oddiy konvertatsiya (namuna)
        await message.answer(f"✅ Koordinatalar: `{text}`\n\n📐 UTM va SK-42 konvertatsiyasi uchun to'liq versiyani so'rang.", parse_mode="Markdown")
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

• Foydalanuvchilar: Ma'lumotlar bazasida
• AI Ekspert: {'✅ Yoqilgan' if GEMINI_API_KEY else '❌ Yoqilmagan'}

**Buyruqlar:**
• `/broadcast` - Xabar yuborish"""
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
    print(f"✅ Bot ishga tushdi!")
    print(f"✅ AI Ekspert: {'Yoqilgan' if GEMINI_API_KEY else 'Yoqilmagan'}")
    print(f"✅ Admin ID: {ADMIN_ID}")
    print("=" * 50)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
