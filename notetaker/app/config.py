"""Settings, read from environment variables (the .env file)."""
import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DATA_DIR = Path(os.environ.get("NOTETAKER_DATA", "/data"))
MEETINGS_DIR = DATA_DIR / "meetings"
DB_PATH = DATA_DIR / "notetaker.db"
MEDIA_DIR = Path(os.environ.get("NOTETAKER_MEDIA", "/opt/notetaker/media"))

WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
WHISPER_LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "auto").strip().lower()
TRANSLATE_TO_ENGLISH = _bool("TRANSLATE_TO_ENGLISH", False)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://host.docker.internal:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")

MAX_PARALLEL_MEETINGS = max(1, _int("MAX_PARALLEL_MEETINGS", 2))
LEAVE_AFTER_SILENCE_MINUTES = max(1, _int("LEAVE_AFTER_SILENCE_MINUTES", 10))
LOBBY_TIMEOUT_MINUTES = max(1, _int("LOBBY_TIMEOUT_MINUTES", 15))
MAX_MEETING_HOURS = max(1, _int("MAX_MEETING_HOURS", 3))

# Set RESET_PIN=yes in .env (then restart) if you forget your PIN; remove it again afterwards.
RESET_PIN = _bool("RESET_PIN", False)

# The bot joins this many seconds before the scheduled start time.
JOIN_EARLY_SECONDS = 60
# Scheduled meetings older than this are not joined any more (e.g. the laptop was off).
MISSED_AFTER_MINUTES = 60

MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
