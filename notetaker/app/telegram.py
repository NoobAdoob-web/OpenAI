"""Telegram remote control: paste a meeting link to the bot, get told when it joins and when notes are ready.

It works from anywhere: the Notetaker asks Telegram for new messages (no ports to open, nothing to expose).
Only chats that entered the pairing code shown in Settings can use the bot.
"""
import asyncio
import json
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import httpx

from . import db
from .bots import clean_link, detect_platform
from .runner import runner

log = logging.getLogger("notetaker.telegram")
API = os.environ.get("TELEGRAM_API", "https://api.telegram.org").rstrip("/")
URL_RE = re.compile(r"https?://[^\s<>\"']+")
DELAY_RE = re.compile(r"\bin\s+(\d{1,3})\s*(?:m|min|mins|minute|minutes)?\b", re.IGNORECASE)
MAX_MSG = 3900

HELP = (
    "📝 *How to use me*\n\n"
    "• Paste a Google Meet or Teams link and I'll send the notetaker right away.\n"
    "• Add words after the link to name the meeting, e.g.\n   `https://meet.google.com/abc-defg-hij Client sync`\n"
    "• Add “in 10” to join in 10 minutes.\n\n"
    "/status – what the notetaker is doing\n"
    "/stop – make it leave a call\n"
    "/last – notes from the last meeting\n"
    "/help – this message"
)


class TelegramError(Exception):
    pass


def new_pair_code() -> str:
    code = f"{secrets.randbelow(900000) + 100000}"
    db.set_setting("telegram_pair_code", code)
    return code


def chats() -> list[dict]:
    try:
        return json.loads(db.get_settings().get("telegram_chats") or "[]")
    except json.JSONDecodeError:
        return []


def save_chats(items: list[dict]) -> None:
    db.set_setting("telegram_chats", json.dumps(items))


async def call(method: str, token: str | None = None, files=None, http_timeout: float = 30, **params):
    token = token or db.get_settings().get("telegram_token", "")
    if not token:
        raise TelegramError("No Telegram bot token set.")
    url = f"{API}/bot{token}/{method}"
    async with httpx.AsyncClient(timeout=http_timeout) as client:
        if files:
            r = await client.post(url, data={k: str(v) for k, v in params.items()}, files=files)
        else:
            r = await client.post(url, json={k: v for k, v in params.items() if v is not None})
    try:
        body = r.json()
    except ValueError:
        raise TelegramError(f"Telegram answered with an error ({r.status_code}).")
    if not body.get("ok"):
        raise TelegramError(body.get("description", "Telegram error"))
    return body["result"]


async def check_token(token: str) -> dict:
    """Returns the bot's details, or raises if the token is wrong."""
    try:
        return await call("getMe", token=token)
    except TelegramError as e:
        if "Unauthorized" in str(e) or "Not Found" in str(e):
            raise TelegramError("That token wasn't accepted by Telegram. Copy it again from @BotFather.")
        raise


async def send(chat_id: int, text: str, buttons: list[list[dict]] | None = None, markdown: bool = False) -> None:
    for i in range(0, len(text), MAX_MSG):
        part = text[i:i + MAX_MSG]
        last = i + MAX_MSG >= len(text)
        try:
            await call("sendMessage", chat_id=chat_id, text=part,
                       parse_mode="Markdown" if markdown else None,
                       disable_web_page_preview=True,
                       reply_markup={"inline_keyboard": buttons} if (buttons and last) else None)
        except TelegramError as e:
            if markdown and "parse" in str(e).lower():
                await call("sendMessage", chat_id=chat_id, text=part, disable_web_page_preview=True)
            else:
                raise


async def broadcast(text: str, buttons=None) -> None:
    for c in chats():
        try:
            await send(c["id"], text, buttons)
        except Exception as e:  # noqa: BLE001
            log.warning("telegram send to %s failed: %s", c.get("id"), e)


