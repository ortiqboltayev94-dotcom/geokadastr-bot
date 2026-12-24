import hashlib
import hmac
import json
import time
from config import BOT_TOKEN
from typing import Dict, Any
from urllib.parse import parse_qsl
from fastapi import Header, HTTPException


def verify_telegram_init_data(init_data: str, bot_token: str) -> Dict[str, Any]:
    """Telegram Mini App initData imzosini HMAC-SHA256 orqali tekshiradi."""
    if not init_data:
        raise HTTPException(status_code=401, detail="Telegram initData yuborilmadi")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash or not received_hash.isascii():
        raise HTTPException(status_code=401, detail="initData ichida hash topilmadi")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(status_code=401, detail="initData imzosi noto'g'ri")

    user_raw = parsed.get("user")
    if not user_raw:
        raise HTTPException(status_code=401, detail="Foydalanuvchi ma'lumoti topilmadi")

    try:
        age = time.time() - int(parsed["auth_date"])
        user = json.loads(user_raw)
        if (
            not -30 <= age <= 3600
            or not isinstance(user, dict)
            or type(user.get("id")) is not int
            or user["id"] <= 0
        ):
            raise ValueError
    except (KeyError, ValueError, OverflowError):
        raise HTTPException(401, "Telegram sessiyasi eskirgan yoki noto‘g‘ri")
    return user


def get_current_user(
    x_telegram_init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
):
    if not BOT_TOKEN:
        raise HTTPException(503, "Telegram sozlanmagan")
    return verify_telegram_init_data(x_telegram_init_data, BOT_TOKEN)
