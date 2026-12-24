from getpass import getpass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"


def main() -> None:
    print(f"Loyiha papkasi: {BASE_DIR}")
    print(f".env fayl yo'li: {ENV_PATH}\n")

    existing: dict[str, str] = {}
    if ENV_PATH.exists():
        for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            existing[key.strip()] = val.strip().strip('"').strip("'")

    current_token = existing.get("BOT_TOKEN") or existing.get("TOKEN") or ""
    current_gemini = existing.get("GEMINI_API_KEY") or ""

    bot_token = getpass(
        f"BOT_TOKEN kiriting [{'mavjud' if current_token else 'bo‘sh'}]: "
    ).strip().strip('"').strip("'")
    if not bot_token:
        bot_token = current_token

    gemini_key = getpass(
        f"GEMINI_API_KEY kiriting [{'mavjud' if current_gemini else 'ixtiyoriy'}]: "
    ).strip().strip('"').strip("'")
    if not gemini_key:
        gemini_key = current_gemini

    if not bot_token:
        raise ValueError("BOT_TOKEN kiritilmadi! @BotFather dan token olib kiriting.")

    lines = [
        f"BOT_TOKEN={bot_token}",
        f"TOKEN={bot_token}",
    ]
    if gemini_key:
        lines.append(f"GEMINI_API_KEY={gemini_key}")

    # Boshqa o'zgaruvchilar bo'lsa saqlab qolish
    for k, v in existing.items():
        if k not in {"BOT_TOKEN", "TOKEN", "GEMINI_API_KEY"} and v:
            lines.append(f"{k}={v}")

    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n✅ {ENV_PATH} muvaffaqiyatli yaratildi/yangilandi.")


if __name__ == "__main__":
    main()