"""Notetaker web app: the page you open at http://localhost:8080 and the API behind it."""
import asyncio
import logging
import shutil
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, db, telegram
from .bots import clean_link, detect_platform
from .minutes import COPILOT_PROMPT, ollama_status
from .runner import runner
from .telegram import telegram_bot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # don't log every Telegram check
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init()
    tasks = [asyncio.create_task(runner.loop()),
             asyncio.create_task(telegram_bot.poll_loop()),
             asyncio.create_task(telegram_bot.notify_loop())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Notetaker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# Pages and files anyone may open (everything else needs the PIN).
PUBLIC_PATHS = {"/login", "/manifest.webmanifest", "/api/auth/state", "/api/auth/login", "/api/auth/setup",
                "/static/style.css", "/static/login.js", "/static/icon.png", "/static/icon.svg"}


@app.middleware("http")
async def require_pin(request: Request, call_next):
    path = request.url.path
    if path in PUBLIC_PATHS or auth.session_valid(request.cookies.get(auth.SESSION_COOKIE)):
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "Please sign in with your PIN."}, status_code=401)
    return RedirectResponse("/login", status_code=303)


def _signed_in(device: str) -> JSONResponse:
    res = JSONResponse({"ok": True})
    res.set_cookie(auth.SESSION_COOKIE, auth.new_session(device), max_age=auth.SESSION_DAYS * 86400,
                   httponly=True, samesite="lax")
    return res


class PinIn(BaseModel):
    pin: str


class ChangePinIn(BaseModel):
    current: str
    new: str


@app.get("/login")
async def login_page():
    return FileResponse(STATIC / "login.html")


@app.get("/manifest.webmanifest")
async def manifest():
    return JSONResponse({
        "name": "Notetaker", "short_name": "Notetaker", "start_url": "/", "display": "standalone",
        "background_color": "#f6f7f9", "theme_color": "#2f5bea",
        "icons": [{"src": "/static/icon.png", "sizes": "512x512", "type": "image/png"}],
    }, media_type="application/manifest+json")


@app.get("/api/auth/state")
async def auth_state():
    return {"pin_set": auth.pin_is_set()}


@app.post("/api/auth/setup")
async def auth_setup(body: PinIn, request: Request):
    if auth.pin_is_set():
        raise HTTPException(409, "A PIN already exists. Sign in instead.")
    if not auth.valid_pin_format(body.pin):
        raise HTTPException(400, "Use 6 to 12 digits.")
    auth.set_pin(body.pin)
    return _signed_in(request.headers.get("user-agent", ""))


@app.post("/api/auth/login")
async def auth_login(body: PinIn, request: Request):
    if wait := auth.locked_for():
        raise HTTPException(429, f"Too many wrong PINs. Try again in {-(-wait // 60)} minutes.")
    if not auth.check_pin(body.pin):
        raise HTTPException(401, "That PIN isn't right.")
    return _signed_in(request.headers.get("user-agent", ""))


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    auth.end_session(request.cookies.get(auth.SESSION_COOKIE))
    res = JSONResponse({"ok": True})
    res.delete_cookie(auth.SESSION_COOKIE)
    return res


@app.post("/api/auth/change-pin")
async def change_pin(body: ChangePinIn, request: Request):
    if not auth.check_pin(body.current):
        raise HTTPException(401, "Your current PIN isn't right.")
    if not auth.valid_pin_format(body.new):
        raise HTTPException(400, "Use 6 to 12 digits.")
    auth.set_pin(body.new)
    return _signed_in(request.headers.get("user-agent", ""))


# ---- Telegram ---------------------------------------------------------------
class TelegramIn(BaseModel):
    token: str | None = None
    send_minutes: bool | None = None


def _telegram_info() -> dict:
    s = db.get_settings()
    return {
        "configured": bool(s.get("telegram_token")),
        "bot_username": s.get("telegram_bot_username", ""),
        "state": telegram_bot.state,
        "error": telegram_bot.last_error,
        "pair_code": s.get("telegram_pair_code", ""),
        "chats": [{"id": c["id"], "name": c.get("name", "")} for c in telegram.chats()],
        "send_minutes": s.get("telegram_send_minutes") == "1",
    }


@app.get("/api/telegram")
async def telegram_info():
    return _telegram_info()


@app.put("/api/telegram")
async def telegram_save(body: TelegramIn):
    if body.token is not None:
        token = body.token.strip()
        try:
            me = await telegram.check_token(token)
        except telegram.TelegramError as e:
            raise HTTPException(400, str(e))
        except Exception:  # noqa: BLE001
            raise HTTPException(502, "Couldn't reach Telegram. Check this computer's internet connection.")
        db.set_setting("telegram_token", token)
        db.set_setting("telegram_bot_username", me.get("username", ""))
        db.set_setting("telegram_offset", "")
        telegram.new_pair_code()
    if body.send_minutes is not None:
        db.set_setting("telegram_send_minutes", "1" if body.send_minutes else "0")
    return _telegram_info()


