"""Tiny SQLite store for meetings and settings."""
import sqlite3
import threading
from datetime import datetime, timezone

from . import config

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meetings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    url           TEXT NOT NULL,
    platform      TEXT NOT NULL,
    start_at      TEXT,            -- ISO time (UTC); NULL = join right away
    notetaker_on  INTEGER NOT NULL DEFAULT 1,
    status        TEXT NOT NULL DEFAULT 'scheduled',
    status_detail TEXT,
    created_at    TEXT NOT NULL,
    joined_at     TEXT,
    ended_at      TEXT,
    duration_sec  INTEGER,
    transcript    TEXT,
    minutes       TEXT,
    error         TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    device     TEXT
);
"""

# Columns added after the first version: (name, definition)
MIGRATIONS = [
    ("speakers", "TEXT"),       # JSON list of names heard in the meeting
    ("source", "TEXT"),         # 'web' or 'telegram'
]

DEFAULT_SETTINGS = {
    "bot_name": "Notetaker",
    "default_on": "1",
    "telegram_token": "",
    "telegram_chats": "[]",       # JSON list of {"id": ..., "name": ...}
    "telegram_pair_code": "",
    "telegram_send_minutes": "0",
}

# Statuses where a bot is (or was about to be) inside a call.
LIVE_STATUSES = ("joining", "waiting_room", "recording")
BUSY_STATUSES = LIVE_STATUSES + ("transcribing", "writing_minutes")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


_conn = _connect()


def init() -> None:
    with _lock:
        _conn.executescript(SCHEMA)
        existing = {r[1] for r in _conn.execute("PRAGMA table_info(meetings)").fetchall()}
        for name, definition in MIGRATIONS:
            if name not in existing:
                _conn.execute(f"ALTER TABLE meetings ADD COLUMN {name} {definition}")
        for k, v in DEFAULT_SETTINGS.items():
            _conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        # Anything that was mid-way when the app stopped can't be resumed.
        _conn.execute(
            "UPDATE meetings SET status='failed', error='The app was restarted while this meeting was in progress.' "
            f"WHERE status IN ({','.join('?' * len(LIVE_STATUSES))})",
            LIVE_STATUSES,
        )
        _conn.execute(
            "UPDATE meetings SET status='done', status_detail='Processing was interrupted by a restart.', "
            "error='Processing was interrupted. Use \"Transcribe again\" or \"Write minutes again\".' "
            "WHERE status IN ('transcribing', 'writing_minutes')"
        )
        if config.RESET_PIN:
            _conn.execute("DELETE FROM settings WHERE key IN ('pin_hash', 'pin_salt')")
            _conn.execute("DELETE FROM sessions")
        _conn.commit()


def query(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in _conn.execute(sql, params).fetchall()]


def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        cur = _conn.execute(sql, params)
        _conn.commit()
        return cur.lastrowid


def get_meeting(meeting_id: int) -> dict | None:
    rows = query("SELECT * FROM meetings WHERE id=?", (meeting_id,))
    return rows[0] if rows else None


def update_meeting(meeting_id: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE meetings SET {cols} WHERE id=?", (*fields.values(), meeting_id))


def get_settings() -> dict:
    return {r["key"]: r["value"] for r in query("SELECT key, value FROM settings")}


def set_setting(key: str, value: str) -> None:
    execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
