import sqlite3
from datetime import date

DB_PATH = "geokadastr.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            phone TEXT DEFAULT '',
            lang TEXT DEFAULT '',
            is_vip INTEGER DEFAULT 0,
            daily_count INTEGER DEFAULT 0,
            last_date TEXT,
            total_requests INTEGER DEFAULT 0
        )
    """)
    # Agar eski bazada phone ustuni bo'lmasa, avtomatik qo'shadi
    try:
        c.execute("ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()


def register_user(user_id: int, full_name: str, username: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    today = str(date.today())
    c.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (user_id, full_name, username, last_date) VALUES (?, ?, ?, ?)",
            (user_id, full_name, username or "", today)
        )
    conn.commit()
    conn.close()


def get_user(user_id: int) -> dict:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT user_id, full_name, phone, lang, is_vip, daily_count, last_date, total_requests FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return {"user_id": user_id, "full_name": "", "phone": "", "lang": "", "is_vip": 0, "daily_count": 0, "last_date": str(date.today()), "total_requests": 0}
    return {
        "user_id": row[0], "full_name": row[1], "phone": row[2] or "",
        "lang": row[3] or "", "is_vip": row[4], "daily_count": row[5],
        "last_date": row[6], "total_requests": row[7]
    }


def set_language(user_id: int, lang: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang, user_id))
    conn.commit()
    conn.close()


def set_phone(user_id: int, phone: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET phone = ? WHERE user_id = ?", (phone, user_id))
    conn.commit()
    conn.close()


def set_vip(user_id: int, status: int = 1):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET is_vip = ? WHERE user_id = ?", (status, user_id))
    conn.commit()
    conn.close()


def check_and_increment_limit(user_id: int, free_limit: int = 5) -> tuple[bool, int]:
    user = get_user(user_id)
    today = str(date.today())
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    daily = user["daily_count"] if user["last_date"] == today else 0

    if user["is_vip"] == 1:
        c.execute(
            "UPDATE users SET daily_count = ?, last_date = ?, total_requests = total_requests + 1 WHERE user_id = ?",
            (daily + 1, today, user_id)
        )
        conn.commit()
        conn.close()
        return True, -1

    if daily >= free_limit:
        conn.close()
        return False, 0

    c.execute(
        "UPDATE users SET daily_count = ?, last_date = ?, total_requests = total_requests + 1 WHERE user_id = ?",
        (daily + 1, today, user_id)
    )
    conn.commit()
    conn.close()
    return True, free_limit - (daily + 1)


def get_stats() -> dict:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    today = str(date.today())
    c.execute("SELECT COUNT(*) FROM users")
    total_users = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE last_date = ?", (today,))
    active_today = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE is_vip = 1")
    vip_users = c.fetchone()[0]
    c.execute("SELECT SUM(total_requests) FROM users")
    total_reqs = c.fetchone()[0] or 0
    conn.close()
    return {
        "total_users": total_users,
        "active_today": active_today,
        "vip_users": vip_users,
        "total_reqs": total_reqs
    }


def get_all_user_ids() -> list[int]:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT user_id FROM users")
    ids = [r[0] for r in c.fetchall()]
    conn.close()
    return ids