@app.post("/api/telegram/new-code")
async def telegram_new_code():
    telegram.new_pair_code()
    return _telegram_info()


@app.delete("/api/telegram/chats/{chat_id}")
async def telegram_remove_chat(chat_id: int):
    telegram.save_chats([c for c in telegram.chats() if c["id"] != chat_id])
    return _telegram_info()


@app.delete("/api/telegram")
async def telegram_disconnect():
    for key in ("telegram_token", "telegram_bot_username", "telegram_pair_code", "telegram_offset"):
        db.set_setting(key, "")
    telegram.save_chats([])
    return _telegram_info()

LIST_FIELDS = ("id, title, url, platform, start_at, notetaker_on, status, status_detail, created_at, "
               "joined_at, ended_at, duration_sec, error, speakers, source, "
               "(transcript IS NOT NULL AND transcript != '') AS has_transcript, "
               "(minutes IS NOT NULL AND minutes != '') AS has_minutes")


def _meeting_or_404(meeting_id: int) -> dict:
    m = db.get_meeting(meeting_id)
    if not m:
        raise HTTPException(404, "Meeting not found")
    return m


def _folder(meeting_id: int) -> Path:
    return config.MEETINGS_DIR / str(meeting_id)


def _normalise_time(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "That date/time isn't valid.")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


# ---- status & settings ------------------------------------------------------
@app.get("/api/status")
async def status():
    return {
        "ollama": await ollama_status(),
        "whisper_model": config.WHISPER_MODEL,
        "live_meetings": len(runner.live),
        "max_parallel": config.MAX_PARALLEL_MEETINGS,
        "settings": db.get_settings(),
        "data_dir_free_gb": round(shutil.disk_usage(config.DATA_DIR).free / 1e9, 1),
    }


class SettingsIn(BaseModel):
    bot_name: str | None = None
    default_on: bool | None = None


@app.put("/api/settings")
async def save_settings(s: SettingsIn):
    if s.bot_name is not None:
        name = s.bot_name.strip()[:60]
        if not name:
            raise HTTPException(400, "The notetaker needs a name.")
        db.set_setting("bot_name", name)
    if s.default_on is not None:
        db.set_setting("default_on", "1" if s.default_on else "0")
    return db.get_settings()


# ---- meetings ---------------------------------------------------------------
class MeetingIn(BaseModel):
    url: str
    title: str | None = None
    start_at: str | None = None  # ISO time; empty = join now
    notetaker_on: bool | None = None


class MeetingPatch(BaseModel):
    title: str | None = None
    start_at: str | None = None
    notetaker_on: bool | None = None


@app.get("/api/meetings")
async def list_meetings():
    return db.query(f"SELECT {LIST_FIELDS} FROM meetings ORDER BY COALESCE(start_at, created_at) DESC")


@app.post("/api/meetings")
async def add_meeting(body: MeetingIn):
    url = clean_link(body.url)
    platform = detect_platform(url)
    if not platform:
        raise HTTPException(400, "Paste a Google Meet or Microsoft Teams meeting link.")
    on = body.notetaker_on if body.notetaker_on is not None else db.get_settings().get("default_on") == "1"
    title = (body.title or "").strip() or ("Google Meet call" if platform == "meet" else "Teams call")
    meeting_id = db.execute(
        "INSERT INTO meetings(title, url, platform, start_at, notetaker_on, status, created_at, source) "
        "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, 'web')",
        (title[:200], url, platform, _normalise_time(body.start_at), int(on), db.now_iso()),
    )
    runner.wake()
    return db.get_meeting(meeting_id)


@app.get("/api/meetings/{meeting_id}")
async def get_meeting(meeting_id: int):
    m = _meeting_or_404(meeting_id)
    folder = _folder(meeting_id)
    m["has_audio"] = (folder / "audio.ogg").exists()
    m["has_screenshot"] = (folder / "screens" / "latest.png").exists()
    return m


@app.patch("/api/meetings/{meeting_id}")
async def update_meeting(meeting_id: int, body: MeetingPatch):
    m = _meeting_or_404(meeting_id)
    fields: dict = {}
    if body.title is not None and body.title.strip():
        fields["title"] = body.title.strip()[:200]
    if body.start_at is not None:
        fields["start_at"] = _normalise_time(body.start_at)
    if body.notetaker_on is not None:
        fields["notetaker_on"] = int(body.notetaker_on)
        # Switching it back on for a meeting that was skipped/missed/cancelled re-arms it.
        if body.notetaker_on and m["status"] in ("skipped", "missed", "cancelled", "failed"):
            fields.update(status="scheduled", status_detail=None, error=None)
            if m["start_at"] and "start_at" not in fields:
                start = datetime.fromisoformat(m["start_at"])
                if datetime.now(timezone.utc) > start:
                    fields["start_at"] = None  # it's already started: join now
    if fields:
        db.update_meeting(meeting_id, **fields)
    runner.wake()
    return db.get_meeting(meeting_id)


