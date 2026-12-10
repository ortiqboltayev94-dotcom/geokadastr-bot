import hashlib
import hmac
import json
import os
from typing import Dict, Any
from urllib.parse import parse_qsl
from fastapi import Header, HTTPException


def verify_telegram_init_data(init_data: str, bot_token: str) -> Dict[str, Any]:
    """Telegram Mini App initData imzosini HMAC-SHA256 orqali tekshiradi."""
    if not init_data:
        raise HTTPException(status_code=401, detail="Telegram initData yuborilmadi")

    parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="initData ichida hash topilmadi")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(status_code=401, detail="initData imzosi noto'g'ri")

    user_raw = parsed.get("user")
    if not user_raw:
        raise HTTPException(status_code=401, detail="Foydalanuvchi ma'lumoti topilmadi")

    return json.loads(user_raw)


def get_current_user(
    x_telegram_init_data: str = Header(default="", alias="X-Telegram-Init-Data"),
    x_dev_user_id: int = Header(default=0, alias="X-Dev-User-Id"),
    x_dev_username: str = Header(default="", alias="X-Dev-Username"),
) -> Dict[str, Any]:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    allow_dev = os.getenv("ALLOW_DEV_AUTH", "1").strip() == "1"

    if x_telegram_init_data:
        if not bot_token:
            raise HTTPException(status_code=500, detail="Serverda BOT_TOKEN sozlanmagan")
        return verify_telegram_init_data(x_telegram_init_data, bot_token)

    if allow_dev and x_dev_user_id > 0:
        return {
            "id": x_dev_user_id,
            "username": x_dev_username or f"detektiv_{x_dev_user_id}",
        }

    raise HTTPException(
        status_code=401,
        detail="Avtorizatsiya o'tmadi: Telegram initData yoki X-Dev-User-Id yuboring",
    )