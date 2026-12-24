import os
from pathlib import Path

_env_file = Path(__file__).with_name(".env")
if _env_file.is_file():
    from dotenv import load_dotenv

    load_dotenv(_env_file)

BOT_TOKEN: str = (os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

_admin_raw = os.getenv("ADMIN_IDS", os.getenv("ADMIN_ID", ""))
ADMIN_IDS: set[int] = {
    int(x.strip()) for x in str(_admin_raw).split(",") if x.strip().isdigit()
}

FREE_DAILY_LIMIT: int = int(os.getenv("FREE_DAILY_LIMIT", "5"))
DB_PATH: str = os.getenv("DB_PATH", "geokadastr.db")
TEMP_DIR: str = os.getenv("TEMP_DIR", "temp_geo")
PAYMENT_CARD: str = os.getenv("PAYMENT_CARD", "8600 0000 0000 0000")
ADMIN_CONTACT: str = os.getenv("ADMIN_CONTACT", "@admin")

RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
GAME_BASE_URL = (
    os.getenv("GAME_BASE_URL", "").strip().rstrip("/") or RENDER_EXTERNAL_URL
)
GAME_APP_URL = os.getenv("GAME_APP_URL", "").strip() or (
    f"{GAME_BASE_URL}/game/app" if GAME_BASE_URL else ""
)
GAME_DB_PATH = os.getenv("GAME_DB_PATH", "kadastr_game.db")