@app.post("/api/meetings/{meeting_id}/join-now")
async def join_now(meeting_id: int):
    m = _meeting_or_404(meeting_id)
    if runner.is_live(meeting_id):
        raise HTTPException(409, "The notetaker is already in this meeting.")
    if m["status"] in ("transcribing", "writing_minutes"):
        raise HTTPException(409, "This meeting is still being processed.")
    db.update_meeting(meeting_id, start_at=None, notetaker_on=1, status="scheduled", status_detail=None, error=None)
    runner.wake()
    return db.get_meeting(meeting_id)


@app.post("/api/meetings/{meeting_id}/stop")
async def stop(meeting_id: int):
    _meeting_or_404(meeting_id)
    if not runner.is_live(meeting_id):
        raise HTTPException(409, "The notetaker isn't in this meeting.")
    runner.request_stop(meeting_id)
    return {"ok": True}


@app.post("/api/meetings/{meeting_id}/rewrite-minutes")
async def rewrite_minutes(meeting_id: int):
    m = _meeting_or_404(meeting_id)
    if not (m["transcript"] or "").strip():
        raise HTTPException(409, "There's no transcript yet.")
    if m["status"] in ("transcribing", "writing_minutes") or runner.is_live(meeting_id):
        raise HTTPException(409, "This meeting is still being processed.")
    db.update_meeting(meeting_id, status="writing_minutes", status_detail="Waiting to write minutes…", error=None)
    runner.start_background(runner.process(meeting_id, minutes_only=True))
    return {"ok": True}


@app.post("/api/meetings/{meeting_id}/retranscribe")
async def retranscribe(meeting_id: int):
    m = _meeting_or_404(meeting_id)
    if not (_folder(meeting_id) / "audio.ogg").exists():
        raise HTTPException(409, "There's no recording for this meeting.")
    if m["status"] in ("transcribing", "writing_minutes") or runner.is_live(meeting_id):
        raise HTTPException(409, "This meeting is still being processed.")
    db.update_meeting(meeting_id, status="transcribing", status_detail="Waiting to transcribe…", error=None)
    runner.start_background(runner.process(meeting_id))
    return {"ok": True}


@app.delete("/api/meetings/{meeting_id}")
async def delete_meeting(meeting_id: int):
    _meeting_or_404(meeting_id)
    if runner.is_live(meeting_id):
        raise HTTPException(409, "Stop the notetaker before deleting this meeting.")
    db.execute("DELETE FROM meetings WHERE id=?", (meeting_id,))
    shutil.rmtree(_folder(meeting_id), ignore_errors=True)
    return {"ok": True}


# ---- files ------------------------------------------------------------------
@app.get("/api/meetings/{meeting_id}/audio")
async def audio(meeting_id: int):
    path = _folder(meeting_id) / "audio.ogg"
    if not path.exists():
        raise HTTPException(404, "No recording.")
    return FileResponse(path, media_type="audio/ogg", filename=f"meeting-{meeting_id}.ogg")


@app.get("/api/meetings/{meeting_id}/screenshot")
async def screenshot(meeting_id: int):
    path = _folder(meeting_id) / "screens" / "latest.png"
    if not path.exists():
        raise HTTPException(404, "No screenshot.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/meetings/{meeting_id}/download.md", response_class=PlainTextResponse)
async def download_markdown(meeting_id: int):
    m = _meeting_or_404(meeting_id)
    body = f"# {m['title']}\n\n{m['minutes'] or '_No minutes yet._'}\n\n---\n\n## Transcript\n\n" \
           f"{m['transcript'] or '_No transcript yet._'}\n"
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in m["title"]).strip() or "meeting"
    return PlainTextResponse(body, headers={"Content-Disposition": f'attachment; filename="{safe}.md"'})


@app.get("/api/meetings/{meeting_id}/copilot", response_class=PlainTextResponse)
async def copilot_text(meeting_id: int):
    """The minutes prompt plus the transcript, ready to paste into Microsoft Copilot."""
    m = _meeting_or_404(meeting_id)
    if not (m["transcript"] or "").strip():
        raise HTTPException(409, "There's no transcript yet.")
    return f"{COPILOT_PROMPT}\n\nMeeting title: {m['title']}\n\nTRANSCRIPT:\n{m['transcript']}"
