<<<<<<< HEAD
import os
=======
>>>>>>> 4f93ae56166cb1c34588577cb027b59d6579115d
from aiogram import Router, F
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)
<<<<<<< HEAD

router = Router()

# Tunnel (cloudflared / ngrok) yoki server manzilingizni shu yerga yozing
GAME_BASE_URL = os.getenv(
    "GAME_BASE_URL",
    "https://SIZNING-TUNNEL-MANZILINGIZ.trycloudflare.com",
).rstrip("/")

GAME_APP_URL = f"{GAME_BASE_URL}/game/app"

=======
from config import GAME_APP_URL

router = Router()

>>>>>>> 4f93ae56166cb1c34588577cb027b59d6579115d

def detektiv_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Kadastr Detektivi: AI bilan duel",
                    web_app=WebAppInfo(url=GAME_APP_URL),
                )
            ]
        ]
    )


@router.message(F.text.in_({"/detektiv", "/game"}))
async def open_detektiv_cmd(message: Message) -> None:
    await message.answer(
        "<b>Kadastr Detektivi: AI bilan duel</b>\n\n"
        "• <b>1. Tergov</b> — dalillarni oching, hukm chiqaring va tortishuv maydonini (m²) hisoblang.\n"
        "• <b>2. Duel</b> — xaritada yangi chegara poligonini chizing va ball to‘plang.\n\n"
        "O‘yinni boshlash uchun pastdagi tugmani bosing:",
        reply_markup=detektiv_keyboard(),
        parse_mode="HTML",
<<<<<<< HEAD
    )
=======
    )
>>>>>>> 4f93ae56166cb1c34588577cb027b59d6579115d
