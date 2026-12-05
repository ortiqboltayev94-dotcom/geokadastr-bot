import sqlite3
from datetime import date, datetime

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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            cadastral_number TEXT NOT NULL,
            title TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, cadastral_number)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS search_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            query TEXT NOT NULL,
            region TEXT,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cadastral_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            cadastral_number TEXT NOT NULL,
            note TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, cadastral_number)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            target_type TEXT NOT NULL,
            target_value TEXT NOT NULL,
            active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, target_type, target_value)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS activity_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            region TEXT,
            target_value TEXT,
            created_at TEXT NOT NULL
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
            (user_id, full_name, username, today),
        )
    else:
        c.execute(
            "UPDATE users SET full_name = ?, username = ? WHERE user_id = ?",
            (full_name, username, user_id),
        )
    conn.commit()
    conn.close()


def get_user(user_id: int) -> dict:
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT user_id, full_name, phone, lang, is_vip, daily_count, last_date, total_requests FROM users WHERE user_id = ?",
        (user_id,),
    )
    row = c.fetchone()
    conn.close()
    today = str(date.today())
    if not row:
        register_user(user_id, "User")
        return {
            "user_id": user_id, "full_name": "User", "phone": None,
            "lang": "uz", "is_vip": 0, "daily_count": 0,
            "last_date": today, "total_requests": 0,
        }
    daily_count = row[5] if row[6] == today else 0
    return {
        "user_id": row[0], "full_name": row[1], "phone": row[2],
        "lang": row[3] or "uz", "is_vip": row[4], "daily_count": daily_count,
        "last_date": row[6] or today, "total_requests": row[7],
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
    conn = get_conn()
    today = str(date.today())
    u = get_user(user_id)
    new_daily = (u["daily_count"] + 1) if u["last_date"] == today else 1
    conn.execute(
        "UPDATE users SET daily_count = ?, last_date = ?, total_requests = total_requests + 1 WHERE user_id = ?",
        (new_daily, today, user_id),
    )
    conn.commit()
    conn.close()


def get_stats() -> dict:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*), SUM(is_vip), SUM(total_requests) FROM users")
    row = c.fetchone()
    c.execute("SELECT COUNT(*) FROM activity_events")
    activity_count = c.fetchone()[0]
    conn.close()
    return {
        "total_users": row[0] or 0,
        "vip_users": row[1] or 0,
        "total_requests": row[2] or 0,
        "activity_events": activity_count,
    }


def get_all_users() -> list[int]:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT user_id FROM users")
    rows = [r[0] for r in c.fetchall()]
    conn.close()
    return rows


def log_activity(user_id: int, event_type: str, region: str = None, target_value: str = None):
    conn = get_conn()
    conn.execute(
        "INSERT INTO activity_events (user_id, event_type, region, target_value, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, event_type, region, target_value, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def add_search_history(user_id: int, query: str, region: str = None):
    conn = get_conn()
    conn.execute(
        "INSERT INTO search_history (user_id, query, region, created_at) VALUES (?, ?, ?, ?)",
        (user_id, query[:500], region, datetime.utcnow().isoformat()),
    )
    conn.execute("DELETE FROM search_history WHERE id NOT IN (SELECT id FROM search_history WHERE user_id = ? ORDER BY id DESC LIMIT 50)", (user_id,))
    conn.commit()
    conn.close()


def get_search_history(user_id: int, limit: int = 20):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT query, region, created_at FROM search_history WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit))
    rows = c.fetchall()
    conn.close()
    return [{"query": r[0], "region": r[1], "created_at": r[2]} for r in rows]


def add_favorite(user_id: int, cadastral_number: str, title: str = None):
    conn = get_conn()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO favorites (user_id, cadastral_number, title, created_at) VALUES (?, ?, ?, ?)",
            (user_id, cadastral_number[:100], title, datetime.utcnow().isoformat()),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def remove_favorite(user_id: int, cadastral_number: str):
    conn = get_conn()
    conn.execute("DELETE FROM favorites WHERE user_id = ? AND cadastral_number = ?", (user_id, cadastral_number))
    conn.commit()
    conn.close()


def get_favorites(user_id: int, limit: int = 50):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT cadastral_number, title, created_at FROM favorites WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit))
    rows = c.fetchall()
    conn.close()
    return [{"cadastral_number": r[0], "title": r[1], "created_at": r[2]} for r in rows]


def set_cadastral_note(user_id: int, cadastral_number: str, note: str):
    conn = get_conn()
    now = datetime.utcnow().isoformat()
    conn.execute("""
        INSERT INTO cadastral_notes (user_id, cadastral_number, note, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(user_id, cadastral_number) DO UPDATE SET
            note = excluded.note,
            updated_at = excluded.updated_at
    """, (user_id, cadastral_number[:100], note[:2000], now, now))
    conn.commit()
    conn.close()


def get_cadastral_note(user_id: int, cadastral_number: str):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT note, updated_at FROM cadastral_notes WHERE user_id = ? AND cadastral_number = ?", (user_id, cadastral_number))
    row = c.fetchone()
    conn.close()
    return {"note": row[0], "updated_at": row[1]} if row else None


def subscribe(user_id: int, target_type: str, target_value: str):
    conn = get_conn()
    conn.execute("""
        INSERT INTO subscriptions (user_id, target_type, target_value, active, created_at)
        VALUES (?, ?, ?, 1, ?)
        ON CONFLICT(user_id, target_type, target_value) DO UPDATE SET active = 1
    """, (user_id, target_type, target_value[:200], datetime.utcnow().isoformat()))
    conn.commit()
    conn.close()


def unsubscribe(user_id: int, target_type: str, target_value: str):
    conn = get_conn()
    conn.execute("UPDATE subscriptions SET active = 0 WHERE user_id = ? AND target_type = ? AND target_value = ?", (user_id, target_type, target_value))
    conn.commit()
    conn.close()


def get_subscriptions(user_id: int):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT target_type, target_value, created_at FROM subscriptions WHERE user_id = ? AND active = 1 ORDER BY id DESC", (user_id,))
    rows = c.fetchall()
    conn.close()
    return [{"target_type": r[0], "target_value": r[1], "created_at": r[2]} for r in rows]


def get_active_users(days: int = 7):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT COUNT(DISTINCT user_id) FROM activity_events WHERE created_at >= ?",
        ((datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0).date().fromordinal(date.today().toordinal() - days).isoformat()),),
    )
    count = c.fetchone()[0]
    conn.close()
    return count


def get_popular_regions(limit: int = 10):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT region, COUNT(*) AS total FROM activity_events WHERE region IS NOT NULL GROUP BY region ORDER BY total DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    return [{"region": r[0], "count": r[1]} for r in rows]
