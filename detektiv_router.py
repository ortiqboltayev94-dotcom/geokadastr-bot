from aiogram import Router, F
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)
from config import GAME_APP_URL

router = Router()


def detektiv_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Kadastr Detektivi: Geometrik duel",
                    web_app=WebAppInfo(url=GAME_APP_URL),
                )
            ]
        ]
    )


@router.message(F.text.in_({"/detektiv", "/game"}))
async def open_detektiv_cmd(message: Message) -> None:
    if not GAME_APP_URL.startswith("https://"):
        await message.answer("O‘yin manzili hali sozlanmagan.")
        return
    await message.answer(
        "<b>Kadastr Detektivi: Geometrik duel</b>\n\n"
        "• <b>1. Tergov</b> — dalillarni oching, hukm chiqaring va tortishuv maydonini (m²) hisoblang.\n"
        "• <b>2. Duel</b> — xaritada yangi chegara poligonini chizing va ball to‘plang.\n\n"
        "O‘yinni boshlash uchun pastdagi tugmani bosing:",
        reply_markup=detektiv_keyboard(),
        parse_mode="HTML",
    )
