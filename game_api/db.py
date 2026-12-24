"""Personal bests and challenge replays, separate from historical game data."""

import secrets
import sqlite3
from contextlib import contextmanager

from config import GAME_DB_PATH

DB_PATH = GAME_DB_PATH


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS pilot_bests_v1 (
                pilot INTEGER NOT NULL, course INTEGER NOT NULL,
                display TEXT NOT NULL, ticks INTEGER NOT NULL, controls TEXT NOT NULL,
                share TEXT NOT NULL UNIQUE, PRIMARY KEY (pilot,course)
            );
            CREATE INDEX IF NOT EXISTS race_ranking ON pilot_bests_v1 (course,ticks);
        """)


def save_best(user, course, ticks, controls):
    display = (user.get("username") or "Uchuvchi")[:32]
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO pilot_bests_v1 VALUES (?,?,?,?,?,?)
            ON CONFLICT(pilot,course) DO UPDATE SET
            ticks=excluded.ticks, controls=excluded.controls, display=excluded.display
            WHERE excluded.ticks < pilot_bests_v1.ticks
        """,
            (user["id"], course, display, ticks, controls, secrets.token_urlsafe(12)),
        )
        row = conn.execute(
            "SELECT ticks,share FROM pilot_bests_v1 WHERE pilot=? AND course=?",
            (user["id"], course),
        ).fetchone()
        return dict(row)


def bests(course):
    with get_conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT display,ticks FROM pilot_bests_v1 WHERE course=? ORDER BY ticks,pilot LIMIT 10",
                (course,),
            )
        ]


def opponent(share):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT display,ticks,course,controls FROM pilot_bests_v1 WHERE share=?",
            (share,),
        ).fetchone()
        return dict(row) if row else None
