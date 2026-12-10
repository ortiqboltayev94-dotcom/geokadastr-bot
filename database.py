import sqlite3
from datetime import date

DB_PATH = "geokadastr.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            phone TEXT,
            lang TEXT DEFAULT 'uz',
            is_vip INTEGER DEFAULT 0,
            daily_count INTEGER DEFAULT 0,
            last_date TEXT,
            total_requests INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    return conn


def init_db():
    conn = get_conn()
    conn.close()


def register_user(user_id: int, full_name: str, username: str = None):
    conn = get_conn()
    c = conn.cursor()
    today = str(date.today())
    c.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (user_id, full_name, username, last_date) VALUES (?, ?, ?, ?)",
            (user_id, full_name, username, today)
        )
    else:
        c.execute(
            "UPDATE users SET full_name = ?, username = ? WHERE user_id = ?",
            (full_name, username, user_id)
        )
    conn.commit()
    conn.close()


def get_user(user_id: int) -> dict:
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT user_id, full_name, phone, lang, is_vip, daily_count, last_date, total_requests FROM users WHERE user_id = ?",
        (user_id,)
    )
    row = c.fetchone()
    conn.close()
    today = str(date.today())
    if not row:
        register_user(user_id, "User")
        return {
            "user_id": user_id, "full_name": "User", "phone": None,
            "lang": "uz", "is_vip": 0, "daily_count": 0,
            "last_date": today, "total_requests": 0
        }
    daily_count = row[5] if row[6] == today else 0
    return {
        "user_id": row[0], "full_name": row[1], "phone": row[2],
        "lang": row[3] or "uz", "is_vip": row[4], "daily_count": daily_count,
        "last_date": row[6] or today, "total_requests": row[7]
    }


def set_lang(user_id: int, lang: str):
    conn = get_conn()
    conn.execute("UPDATE users SET lang = ? WHERE user_id = ?", (lang, user_id))
    conn.commit()
    conn.close()


def set_phone(user_id: int, phone: str):
    conn = get_conn()
    conn.execute("UPDATE users SET phone = ? WHERE user_id = ?", (phone, user_id))
    conn.commit()
    conn.close()


def set_vip(user_id: int, status: int):
    conn = get_conn()
    conn.execute("UPDATE users SET is_vip = ? WHERE user_id = ?", (status, user_id))
    conn.commit()
    conn.close()


def increment_usage(user_id: int):
    today = str(date.today())
    u = get_user(user_id)
    new_daily = (u["daily_count"] + 1) if u["last_date"] == today else 1
    conn = get_conn()
    conn.execute(
        "UPDATE users SET daily_count = ?, last_date = ?, total_requests = total_requests + 1 WHERE user_id = ?",
        (new_daily, today, user_id)
    )
    conn.commit()
    conn.close()


def check_and_increment_limit(user_id: int, *args, **kwargs):
    """Barcha foydalanuvchilarga cheklovsiz ruxsat beradi va so'rovni qayd etadi."""
    if user_id:
        try:
            increment_usage(user_id)
        except Exception:
            pass
    return True, None


def get_stats() -> dict:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*), SUM(is_vip), SUM(total_requests) FROM users")
    row = c.fetchone()
    conn.close()
    return {
        "total_users": row[0] or 0,
        "vip_users": row[1] or 0,
        "total_requests": row[2] or 0
    }


def get_all_users() -> list[int]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT user_id FROM users")
    rows = [r[0] for r in c.fetchall()]
    conn.close()
    return rows
