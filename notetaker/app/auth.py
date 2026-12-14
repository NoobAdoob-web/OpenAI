"""PIN login, so the app can be opened from your phone without strangers getting in."""
import hashlib
import hmac
import secrets
import time

from . import db

SESSION_COOKIE = "notetaker_session"
SESSION_DAYS = 180
_failed: list[float] = []  # times of recent wrong PINs (simple brute-force protection)


def _hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()


def pin_is_set() -> bool:
    return bool(db.get_settings().get("pin_hash"))


def valid_pin_format(pin: str) -> bool:
    return pin.isdigit() and 6 <= len(pin) <= 12


def set_pin(pin: str) -> None:
    salt = secrets.token_hex(16)
    db.set_setting("pin_salt", salt)
    db.set_setting("pin_hash", _hash(pin, salt))
    db.execute("DELETE FROM sessions")  # a new PIN signs every device out


def locked_for() -> int:
    """Seconds left before PIN attempts are allowed again (after 5 wrong tries in 10 min)."""
    now = time.time()
    recent = [t for t in _failed if now - t < 600]
    _failed[:] = recent
    if len(recent) >= 5:
        return int(600 - (now - recent[-5])) + 1
    return 0


def check_pin(pin: str) -> bool:
    s = db.get_settings()
    if not s.get("pin_hash"):
        return False
    ok = hmac.compare_digest(_hash(pin, s.get("pin_salt", "")), s["pin_hash"])
    if not ok:
        _failed.append(time.time())
    return ok


def new_session(device: str) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions(token, created_at, device) VALUES (?, ?, ?)",
               (token, db.now_iso(), device[:200]))
    return token


def session_valid(token: str | None) -> bool:
    if not token:
        return False
    rows = db.query("SELECT created_at FROM sessions WHERE token=?", (token,))
    if not rows:
        return False
    from datetime import datetime, timedelta, timezone
    created = datetime.fromisoformat(rows[0]["created_at"])
    return datetime.now(timezone.utc) - created < timedelta(days=SESSION_DAYS)


def end_session(token: str | None) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token=?", (token,))
