"""Decides when to send the bot, runs it through the meeting, then makes the transcript and minutes."""
import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone

from . import config, db
from .audio import Recorder, VirtualSink
from .bots import BOTS, JoinFailed, StoppedByUser
from .minutes import MinutesError, write_minutes
from .speakers import build_transcript, load_events
from .transcribe import transcribe

log = logging.getLogger("notetaker.runner")


def _parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts) if ts else None


class Runner:
    def __init__(self) -> None:
        self.live: dict[int, asyncio.Task] = {}
        self.stop_requested: set[int] = set()
        self._processing_lock = asyncio.Lock()  # one transcription at a time (they're CPU-heavy)
        self._wake = asyncio.Event()
        self._background: set[asyncio.Task] = set()

    # ---- scheduling --------------------------------------------------------
    def wake(self) -> None:
        self._wake.set()

    async def loop(self) -> None:
        while True:
            try:
                self._tick()
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=10)
            except asyncio.TimeoutError:
                pass

    def _tick(self) -> None:
        now = datetime.now(timezone.utc)
        for m in db.query("SELECT * FROM meetings WHERE status='scheduled' ORDER BY start_at"):
            start = _parse(m["start_at"])
            if start and now > start + timedelta(minutes=config.MISSED_AFTER_MINUTES):
                if m["notetaker_on"]:
                    db.update_meeting(m["id"], status="missed",
                                      status_detail="The notetaker wasn't running at meeting time.")
                else:
                    db.update_meeting(m["id"], status="skipped",
                                      status_detail="Notetaker was switched off for this meeting.")
                continue
            if not m["notetaker_on"] or m["id"] in self.live:
                continue
            if start and now < start - timedelta(seconds=config.JOIN_EARLY_SECONDS):
                continue
            if len(self.live) >= config.MAX_PARALLEL_MEETINGS:
                db.update_meeting(m["id"], status_detail=(
                    f"Waiting: the notetaker is already in {len(self.live)} meeting(s) "
                    f"(limit {config.MAX_PARALLEL_MEETINGS})."))
                continue
            self.live[m["id"]] = asyncio.create_task(self._attend(m["id"]))

    def request_stop(self, meeting_id: int) -> None:
        self.stop_requested.add(meeting_id)

    def is_live(self, meeting_id: int) -> bool:
        return meeting_id in self.live

    # ---- attending a meeting ----------------------------------------------
    async def _attend(self, meeting_id: int) -> None:
        m = db.get_meeting(meeting_id)
        folder = config.MEETINGS_DIR / str(meeting_id)
        folder.mkdir(parents=True, exist_ok=True)
        audio_path = folder / "audio.ogg"
        bot_name = db.get_settings().get("bot_name") or "Notetaker"
        sink = VirtualSink(f"nt_{meeting_id}")
        recorder: Recorder | None = None
        bot = None
        reason = "The meeting ended."
        recorded = False

        def set_status(status: str, detail: str) -> None:
            db.update_meeting(meeting_id, status=status, status_detail=detail)

        def should_stop() -> bool:
            if meeting_id in self.stop_requested:
                return True
            cur = db.get_meeting(meeting_id)
            return cur is None or not cur["notetaker_on"]

        try:
            db.update_meeting(meeting_id, status="joining", status_detail="Starting the notetaker…", error=None)
            await sink.create()
            bot = BOTS[m["platform"]](m["url"], bot_name, sink.name, folder / "screens", set_status, should_stop)
            await bot.start()
            # Record from the moment the meeting page opens, so nothing at the start is missed.
            recorder = Recorder(sink.name, audio_path)
            await recorder.start()
            await bot.join()

            joined = time.monotonic()
            recorded = True
            db.update_meeting(meeting_id, status="recording", joined_at=db.now_iso(),
                              status_detail="In the meeting and taking notes.")
            # Live captions show who is speaking; we use them to put names in the transcript.
            try:
                captions_on = await bot.enable_captions()
            except Exception:  # noqa: BLE001
                captions_on = False
            bot.start_caption_capture(recorder.started_epoch, folder / "captions.jsonl")
            db.update_meeting(meeting_id, status_detail=(
                "In the meeting and taking notes. Speakers will be named." if captions_on else
                "In the meeting and taking notes. (Couldn't turn on captions, so speakers may not be named.)"))
            await bot.screenshot("captions")
            ended_checks = 0
            silence_limit = config.LEAVE_AFTER_SILENCE_MINUTES * 60
            while True:
                await asyncio.sleep(5)
                if should_stop():
                    reason = "You stopped the notetaker."
                    break
                if recorder.proc and recorder.proc.returncode is not None:
                    raise RuntimeError("The audio recorder stopped unexpectedly.")
                ended_checks = ended_checks + 1 if await bot.has_ended() else 0
                if ended_checks >= 2:
                    reason = "The meeting ended."
                    break
                if recorder.silent_for() > silence_limit:
                    reason = f"Left after {config.LEAVE_AFTER_SILENCE_MINUTES} minutes of silence."
                    break
                if time.monotonic() - joined > config.MAX_MEETING_HOURS * 3600:
                    reason = f"Left after the {config.MAX_MEETING_HOURS}-hour limit."
                    break
                if int(time.monotonic() - joined) % 300 < 5:
                    await bot.screenshot("in_call")
            await bot.screenshot("leaving")
            await bot.leave()
        except StoppedByUser:
            reason = "You stopped the notetaker."
            if not recorded:
                db.update_meeting(meeting_id, status="cancelled", status_detail="Stopped before it joined.")
        except JoinFailed as e:
            db.update_meeting(meeting_id, status="failed", status_detail="Couldn't join.", error=str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("meeting %s failed", meeting_id)
            if bot:
                await bot.screenshot("error")
            if recorded:
                reason = f"The notetaker hit a problem and left early: {e}"
            else:
                db.update_meeting(meeting_id, status="failed", status_detail="Something went wrong.", error=str(e))
        finally:
            if bot:
                await bot.stop_caption_capture()
            if recorder:
                await recorder.stop()
            if bot:
                await bot.close()
            await sink.remove()
            self.live.pop(meeting_id, None)
            self.stop_requested.discard(meeting_id)

        if recorded:
            cur = db.get_meeting(meeting_id) or {}
            joined_at = _parse(cur.get("joined_at"))
            duration = int((datetime.now(timezone.utc) - joined_at).total_seconds()) if joined_at else None
            db.update_meeting(meeting_id, ended_at=db.now_iso(), duration_sec=duration,
                              status="transcribing", status_detail=f"{reason} Waiting to transcribe…")
            await self.process(meeting_id)
        elif audio_path.exists():
            audio_path.unlink(missing_ok=True)  # nothing useful was recorded
        self.wake()

    # ---- after the meeting -------------------------------------------------
    async def process(self, meeting_id: int, minutes_only: bool = False) -> None:
        def progress(status: str):
            def _p(msg: str) -> None:  # safe to call from the transcription thread (db is locked)
                db.update_meeting(meeting_id, status=status, status_detail=msg)
            return _p

        async with self._processing_lock:
            m = db.get_meeting(meeting_id)
            if not m:
                return
            transcript = m["transcript"]
            if not minutes_only:
                audio_path = config.MEETINGS_DIR / str(meeting_id) / "audio.ogg"
                if not audio_path.exists():
                    db.update_meeting(meeting_id, status="failed", error="No recording was saved.")
                    return
                db.update_meeting(meeting_id, status="transcribing", status_detail="Transcribing…")
                try:
                    segments = await asyncio.to_thread(transcribe, audio_path, progress("transcribing"))
                except Exception as e:  # noqa: BLE001
                    log.exception("transcription failed")
                    db.update_meeting(meeting_id, status="failed", status_detail="Transcription failed.",
                                      error=str(e))
                    return
                events = load_events(config.MEETINGS_DIR / str(meeting_id) / "captions.jsonl")
                transcript, names = build_transcript(segments, events)
                db.update_meeting(meeting_id, transcript=transcript, speakers=json.dumps(names))
                m = db.get_meeting(meeting_id)

            if not (transcript or "").strip():
                db.update_meeting(meeting_id, status="done", minutes=None,
                                  status_detail="No speech was heard in the recording.")
                return

            db.update_meeting(meeting_id, status="writing_minutes", status_detail="Writing minutes…")
            start = _parse(m["joined_at"]) or _parse(m["start_at"]) or _parse(m["created_at"])
            date = start.strftime("%d %b %Y") if start else "Unknown"
            try:
                names = json.loads(m.get("speakers") or "[]")
                minutes = await write_minutes(transcript, m["title"], date, progress("writing_minutes"), names)
                db.update_meeting(meeting_id, status="done", minutes=minutes, error=None,
                                  status_detail="Minutes ready.")
            except MinutesError as e:
                db.update_meeting(meeting_id, status="done", status_detail="Transcript ready (no minutes).",
                                  error=str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("minutes failed")
                db.update_meeting(meeting_id, status="done", status_detail="Transcript ready (no minutes).",
                                  error=f"Minutes couldn't be written: {e}")

    def start_background(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)


runner = Runner()
