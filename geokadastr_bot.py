import sqlite3
import os
from datetime import datetime

DB_NAME = "geokadastr.db"

def get_connection():
    return sqlite3.connect(DB_NAME)

def init_db():
    """Ma'lumotlar bazasini yaratish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    # Foydalanuvchilar jadvali
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            phone TEXT,
            lang TEXT DEFAULT 'uz',
            is_vip INTEGER DEFAULT 0,
            daily_count INTEGER DEFAULT 0,
            last_request_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Statistika jadvali
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()
    print("✅ Ma'lumotlar bazasi tayyor!")

def register_user(user_id: int, full_name: str, username: str = None):
    """Foydalanuvchini ro'yxatdan o'tkazish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, full_name, username)
        VALUES (?, ?, ?)
    ''', (user_id, full_name, username))
    
    conn.commit()
    conn.close()

def get_user(user_id: int):
    """Foydalanuvchi ma'lumotlarini olish"""
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    conn.close()
    
    if user:
        return dict(user)
    return None

def set_language(user_id: int, lang: str):
    """Foydalanuvchi tilini o'rnatish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET lang = ? WHERE user_id = ?', (lang, user_id))
    
    conn.commit()
    conn.close()

def set_phone(user_id: int, phone: str):
    """Foydalanuvchi telefon raqamini saqlash"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET phone = ? WHERE user_id = ?', (phone, user_id))
    
    conn.commit()
    conn.close()

def set_vip(user_id: int, is_vip: int):
    """VIP statusini o'rnatish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('UPDATE users SET is_vip = ? WHERE user_id = ?', (is_vip, user_id))
    
    conn.commit()
    conn.close()

def check_and_increment_limit(user_id: int, free_limit: int = 5):
    """Bepul limitni tekshirish va oshirish"""
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    today = datetime.now().strftime('%Y-%m-%d')
    
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    if not user:
        conn.close()
        return False, 0
    
    user_dict = dict(user)
    
    # VIP yoki admin uchun cheklov yo'q
    if user_dict['is_vip'] == 1:
        conn.close()
        return True, -1
    
    # Yangi kun bo'lsa, hisoblagichni nolga tushirish
    if user_dict['last_request_date'] != today:
        cursor.execute('''
            UPDATE users SET daily_count = 0, last_request_date = ?
            WHERE user_id = ?
        ''', (today, user_id))
        user_dict['daily_count'] = 0
    
    # Limitni tekshirish
    if user_dict['daily_count'] >= free_limit:
        conn.close()
        return False, user_dict['daily_count']
    
    # Hisoblagichni oshirish
    cursor.execute('''
        UPDATE users SET daily_count = daily_count + 1
        WHERE user_id = ?
    ''', (user_id,))
    
    conn.commit()
    conn.close()
    
    return True, user_dict['daily_count'] + 1

def get_stats():
    """Statistika olish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    today = datetime.now().strftime('%Y-%m-%d')
    
    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM users WHERE last_request_date = ?', (today,))
    active_today = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM users WHERE is_vip = 1')
    vip_users = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stats')
    total_reqs = cursor.fetchone()[0]
    
    conn.close()
    
    return {
        'total_users': total_users,
        'active_today': active_today,
        'vip_users': vip_users,
        'total_reqs': total_reqs
    }

def get_all_user_ids():
    """Barcha foydalanuvchi ID larini olish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT user_id FROM users')
    users = [row[0] for row in cursor.fetchall()]
    
    conn.close()
    return users

def log_action(user_id: int, action: str):
    """Amalni log qilish"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO stats (user_id, action)
        VALUES (?, ?)
    ''', (user_id, action))
    
    conn.commit()
    conn.close()
