"""Shared browser logic for meeting bots.

The bot is a real Chromium browser on a virtual screen. Its microphone plays silence
and its camera shows a plain grey picture, so it can never disturb a call. Everything
the meeting plays goes to a private virtual speaker that we record.
"""
import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Awaitable, Callable

from playwright.async_api import Browser, BrowserContext, Locator, Page, Playwright, async_playwright

from .. import config

log = logging.getLogger("notetaker.bot")

StatusFn = Callable[[str, str], Awaitable[None] | None]
StopFn = Callable[[], bool]


class JoinFailed(Exception):
    """The bot could not get into the meeting. The message is shown to the user."""


class StoppedByUser(Exception):
    pass


def rx(text: str) -> re.Pattern:
    return re.compile(text, re.IGNORECASE)


class BaseBot:
    platform = "unknown"

    def __init__(self, url: str, bot_name: str, sink_name: str, debug_dir: Path,
                 on_status: StatusFn, should_stop: StopFn):
        self.url = url
        self.bot_name = bot_name
        self.sink_name = sink_name
        self.debug_dir = debug_dir
        self.on_status = on_status
        self.should_stop = should_stop
        self._pw: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.speakers: set[str] = set()
        self._caption_task: asyncio.Task | None = None

    # ---- browser lifecycle -------------------------------------------------
    async def start(self) -> None:
        self._pw = await async_playwright().start()
        media = config.MEDIA_DIR
        self.browser = await self._pw.chromium.launch(
            headless=False,  # meeting sites block "headless" browsers; we use a virtual screen instead
            ignore_default_args=["--mute-audio", "--enable-automation"],
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-audio-capture={media / 'silence.wav'}",
                f"--use-file-for-fake-video-capture={media / 'blank.y4m'}",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--window-size=1280,720",
                "--lang=en-US",
            ],
            env={**os.environ, "PULSE_SINK": self.sink_name, "LANG": "en_US.UTF-8"},
        )
        self.context = await self.browser.new_context(
            viewport={"width": 1280, "height": 720},
            locale="en-US",
            permissions=["microphone", "camera", "notifications"],
        )
        await self.context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        self.page = await self.context.new_page()

    async def close(self) -> None:
        for closer in (self.context, self.browser):
            try:
                if closer:
                    await closer.close()
            except Exception:  # noqa: BLE001
                pass
        if self._pw:
            try:
                await self._pw.stop()
            except Exception:  # noqa: BLE001
                pass

    async def screenshot(self, label: str) -> None:
        """Saves what the bot sees, so problems can be understood later."""
        if not self.page:
            return
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            await self.page.screenshot(path=str(self.debug_dir / f"{label}.png"))
            await self.page.screenshot(path=str(self.debug_dir / "latest.png"))
        except Exception as e:  # noqa: BLE001
            log.debug("screenshot failed: %s", e)

    async def status(self, status: str, detail: str) -> None:
        res = self.on_status(status, detail)
        if asyncio.iscoroutine(res):
            await res

    # ---- small helpers -----------------------------------------------------
    @staticmethod
    async def is_visible(loc: Locator) -> bool:
        try:
            return await loc.first.is_visible()
        except Exception:  # noqa: BLE001
            return False

    async def any_visible(self, locators: list[Locator]) -> bool:
        for loc in locators:
            if await self.is_visible(loc):
                return True
        return False

    async def click_if_visible(self, locators: list[Locator], timeout: int = 2000) -> bool:
        for loc in locators:
            if await self.is_visible(loc):
                try:
                    await loc.first.click(timeout=timeout)
                    return True
                except Exception:  # noqa: BLE001
                    continue
        return False

    async def text_on_page(self, pattern: re.Pattern) -> bool:
        assert self.page
        return await self.is_visible(self.page.get_by_text(pattern))

    async def sleep_or_stop(self, seconds: float) -> None:
        if self.should_stop():
            raise StoppedByUser()
        await asyncio.sleep(seconds)

    # ---- live captions → who was speaking when --------------------------------
    # Each platform supplies CAPTION_JS: a function returning [{speaker, text}, ...] for the
    # caption lines currently on screen (or null if captions aren't showing).
    CAPTION_JS = "() => null"

    async def enable_captions(self) -> bool:
        """Turns on the meeting's live captions. Returns True if they are showing."""
        return False

    async def read_captions(self) -> list[dict] | None:
        try:
            return await self.page.evaluate(self.CAPTION_JS)
        except Exception:  # noqa: BLE001
            return None

    def start_caption_capture(self, t0_epoch: float, out_path: Path) -> None:
        """Every second, notes which names are producing captions (saved to captions.jsonl)."""
        self._caption_task = asyncio.create_task(self._caption_loop(t0_epoch, out_path))

    async def stop_caption_capture(self) -> None:
        if self._caption_task:
            self._caption_task.cancel()
            try:
                await self._caption_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _caption_loop(self, t0_epoch: float, out_path: Path) -> None:
        seen: dict[tuple[str, str], str] = {}  # (speaker, start of caption block) -> latest text
        missing_since = time.monotonic()
        with open(out_path, "a", encoding="utf-8") as f:
            while True:
                items = await self.read_captions()
                if items:
                    missing_since = time.monotonic()
                    now = round(time.time() - t0_epoch, 2)
                    for it in items[-8:]:
                        speaker = (it.get("speaker") or "").strip()[:80]
                        text = (it.get("text") or "").strip()
                        if not speaker or not text:
                            continue
                        key = (speaker, text[:25])
                        if seen.get(key) != text:
                            seen[key] = text
                            self.speakers.add(speaker)
                            f.write(json.dumps({"t": now, "speaker": speaker, "text": text[-300:]}) + "\n")
                            f.flush()
                    if len(seen) > 500:
                        seen = dict(list(seen.items())[-200:])
                elif time.monotonic() - missing_since > 60:
                    # Captions disappeared (someone may have turned them off for the bot): try again.
                    missing_since = time.monotonic()
                    try:
                        await self.enable_captions()
                    except Exception:  # noqa: BLE001
                        pass
                await asyncio.sleep(1)

    # ---- what each platform implements -------------------------------------
    async def join(self) -> None:
        """Get into the meeting. Returns once the bot is inside the call."""
        raise NotImplementedError

    async def has_ended(self) -> bool:
        raise NotImplementedError

    async def leave(self) -> None:
        raise NotImplementedError
