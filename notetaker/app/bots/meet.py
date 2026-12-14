"""Google Meet bot. Joins as a guest: the host sees '<bot name>' asking to join and clicks Admit."""
import time

from .. import config
from .base import BaseBot, JoinFailed, rx

CANT_JOIN = rx(r"you can.t join this (video )?call|check your meeting code|invalid video call name|"
               r"this meeting has ended|meeting code has expired|you can.t create a meeting yourself")
DENIED = rx(r"denied your request|you.ve been removed|you can.t join this call|no one responded|"
            r"your request to join wasn.t accepted|someone in the call denied")
WAITING = rx(r"asking to be let in|please wait until a meeting host|waiting for the host|"
             r"you.ll join the call when someone lets you in")
ENDED = rx(r"you left the meeting|you.ve been removed from the meeting|the call has ended|"
           r"you.ve left the call|return to home screen|meeting has ended for everyone|you were removed")
SIGN_IN_NEEDED = rx(r"sign in to join|to join this call, sign in|you need to sign in")


MEET_CAPTION_JS = """() => {
  const region = document.querySelector('div[role="region"][aria-label*="aption" i]');
  if (!region) return null;
  const out = [];
  // Each caption block = avatar picture + speaker name, followed by the words.
  for (const img of region.querySelectorAll('img')) {
    const head = img.parentElement;
    const block = head && head.parentElement;
    if (!block || block === region || !region.contains(block)) continue;
    const name = ((head.innerText || '').trim().split('\\n')[0] || img.alt || '').trim();
    let text = (block.innerText || '').trim();
    if (name && text.startsWith(name)) text = text.slice(name.length).trim();
    if (name && text) out.push({speaker: name, text: text.replace(/\\s+/g, ' ')});
  }
  if (!out.length) {
    // Fallback: blocks whose first line is the name and the rest is the text.
    for (const block of region.querySelectorAll(':scope > div > div, :scope > div')) {
      const lines = (block.innerText || '').trim().split('\\n').map(l => l.trim()).filter(Boolean);
      if (lines.length >= 2 && lines[0].length <= 60) out.push({speaker: lines[0], text: lines.slice(1).join(' ')});
    }
  }
  return out;
}"""


class MeetBot(BaseBot):
    platform = "meet"
    CAPTION_JS = MEET_CAPTION_JS

    async def enable_captions(self) -> bool:
        p = self.page
        if await self.read_captions() is not None:
            return True
        await p.mouse.move(640, 650)  # show the toolbar
        if not await self.click_if_visible([p.get_by_role("button", name=rx(r"turn on captions"))]):
            try:  # keyboard shortcut "c"
                await p.evaluate("document.activeElement && document.activeElement.blur()")
                await p.keyboard.press("c")
            except Exception:  # noqa: BLE001
                pass
        for _ in range(5):
            await p.wait_for_timeout(1000)
            if await self.read_captions() is not None:
                return True
        return False

    def _leave_button(self):
        return self.page.get_by_role("button", name=rx(r"^leave call"))

    async def _dismiss_popups(self) -> None:
        p = self.page
        await self.click_if_visible([
            p.get_by_role("button", name=rx(r"^(accept all|reject all)$")),  # cookie banner (EU)
            p.get_by_role("button", name=rx(r"^(got it|dismiss|close|no thanks|not now)$")),
        ])

    async def join(self) -> None:
        p = self.page
        await self.status("joining", "Opening Google Meet…")
        await p.goto(self.url, wait_until="domcontentloaded", timeout=60_000)

        name_box = p.get_by_role("textbox", name=rx(r"your name|what.s your name"))
        name_box_alt = p.locator('input[type="text"][aria-label], input[placeholder*="name" i]')
        join_btn = p.get_by_role("button", name=rx(r"^(ask to join|join now|join anyway|join here too)"))

        # Wait for the pre-join screen (or an error message)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            await self._dismiss_popups()
            if await self.text_on_page(CANT_JOIN):
                await self.screenshot("cant_join")
                raise JoinFailed("Google Meet says this meeting can't be joined (wrong link, ended, "
                                 "or it doesn't allow guests from outside the organisation).")
            if await self.text_on_page(SIGN_IN_NEEDED):
                await self.screenshot("sign_in_needed")
                raise JoinFailed("This Meet only allows signed-in Google accounts, so a guest bot can't join.")
            if await self.any_visible([name_box, name_box_alt, join_btn]):
                break
            await self.sleep_or_stop(1)
        else:
            await self.screenshot("no_prejoin")
            raise JoinFailed("Google Meet's join screen didn't appear. The page may have changed.")

        await self.sleep_or_stop(2)  # let the screen settle
        for box in (name_box, name_box_alt):
            if await self.is_visible(box):
                await box.first.fill(self.bot_name)
                break

        # Mic and camera off (they're silent/blank anyway; this is just polite)
        await self.click_if_visible([p.get_by_role("button", name=rx(r"turn off microphone"))])
        await self.click_if_visible([p.get_by_role("button", name=rx(r"turn off camera"))])
        await self.screenshot("prejoin")

        if not await self.click_if_visible([join_btn], timeout=5000):
            await self.screenshot("no_join_button")
            raise JoinFailed("Couldn't find the 'Ask to join' button on Google Meet.")

        # Waiting room
        lobby_deadline = time.monotonic() + config.LOBBY_TIMEOUT_MINUTES * 60
        said_waiting = False
        last_shot = 0.0
        while time.monotonic() < lobby_deadline:
            if time.monotonic() - last_shot > 30:
                await self.screenshot("lobby")
                last_shot = time.monotonic()
            if await self.is_visible(self._leave_button()):
                await self._dismiss_popups()
                await self.screenshot("joined")
                return
            if await self.text_on_page(DENIED):
                await self.screenshot("denied")
                raise JoinFailed("The host didn't let the notetaker in.")
            if not said_waiting and await self.text_on_page(WAITING):
                await self.status("waiting_room", "Waiting for the host to admit the notetaker…")
                await self.screenshot("waiting_room")
                said_waiting = True
            await self.sleep_or_stop(2)
        await self.screenshot("lobby_timeout")
        raise JoinFailed(f"Nobody admitted the notetaker within {config.LOBBY_TIMEOUT_MINUTES} minutes.")

    async def has_ended(self) -> bool:
        if await self.is_visible(self._leave_button()):
            return False
        if await self.text_on_page(ENDED):
            return True
        # Leave button gone and no ended message: re-check once (the toolbar can hide briefly)
        await self.page.mouse.move(640, 600)
        return not await self.is_visible(self._leave_button())

    async def leave(self) -> None:
        await self.click_if_visible([self._leave_button()])
