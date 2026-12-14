import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

_admin_raw = os.getenv("ADMIN_IDS", os.getenv("ADMIN_ID", "727858064"))
ADMIN_IDS: set[int] = {
    int(x.strip()) for x in str(_admin_raw).split(",") if x.strip().isdigit()
}

FREE_DAILY_LIMIT: int = int(os.getenv("FREE_DAILY_LIMIT", "5"))
DB_PATH: str = os.getenv("DB_PATH", "geokadastr.db")
TEMP_DIR: str = os.getenv("TEMP_DIR", "temp_geo")
PAYMENT_CARD: str = os.getenv("PAYMENT_CARD", "8600 0000 0000 0000")
ADMIN_CONTACT: str = os.getenv("ADMIN_CONTACT", "@admin")

# Kadastr Detektivi Mini App sozlamalari
GAME_BASE_URL: str = os.getenv(
    "GAME_BASE_URL",
    "https://SIZNING-TUNNEL-MANZILINGIZ.trycloudflare.com",
).strip().rstrip("/")
GAME_APP_URL: str = os.getenv("GAME_APP_URL", f"{GAME_BASE_URL}/game/app").strip()
ALLOW_DEV_AUTH: bool = os.getenv("ALLOW_DEV_AUTH", "0").strip() == "1"
