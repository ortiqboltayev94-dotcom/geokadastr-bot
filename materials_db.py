import sqlite3
from typing import Any, Dict, List, Optional

from database import DB_PATH, get_connection


def init_materials_tables(db_path: str = DB_PATH) -> None:
    """Do'konlar va qurilish materiallari narxlari jadvallarini yaratadi."""
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS stores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                region TEXT NOT NULL,
                district TEXT NOT NULL,
                address TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                delivery_info TEXT DEFAULT '',
                is_active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS material_prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                material_name TEXT NOT NULL,
                unit TEXT NOT NULL,
                price REAL NOT NULL,
                currency TEXT DEFAULT 'UZS',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (store_id) REFERENCES stores(id) ON DELETE CASCADE
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_stores_region_district ON stores(region, district)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_prices_category_name ON material_prices(category, material_name)"
        )
        conn.commit()


def add_store(
    name: str,
    region: str,
    district: str,
    address: str = "",
    phone: str = "",
    delivery_info: str = "",
    db_path: str = DB_PATH,
) -> int:
    """Yangi qurilish materiallari do'konini qo'shadi va ID qaytaradi."""
    if not name.strip() or not region.strip() or not district.strip():
        raise ValueError("Do'kon nomi, viloyat va tuman bo'sh bo'lmasligi kerak.")
    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO stores (name, region, district, address, phone, delivery_info)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                name.strip(),
                region.strip(),
                district.strip(),
                address.strip(),
                phone.strip(),
                delivery_info.strip(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def add_or_update_price(
    store_id: int,
    category: str,
    material_name: str,
    unit: str,
    price: float,
    currency: str = "UZS",
    db_path: str = DB_PATH,
) -> int:
    """Do'kon uchun material narxini qo'shadi yoki mavjudini yangilaydi."""
    if price <= 0:
        raise ValueError("Narx 0 dan katta bo'lishi kerak.")
    if not category.strip() or not material_name.strip() or not unit.strip():
        raise ValueError("Kategoriya, material nomi va o'lchov birligi kiritilishi shart.")

    with get_connection(db_path) as conn:
        cur = conn.cursor()
        store_row = cur.execute(
            "SELECT id FROM stores WHERE id = ? AND is_active = 1", (store_id,)
        ).fetchone()
        if not store_row:
            raise ValueError(f"ID={store_id} bo'lgan faol do'kon topilmadi.")

        existing = cur.execute(
            """
            SELECT id FROM material_prices
            WHERE store_id = ? AND LOWER(material_name) = LOWER(?) AND LOWER(unit) = LOWER(?)
            """,
            (store_id, material_name.strip(), unit.strip()),
        ).fetchone()

        if existing:
            cur.execute(
                """
                UPDATE material_prices
                SET category = ?, price = ?, currency = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (category.strip(), float(price), (currency or "UZS").strip(), existing["id"]),
            )
            conn.commit()
            return int(existing["id"])

        cur.execute(
            """
            INSERT INTO material_prices (store_id, category, material_name, unit, price, currency)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                store_id,
                category.strip(),
                material_name.strip(),
                unit.strip(),
                float(price),
                (currency or "UZS").strip(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_regions(db_path: str = DB_PATH) -> List[str]:
    """Faol do'konlar mavjud viloyatlar ro'yxatini qaytaradi."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT region FROM stores WHERE is_active = 1 ORDER BY region ASC"
        ).fetchall()
        return [str(r["region"]) for r in rows]


def get_districts(region: str, db_path: str = DB_PATH) -> List[str]:
    """Tanlangan viloyatdagi faol do'konlar mavjud tumanlar ro'yxatini qaytaradi."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT district FROM stores
            WHERE is_active = 1 AND LOWER(region) = LOWER(?)
            ORDER BY district ASC
            """,
            (region.strip(),),
        ).fetchall()
        return [str(r["district"]) for r in rows]


def get_stores_by_location(
    region: Optional[str] = None,
    district: Optional[str] = None,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    """Hudud bo'yicha faol do'konlar ro'yxatini qaytaradi."""
    sql = "SELECT * FROM stores WHERE is_active = 1"
    params: List[Any] = []
    if region:
        sql += " AND LOWER(region) = LOWER(?)"
        params.append(region.strip())
    if district:
        sql += " AND LOWER(district) = LOWER(?)"
        params.append(district.strip())
    sql += " ORDER BY name ASC"

    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def compare_material_prices(
    query: str,
    region: Optional[str] = None,
    district: Optional[str] = None,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    """Material nomi yoki kategoriyasi bo'yicha do'konlardagi narxlarni arzonidan qimmatiga solishtiradi."""
    q = f"%{query.strip()}%"
    sql = """
        SELECT
            mp.id,
            mp.store_id,
            mp.category,
            mp.material_name,
            mp.unit,
            mp.price,
            mp.currency,
            mp.updated_at,
            s.name AS store_name,
            s.region,
            s.district,
            s.address,
            s.phone,
            s.delivery_info
        FROM material_prices mp
        JOIN stores s ON s.id = mp.store_id
        WHERE s.is_active = 1
          AND (LOWER(mp.material_name) LIKE LOWER(?) OR LOWER(mp.category) LIKE LOWER(?))
    """
    params: List[Any] = [q, q]
    if region:
        sql += " AND LOWER(s.region) = LOWER(?)"
        params.append(region.strip())
    if district:
        sql += " AND LOWER(s.district) = LOWER(?)"
        params.append(district.strip())

    sql += " ORDER BY mp.price ASC, mp.updated_at DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
