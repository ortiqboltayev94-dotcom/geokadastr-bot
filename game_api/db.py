import sqlite3
from datetime import date, datetime, timezone
from config import GAME_DB_PATH
from contextlib import contextmanager
import json
from fastapi import HTTPException
from typing import List, Dict, Any

DB_PATH = GAME_DB_PATH


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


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
            CREATE INDEX IF NOT EXISTS scores_owner_case ON scores(user_id,case_id);
            CREATE TABLE IF NOT EXISTS rounds (
                user_id INTEGER NOT NULL, case_id TEXT NOT NULL, state TEXT NOT NULL,
                updated_at INTEGER NOT NULL, PRIMARY KEY(user_id,case_id)
            );
            CREATE INDEX IF NOT EXISTS rounds_age ON rounds(updated_at);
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


@contextmanager
def round_state(uid, case_id, create=False):
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if create:
            conn.execute("DELETE FROM rounds WHERE updated_at < unixepoch()-86400")
            conn.execute(
                "INSERT OR IGNORE INTO rounds VALUES (?,?, '{}', unixepoch())",
                (uid, case_id),
            )
        row = conn.execute(
            "SELECT state FROM rounds WHERE user_id=? AND case_id=? AND updated_at >= unixepoch()-86400",
            (uid, case_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Raund topilmadi")
        state = json.loads(row[0])
        yield state, conn
        conn.execute(
            "UPDATE rounds SET state=?,updated_at=unixepoch() WHERE user_id=? AND case_id=?",
            (json.dumps(state), uid, case_id),
        )


def save_score(conn, user_id, username, case_id, score, mode):
    if conn.execute(
        "SELECT 1 FROM scores WHERE user_id=? AND case_id=?", (user_id, case_id)
    ).fetchone():
        raise HTTPException(409, "Natija avval saqlangan")
    today = date.today()
    prev = conn.execute(
        "SELECT days,last_played FROM streaks WHERE user_id=?", (user_id,)
    ).fetchone()
    days = 1
    if prev:
        diff = (today - date.fromisoformat(prev["last_played"])).days
        if diff in (0, 1):
            days = prev["days"] + diff
    conn.execute(
        "INSERT OR REPLACE INTO streaks VALUES(?,?,?)",
        (user_id, days, today.isoformat()),
    )
    added = round(score * min(1.5, 1 + 0.1 * days))
    conn.execute(
        "INSERT INTO scores(user_id,username,case_id,score,mode,created_at) VALUES(?,?,?,?,?,?)",
        (
            user_id,
            username,
            case_id,
            added,
            mode,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    total = conn.execute(
        "SELECT SUM(score) FROM scores WHERE user_id=?", (user_id,)
    ).fetchone()[0]
    return dict(
        score_added=added,
        total_score=total,
        rank=get_rank_title(total),
        streak_days=days,
    )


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
                "username": r["username"] or "Detektiv",
                "total_score": total,
                "games_played": int(r["games_played"]),
                "streak_days": int(r["streak_days"]),
                "rank": get_rank_title(total),
            }
        )
    return result