async def send_file(chat_id: int, filename: str, content: str, caption: str = "") -> None:
    await call("sendDocument", chat_id=chat_id, caption=caption[:1000], http_timeout=60,
               files={"document": (filename, content.encode(), "text/markdown")})


def _label(platform: str) -> str:
    return "Google Meet" if platform == "meet" else "Teams"


def _stop_button(meeting_id: int, text: str = "🚪 Leave now") -> list[list[dict]]:
    return [[{"text": text, "callback_data": f"stop:{meeting_id}"}]]


class TelegramBot:
    def __init__(self) -> None:
        self.offset: int | None = None
        self.state = "not_set"   # not_set | ok | bad_token | error
        self.last_error = ""
        self._seen_token = ""
        self._last_status: dict[int, str] = {}

    # ---- receiving messages ----------------------------------------------
    async def poll_loop(self) -> None:
        while True:
            token = db.get_settings().get("telegram_token", "").strip()
            if not token:
                self.state = "not_set"
                await asyncio.sleep(3)
                continue
            if token != self._seen_token:
                self._seen_token = token
                saved = db.get_settings().get("telegram_offset", "")
                self.offset = int(saved) if saved.isdigit() else None
            try:
                # long polling: Telegram holds the request open for up to 50s until a message arrives
                updates = await call("getUpdates", token=token, http_timeout=65, offset=self.offset,
                                     timeout=50, allowed_updates=["message", "callback_query"])
                self.state, self.last_error = "ok", ""
            except TelegramError as e:
                self.state, self.last_error = ("bad_token" if "Unauthorized" in str(e) else "error"), str(e)
                await asyncio.sleep(20)
                continue
            except Exception as e:  # noqa: BLE001 (network down etc.)
                self.state, self.last_error = "error", f"Can't reach Telegram: {e}"
                await asyncio.sleep(10)
                continue
            for update in updates:
                self.offset = update["update_id"] + 1
                db.set_setting("telegram_offset", str(self.offset))  # survive restarts without repeats
                try:
                    if "message" in update:
                        await self.on_message(update["message"])
                    elif "callback_query" in update:
                        await self.on_button(update["callback_query"])
                except Exception:  # noqa: BLE001
                    log.exception("handling telegram update failed")

    async def on_message(self, msg: dict) -> None:
        chat = msg.get("chat", {})
        chat_id = chat.get("id")
        text = (msg.get("text") or msg.get("caption") or "").strip()
        if not chat_id:
            return
        if chat_id not in {c["id"] for c in chats()}:
            await self.try_pair(chat, msg.get("from", {}), text)
            return

        link = None
        for ent in msg.get("entities", []) + msg.get("caption_entities", []):
            if ent.get("type") == "text_link" and detect_platform(clean_link(ent.get("url", ""))):
                link = ent["url"]
                break
        if not link:
            for candidate in URL_RE.findall(text):
                if detect_platform(clean_link(candidate)):
                    link = candidate
                    break
        if link:
            sent_at = msg.get("date", 0)
            if sent_at and datetime.now(timezone.utc).timestamp() - sent_at > 600:
                await send(chat_id, "⏰ I only just received this link (it was sent over 10 minutes ago, probably while "
                                    "the laptop was off), so I didn't join. Send it again if you still want notes.")
                return
            await self.add_from_link(chat_id, text, link)
            return

        command = text.split()[0].split("@")[0].lower() if text else ""
        if command in ("/start", "/help"):
            await send(chat_id, HELP, markdown=True)
        elif command == "/status":
            await self.cmd_status(chat_id)
        elif command == "/stop":
            await self.cmd_stop(chat_id)
        elif command == "/last":
            await self.cmd_last(chat_id)
        elif URL_RE.search(text):
            await send(chat_id, "That link isn't a Google Meet or Microsoft Teams meeting link. "
                                "Copy the “Join” link from the invite and paste it here.")
        else:
            await send(chat_id, HELP, markdown=True)

    async def try_pair(self, chat: dict, sender: dict, text: str) -> None:
        code = db.get_settings().get("telegram_pair_code", "")
        if code and code in text.replace(" ", ""):
            name = sender.get("first_name") or chat.get("title") or "Telegram"
            if sender.get("username"):
                name += f" (@{sender['username']})"
            save_chats(chats() + [{"id": chat["id"], "name": name}])
            new_pair_code()  # each code works once
            await send(chat["id"], "✅ Connected! This chat can now control your Notetaker.\n\n" + HELP, markdown=True)
        else:
            await send(chat["id"], "🔒 This is a private Notetaker. To connect, open Notetaker → Settings → "
                                   "Telegram and send me the 6-digit code shown there.")

    async def add_from_link(self, chat_id: int, text: str, link: str) -> None:
        url = clean_link(link)
        platform = detect_platform(url)
        rest = text.replace(link, " ")
        delay = None
        if m := DELAY_RE.search(rest):
            delay = int(m.group(1))
            rest = rest.replace(m.group(0), " ")
        title = " ".join(rest.split())[:200] or f"{_label(platform)} call"
        start_at = None
        if delay:
            start_at = (datetime.now(timezone.utc) + timedelta(minutes=delay)).isoformat(timespec="seconds")
        meeting_id = db.execute(
            "INSERT INTO meetings(title, url, platform, start_at, notetaker_on, status, created_at, source) "
            "VALUES (?, ?, ?, ?, 1, 'scheduled', ?, 'telegram')",
            (title, url, platform, start_at, db.now_iso()),
        )
        runner.wake()
        bot_name = db.get_settings().get("bot_name") or "Notetaker"
        when = f"in {delay} minutes" if delay else "now"
        await send(chat_id, f"👍 Sending “{bot_name}” to your {_label(platform)} call {when}.\n"
                            f"Meeting: {title}\nI'll message you when it's in.",
                   _stop_button(meeting_id, "✖️ Cancel"))

    async def cmd_status(self, chat_id: int) -> None:
        rows = db.query("SELECT id, title, status, status_detail, start_at FROM meetings WHERE status IN "
                        "('scheduled','joining','waiting_room','recording','transcribing','writing_minutes') "
                        "AND notetaker_on=1 ORDER BY COALESCE(start_at, created_at)")
        if not rows:
            await send(chat_id, "😴 The notetaker isn't in any meeting, and nothing is scheduled.")
            return
        lines = []
        for r in rows:
            lines.append(f"• {r['title']}: {STATUS_WORDS.get(r['status'], r['status'])}"
                         + (f" ({r['status_detail']})" if r["status_detail"] else ""))
        await send(chat_id, "\n".join(lines))

    async def cmd_stop(self, chat_id: int) -> None:
        live = [m for m in db.query("SELECT id, title FROM meetings WHERE status IN ('joining','waiting_room','recording')")
                if runner.is_live(m["id"])]
        if not live:
            await send(chat_id, "The notetaker isn't in a meeting right now.")
            return
        buttons = [[{"text": f"🚪 Leave “{m['title'][:40]}”", "callback_data": f"stop:{m['id']}"}] for m in live]
        await send(chat_id, "Which meeting should it leave?", buttons)

    async def cmd_last(self, chat_id: int) -> None:
        rows = db.query("SELECT * FROM meetings WHERE status='done' ORDER BY COALESCE(ended_at, created_at) DESC LIMIT 1")
        if not rows:
            await send(chat_id, "No finished meetings yet.")
            return
        await self.deliver_notes(rows[0], [chat_id])

    async def on_button(self, q: dict) -> None:
        chat_id = q.get("message", {}).get("chat", {}).get("id")
        if chat_id not in {c["id"] for c in chats()}:
            await call("answerCallbackQuery", callback_query_id=q["id"], text="Not allowed.")
            return
        data = q.get("data", "")
        answer = "Done."
        if data.startswith("stop:"):
            meeting_id = int(data.split(":", 1)[1])
            m = db.get_meeting(meeting_id)
            if not m:
                answer = "That meeting no longer exists."
            elif runner.is_live(meeting_id):
                runner.request_stop(meeting_id)
                answer = ("The notetaker is leaving. Notes will follow." if m["status"] == "recording"
                          else "Cancelled: it hadn't got into the meeting yet.")
            elif m["status"] == "scheduled":
                db.update_meeting(meeting_id, notetaker_on=0, status="cancelled", status_detail="Cancelled from Telegram.")
                answer = "Cancelled."
            else:
                answer = "It's not in that meeting any more."
        await call("answerCallbackQuery", callback_query_id=q["id"], text=answer)
        if chat_id:
            await send(chat_id, answer)

    # ---- sending updates ---------------------------------------------------
    async def notify_loop(self) -> None:
        for m in db.query("SELECT id, status FROM meetings"):
            self._last_status[m["id"]] = m["status"]  # don't announce old news on start-up
        while True:
            await asyncio.sleep(3)
            if not db.get_settings().get("telegram_token") or not chats():
                continue
            try:
                await self._check_changes()
            except Exception:  # noqa: BLE001
                log.exception("telegram notify failed")

    async def _check_changes(self) -> None:
        bot_name = db.get_settings().get("bot_name") or "Notetaker"
        for m in db.query("SELECT * FROM meetings"):
            before = self._last_status.get(m["id"])
            now = m["status"]
            if before == now:
                continue
            self._last_status[m["id"]] = now
            t = m["title"]
            if now == "waiting_room":
                await broadcast(f"⏳ “{bot_name}” is in the waiting room of “{t}”. Please click Admit in the meeting.",
                                _stop_button(m["id"], "✖️ Cancel"))
            elif now == "recording":
                await broadcast(f"✅ “{bot_name}” joined “{t}” and is taking notes.", _stop_button(m["id"]))
            elif now == "failed":
                await broadcast(f"⚠️ Couldn't take notes in “{t}”.\n{m['error'] or m['status_detail'] or ''}")
            elif now == "missed":
                await broadcast(f"⚠️ Missed “{t}”: the notetaker wasn't running at meeting time.")
            elif now == "transcribing" and before == "recording":
                await broadcast(f"📝 “{t}” is over. Writing up the notes now. I'll send them when they're ready.")
            elif now == "done" and before in ("transcribing", "writing_minutes", None):
                await self.deliver_notes(m, [c["id"] for c in chats()])

    async def deliver_notes(self, m: dict, chat_ids: list[int]) -> None:
        send_full = db.get_settings().get("telegram_send_minutes") == "1"
        t = m["title"]
        for chat_id in chat_ids:
            try:
                if not m.get("minutes"):
                    reason = m.get("error") or m.get("status_detail") or ""
                    await send(chat_id, f"📄 “{t}”: the transcript is ready, but no minutes were written. {reason}")
                elif send_full:
                    await send(chat_id, f"✅ Minutes for “{t}”\n\n{m['minutes']}")
                    body = f"# {t}\n\n{m['minutes']}\n\n---\n\n## Transcript\n\n{m['transcript'] or ''}\n"
                    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in t).strip() or "meeting"
                    await send_file(chat_id, f"{safe}.md", body, caption="Minutes + full transcript")
                else:
                    await send(chat_id, f"✅ Notes are ready for “{t}”. Open Notetaker to read them.\n"
                                        "(To get the minutes here in Telegram, turn it on in Settings → Telegram.)")
            except Exception as e:  # noqa: BLE001
                log.warning("couldn't deliver notes to %s: %s", chat_id, e)


STATUS_WORDS = {
    "scheduled": "scheduled", "joining": "joining", "waiting_room": "in the waiting room",
    "recording": "taking notes", "transcribing": "transcribing", "writing_minutes": "writing minutes",
}

telegram_bot = TelegramBot()
