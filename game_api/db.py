import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import List, Dict, Any

DB_PATH = Path(__file__).resolve().parent.parent / "kadastr_game.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT DEFAULT '',
                case_id TEXT NOT NULL,
                score INTEGER NOT NULL,
                mode TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS streaks (
                user_id INTEGER PRIMARY KEY,
                days INTEGER NOT NULL DEFAULT 0,
                last_played TEXT NOT NULL
            );
            """
        )


def get_rank_title(total_score: int) -> str:
    if total_score >= 3000:
        return "Bosh kadastr detektivi"
    if total_score >= 1500:
        return "Inspektor"
    if total_score >= 500:
        return "Texnik"
    return "Stajyor"


def update_streak_and_get_multiplier(user_id: int, played_date: str | None = None) -> tuple[int, float]:
    today_str = played_date or date.today().isoformat()
    today_dt = date.fromisoformat(today_str)

    with get_conn() as conn:
        row = conn.execute(
            "SELECT days, last_played FROM streaks WHERE user_id = ?",
            (user_id,),
        ).fetchone()

        if row is None:
            days = 1
            conn.execute(
                "INSERT INTO streaks (user_id, days, last_played) VALUES (?, ?, ?)",
                (user_id, days, today_str),
            )
        else:
            last_dt = date.fromisoformat(row["last_played"])
            diff_days = (today_dt - last_dt).days
            if diff_days == 0:
                days = max(1, int(row["days"]))
            elif diff_days == 1:
                days = int(row["days"]) + 1
                conn.execute(
                    "UPDATE streaks SET days = ?, last_played = ? WHERE user_id = ?",
                    (days, today_str, user_id),
                )
            else:
                days = 1
                conn.execute(
                    "UPDATE streaks SET days = ?, last_played = ? WHERE user_id = ?",
                    (days, today_str, user_id),
                )

    multiplier = min(1.5, round(1.0 + 0.1 * min(days, 5), 2))
    return days, multiplier


def save_score(user_id: int, username: str, case_id: str, score: int, mode: str) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    streak_days, multiplier = update_streak_and_get_multiplier(user_id=user_id)
    final_score = int(round(score * multiplier))

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO scores (user_id, username, case_id, score, mode, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, case_id, final_score, mode, now_iso),
        )
        total_row = conn.execute(
            "SELECT COALESCE(SUM(score), 0) AS total_score FROM scores WHERE user_id = ?",
            (user_id,),
        ).fetchone()

    total_score = int(total_row["total_score"]) if total_row else final_score
    return {
        "user_id": user_id,
        "case_id": case_id,
        "raw_score": score,
        "multiplier": multiplier,
        "score_added": final_score,
        "total_score": total_score,
        "rank": get_rank_title(total_score),
        "streak_days": streak_days,
    }


def get_leaderboard(limit: int = 10) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                s.user_id,
                MAX(s.username) AS username,
                SUM(s.score) AS total_score,
                COUNT(*) AS games_played,
                COALESCE(st.days, 0) AS streak_days
            FROM scores s
            LEFT JOIN streaks st ON s.user_id = st.user_id
            GROUP BY s.user_id
            ORDER BY total_score DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    result = []
    for idx, r in enumerate(rows, start=1):
        total = int(r["total_score"])
        result.append(
            {
                "position": idx,
                "user_id": r["user_id"],
                "username": r["username"] or f"Detektiv #{r['user_id']}",
                "total_score": total,
                "games_played": int(r["games_played"]),
                "streak_days": int(r["streak_days"]),
                "rank": get_rank_title(total),
            }
        )
    return result