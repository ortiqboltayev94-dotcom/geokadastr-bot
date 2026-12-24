from typing import Optional

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config import ADMIN_IDS, DB_PATH
from materials_db import (
    add_or_update_price,
    add_store,
    compare_material_prices,
    get_districts,
    get_regions,
)

shop_router = Router()


class ShopStates(StatesGroup):
    waiting_material_query = State()
    waiting_admin_store = State()
    waiting_admin_price = State()


def shop_scope_keyboard(region: Optional[str], district: Optional[str]) -> InlineKeyboardMarkup:
    if region and district:
        scope_label = f"📍 {region}, {district}"
    elif region:
        scope_label = f"📍 {region}"
    else:
        scope_label = "🌍 Barcha hududlar"

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Hudud: {scope_label}", callback_data="shop:pick_region")],
            [
                InlineKeyboardButton(text="🌍 Barcha hududlar", callback_data="shop:all_regions"),
                InlineKeyboardButton(text="🔎 Material qidirish", callback_data="shop:search"),
            ],
        ]
    )


def format_price_comparison(results: list[dict], query: str, scope_text: str) -> str:
    if not results:
        return (
            f"🏪 **Qurilish materiallari do‘konlari**\n"
            f"• Hudud: {scope_text}\n"
            f"• So‘rov: `{query}`\n\n"
            f"⚠️ Bu so‘rov bo‘yicha hozircha narxlar kiritilmagan."
        )

    minimums = {}
    lines = [
        f"🏪 **Narxlar solishtiruvi: `{query}`**",
        f"• Hudud: {scope_text}",
        f"• Topilgan takliflar: `{len(results)}` ta\n",
    ]

    for idx, item in enumerate(results[:15], start=1):
        price = float(item["price"])
        currency = item["currency"] or "UZS"
        key=(item["material_name"].casefold(), item["unit"].casefold(), currency)
        min_price=minimums.setdefault(key, price)
        diff = price - min_price
        pct = (diff / min_price * 100.0) if min_price > 0 else 0.0
        badge = "🏆 Eng arzon" if price == min_price else f"+{diff:,.0f} {currency} (+{pct:.1f}%)"
        phone_part = f" | 📞 `{item['phone']}`" if item.get("phone") else ""
        delivery_part = f"\n   • Yetkazib berish: {item['delivery_info']}" if item.get("delivery_info") else ""
        lines.append(
            f"{idx}. **{item['store_name']}** ({item['district']}, {item['region']})\n"
            f"   • Material: {item['material_name']} ({item['unit']})\n"
            f"   • Narx: **`{price:,.0f} {currency}`** — {badge}{phone_part}{delivery_part}"
        )

    return "\n\n".join(lines)


@shop_router.message(F.text == "🏪 Qurilish materiallari")
async def open_materials_shop(message: types.Message, state: FSMContext):
    data = await state.get_data()
    region = data.get("shop_region")
    district = data.get("shop_district")
    scope = f"{region}, {district}" if (region and district) else (region or "Barcha hududlar")

    await state.set_state(ShopStates.waiting_material_query)
    await message.answer(
        f"🏪 **Qurilish materiallari do‘konlari**\n\n"
        f"Joriy hudud: **{scope}**\n"
        f"Qidirilayotgan material nomini yozing (masalan: `sement`, `g'isht`, `armatura`, `tunikafon`) "
        f"yoki pastdagi tugma orqali hududni tanlang:",
        reply_markup=shop_scope_keyboard(region, district),
        parse_mode="Markdown",
    )


@shop_router.callback_query(F.data == "shop:all_regions")
async def cb_shop_all_regions(callback: types.CallbackQuery, state: FSMContext):
    await state.update_data(shop_region=None, shop_district=None)
    await state.set_state(ShopStates.waiting_material_query)
    await callback.message.edit_text(
        "🌍 Hudud **Barcha hududlar** etib belgilandi.\nMaterial nomini yozing:",
        reply_markup=shop_scope_keyboard(None, None),
        parse_mode="Markdown",
    )
    await callback.answer()


@shop_router.callback_query(F.data == "shop:pick_region")
async def cb_shop_pick_region(callback: types.CallbackQuery):
    regions = get_regions(DB_PATH)
    if not regions:
        await callback.answer("Hozircha bazada hududlar yo'q.", show_alert=True)
        return
    rows = [
        [InlineKeyboardButton(text=reg, callback_data=f"shop:reg:{reg}")]
        for reg in regions[:20]
    ]
    rows.append([InlineKeyboardButton(text="🌍 Barcha hududlar", callback_data="shop:all_regions")])
    await callback.message.edit_text(
        "📍 **Viloyatni tanlang:**",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        parse_mode="Markdown",
    )
    await callback.answer()


