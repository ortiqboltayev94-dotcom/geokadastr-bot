"""User commands for saved cadastral objects, notes, history, alerts, and analytics."""

import os
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

import database as db

logger = logging.getLogger(__name__)
router = Router(name="user_tools")
ADMIN_IDS = {
    int(value.strip())
    for value in (os.getenv("ADMIN_IDS") or os.getenv("ADMIN_ID") or "").split(",")
    if value.strip().isdigit()
}


def _user_id(message: Message) -> int:
    return message.from_user.id if message.from_user else 0


@router.message(Command("favorite"))
async def add_favorite(message: Message) -> None:
    """Save an object: /favorite <cadastral number> [title]."""
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Foydalanish: /favorite <kadastr_raqami> [nom]")
        return
    cadastral_number = parts[1].strip()
    title = parts[2].strip() if len(parts) == 3 else None
    db.add_favorite(_user_id(message), cadastral_number, title)
    db.log_activity(_user_id(message), "favorite_added", target_value=cadastral_number)
    await message.answer(f"⭐ {cadastral_number} sevimlilarga saqlandi.")


@router.message(Command("favorites"))
async def list_favorites(message: Message) -> None:
    rows = db.get_favorites(_user_id(message))
    if not rows:
        await message.answer("Hozircha sevimli obyektlaringiz yo‘q. Saqlash: /favorite <kadastr_raqami> [nom]")
        return
    lines = ["⭐ Sevimli obyektlar:"]
    lines.extend(f"• {item['cadastral_number']}" + (f" — {item['title']}" if item["title"] else "") for item in rows)
    await message.answer("\n".join(lines))


@router.message(Command("unfavorite"))
async def remove_favorite(message: Message) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Foydalanish: /unfavorite <kadastr_raqami>")
        return
    number = parts[1].strip()
    db.remove_favorite(_user_id(message), number)
    await message.answer(f"🗑 {number} sevimlilardan olib tashlandi (agar saqlangan bo‘lsa).")


@router.message(Command("note"))
async def save_note(message: Message) -> None:
    """Save/update a private note: /note <number> | <note>"""
    raw = (message.text or "").partition(" ")[2]
    number, separator, note = raw.partition("|")
    number, note = number.strip(), note.strip()
    if not separator or not number or not note:
        await message.answer("Foydalanish: /note <kadastr_raqami> | <izoh>")
        return
    db.set_cadastral_note(_user_id(message), number, note)
    db.log_activity(_user_id(message), "note_saved", target_value=number)
    await message.answer(f"📝 {number} uchun shaxsiy izoh saqlandi.")


@router.message(Command("note_show"))
async def show_note(message: Message) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Foydalanish: /note_show <kadastr_raqami>")
        return
    number = parts[1].strip()
    entry = db.get_cadastral_note(_user_id(message), number)
    await message.answer(f"📝 {number}:\n{entry['note']}" if entry else "Bu obyekt uchun izoh topilmadi.")


@router.message(Command("history"))
async def search_history(message: Message) -> None:
    rows = db.get_search_history(_user_id(message), limit=20)
    if not rows:
        await message.answer("Qidiruv tarixi hozircha bo‘sh.")
        return
    lines = ["🕘 So‘nggi qidiruvlar:"]
    lines.extend(f"• {row['query']}" + (f" — {row['region']}" if row["region"] else "") for row in rows)
    await message.answer("\n".join(lines))


@router.message(Command("watch"))
async def add_watch(message: Message) -> None:
    """Subscribe to admin-published updates: /watch region|object <value>."""
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or parts[1].lower() not in {"region", "object"}:
        await message.answer("Foydalanish: /watch region <hudud>\n yoki /watch object <kadastr_raqami>")
        return
    target_type, value = parts[1].lower(), parts[2].strip()
    if not value or len(value) > 200:
        await message.answer("Hudud yoki obyekt nomi 1–200 belgi bo‘lishi kerak.")
        return
    db.subscribe(_user_id(message), target_type, value)
    db.log_activity(_user_id(message), "watch_added", region=value if target_type == "region" else None, target_value=value)
    await message.answer(f"🔔 {target_type}: {value} uchun bildirishnoma kuzatuvi yoqildi.")


@router.message(Command("unwatch"))
async def remove_watch(message: Message) -> None:
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or parts[1].lower() not in {"region", "object"}:
        await message.answer("Foydalanish: /unwatch region <hudud>\n yoki /unwatch object <kadastr_raqami>")
        return
    db.unsubscribe(_user_id(message), parts[1].lower(), parts[2].strip())
    await message.answer("🔕 Kuzatuv o‘chirildi.")


@router.message(Command("watchlist"))
async def list_watches(message: Message) -> None:
    rows = db.get_subscriptions(_user_id(message))
    if not rows:
        await message.answer("Faol kuzatuvlar yo‘q. /watch buyrug‘i bilan qo‘shing.")
        return
    await message.answer("🔔 Kuzatuvlaringiz:\n" + "\n".join(f"• {r['target_type']}: {r['target_value']}" for r in rows))


@router.message(Command("stats"))
async def stats(message: Message) -> None:
    if _user_id(message) not in ADMIN_IDS:
        await message.answer("Bu buyruq faqat administrator uchun.")
        return
    totals = db.get_stats()
    active = db.get_active_users(7)
    regions = db.get_popular_regions(10)
    region_lines = [f"• {r['region']}: {r['count']}" for r in regions] or ["• Hali ma’lumot yo‘q"]
    await message.answer(
        "📊 Bot statistikasi\n"
        f"Foydalanuvchilar: {totals['total_users']}\n"
        f"VIP: {totals['vip_users']}\n"
        f"So‘rovlar: {totals['total_requests']}\n"
        f"Oxirgi 7 kunda faol: {active}\n\n"
        "Eng ko‘p so‘ralgan hududlar:\n" + "\n".join(region_lines)
    )


@router.message(Command("notify"))
async def admin_notify(message: Message) -> None:
    """Send an update to watchers: /notify region|object|value|message."""
    if _user_id(message) not in ADMIN_IDS:
        await message.answer("Bu buyruq faqat administrator uchun.")
        return
    raw = (message.text or "").partition(" ")[2]
    fields = [part.strip() for part in raw.split("|", 3)]
    if len(fields) != 4 or fields[0] not in {"region", "object"} or not all(fields):
        await message.answer("Foydalanish: /notify region|Toshkent|Yangilik matni\nObyekt uchun: /notify object|raqam|Yangilik matni")
        return
    target_type, target_value, body = fields[0], fields[1], fields[2] + " | " + fields[3] if len(fields) > 3 else ""
    # The standard format has three fields after the command: type|value|message.
    # Accept both three and four fields, preserving separators in the message.
    if len(fields) == 4:
        body = fields[2] + " | " + fields[3]
    conn = db.get_conn()
    try:
        cursor = conn.execute(
            "SELECT user_id FROM subscriptions WHERE active = 1 AND target_type = ? AND lower(target_value) = lower(?)",
            (target_type, target_value),
        )
        recipients = [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()
    delivered = 0
    failed = 0
    for user_id in recipients:
        try:
            await message.bot.send_message(user_id, f"🔔 Yangilanish — {target_value}\n\n{body}")
            delivered += 1
        except Exception as exc:
            logger.info("Notification delivery failed for user %s: %s", user_id, exc)
            failed += 1
    db.log_activity(_user_id(message), "notification_sent", region=target_value if target_type == "region" else None, target_value=target_value)
    await message.answer(f"✅ Yuborildi: {delivered}; yetkazilmadi: {failed}; kuzatuvchilar: {len(recipients)}.")