@shop_router.callback_query(F.data.startswith("shop:reg:"))
async def cb_shop_select_region(callback: types.CallbackQuery, state: FSMContext):
    region = callback.data.split(":", 2)[2]
    await state.update_data(shop_region=region, shop_district=None)
    districts = get_districts(region, DB_PATH)
    if not districts:
        await state.set_state(ShopStates.waiting_material_query)
        await callback.message.edit_text(
            f"📍 Hudud: **{region}**\nEndi material nomini yozing:",
            reply_markup=shop_scope_keyboard(region, None),
            parse_mode="Markdown",
        )
        await callback.answer()
        return

    rows = [
        [InlineKeyboardButton(text=dist, callback_data=f"shop:dist:{dist}")]
        for dist in districts[:25]
    ]
    rows.append([InlineKeyboardButton(text="Butun viloyat bo'yicha", callback_data="shop:dist:__ALL__")])
    await callback.message.edit_text(
        f"📍 Viloyat: **{region}**\nTumanni tanlang:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        parse_mode="Markdown",
    )
    await callback.answer()


@shop_router.callback_query(F.data.startswith("shop:dist:"))
async def cb_shop_select_district(callback: types.CallbackQuery, state: FSMContext):
    dist_val = callback.data.split(":", 2)[2]
    district = None if dist_val == "__ALL__" else dist_val
    await state.update_data(shop_district=district)
    await state.set_state(ShopStates.waiting_material_query)
    data = await state.get_data()
    region = data.get("shop_region")
    scope = f"{region}, {district}" if (region and district) else (region or "Barcha hududlar")
    await callback.message.edit_text(
        f"✅ Hudud tanlandi: **{scope}**\nMaterial nomini yozing:",
        reply_markup=shop_scope_keyboard(region, district),
        parse_mode="Markdown",
    )
    await callback.answer()


@shop_router.callback_query(F.data == "shop:search")
async def cb_shop_search_prompt(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(ShopStates.waiting_material_query)
    await callback.message.answer("🔎 Qidirilayotgan material nomini kiriting:")
    await callback.answer()


@shop_router.message(ShopStates.waiting_material_query)
async def process_material_search(message: types.Message, state: FSMContext):
    query = (message.text or "").strip()
    if not query:
        await message.answer("⚠️ Material nomini matn ko‘rinishida yozing.")
        return
    data = await state.get_data()
    region = data.get("shop_region")
    district = data.get("shop_district")
    scope = f"{region}, {district}" if (region and district) else (region or "Barcha hududlar")

    results = compare_material_prices(query=query, region=region, district=district, db_path=DB_PATH)
    text = format_price_comparison(results, query=query, scope_text=scope)
    await message.answer(text, reply_markup=shop_scope_keyboard(region, district), parse_mode="Markdown")


@shop_router.message(Command("add_store"))
async def cmd_add_store(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(ShopStates.waiting_admin_store)
    await message.answer(
        "🏪 Yangi do‘kon qo‘shish formati (`|` bilan ajrating):\n"
        "`Do'kon nomi | Viloyat | Tuman | Manzil | Telefon | Yetkazib berish`\n\n"
        "Masalan:\n"
        "`Baraka Qurilish | Qashqadaryo | Yakkabog' | Markaziy ko'cha 12 | +998901234567 | Bor`",
        parse_mode="Markdown",
    )


@shop_router.message(ShopStates.waiting_admin_store)
async def process_admin_store(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    parts = [p.strip() for p in (message.text or "").split("|")]
    if len(parts) < 3:
        await message.answer("⚠️ Kamida `Do'kon nomi | Viloyat | Tuman` kiriting.")
        return
    try:
        store_id = add_store(
            name=parts[0],
            region=parts[1],
            district=parts[2],
            address=parts[3] if len(parts) > 3 else "",
            phone=parts[4] if len(parts) > 4 else "",
            delivery_info=parts[5] if len(parts) > 5 else "",
            db_path=DB_PATH,
        )
        await message.answer(f"✅ Do‘kon qo‘shildi. ID: `{store_id}`", parse_mode="Markdown")
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ Xato: {exc}")


@shop_router.message(Command("set_price"))
async def cmd_set_price(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(ShopStates.waiting_admin_price)
    await message.answer(
        "💰 Narx kiritish/yangilash formati (`|` bilan ajrating):\n"
        "`store_id | Kategoriya | Material nomi | Birlik | Narx | Valyuta`\n\n"
        "Masalan:\n"
        "`1 | Sement | Portlandsement M400 | qop (50kg) | 48000 | UZS`",
        parse_mode="Markdown",
    )


@shop_router.message(ShopStates.waiting_admin_price)
async def process_admin_price(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await state.clear()
        return
    parts = [p.strip() for p in (message.text or "").split("|")]
    if len(parts) < 5 or not parts[0].isdigit():
        await message.answer("⚠️ Format noto‘g‘ri. `store_id | Kategoriya | Material nomi | Birlik | Narx` kiriting.")
        return
    try:
        price_val = float(parts[4].replace(" ", "").replace(",", ""))
        price_id = add_or_update_price(
            store_id=int(parts[0]),
            category=parts[1],
            material_name=parts[2],
            unit=parts[3],
            price=price_val,
            currency=parts[5] if len(parts) > 5 and parts[5] else "UZS",
            db_path=DB_PATH,
        )
        await message.answer(f"✅ Narx saqlandi (Yozuv ID: `{price_id}`).", parse_mode="Markdown")
        await state.clear()
    except Exception as exc:
        await message.answer(f"⚠️ Xato: {exc}")
