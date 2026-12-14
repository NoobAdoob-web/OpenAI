"""Microsoft Teams bot. Joins from the browser as a guest; the organiser admits it from the lobby."""
import time

from .. import config
from .base import BaseBot, JoinFailed, rx

CANT_JOIN = rx(r"you can.t join this meeting|this meeting (link )?(is invalid|has expired)|"
               r"we couldn.t find (this|the) meeting|meeting not found|anonymous join.*(disabled|not allowed)|"
               r"isn.t available|only people with access can join")
SIGN_IN_NEEDED = rx(r"sign in to join|you need to sign in|please sign in to join|only signed.in")
DENIED = rx(r"denied access|you were denied|no one responded|your request to join was declined|"
            r"you.ve been removed|you were removed|someone in the meeting removed you")
WAITING = rx(r"let you in soon|we.ve let people in the meeting know you.re waiting|"
             r"when the meeting starts, we.ll let|waiting for (someone|the organizer)|you.re in the lobby")
ENDED = rx(r"the meeting has ended|you.ve been removed from this meeting|you left the meeting|"
           r"your call ended|call ended|the meeting ended|thanks for joining")


TEAMS_CAPTION_JS = """() => {
  const texts = document.querySelectorAll('[data-tid="closed-caption-text"]');
  const wrapper = document.querySelector('[data-tid="closed-caption-v2-window-wrapper"], [data-tid="closed-captions-renderer"]');
  if (!texts.length) return wrapper ? [] : null;
  const out = [];
  for (const el of texts) {
    let node = el, author = null;
    for (let i = 0; i < 6 && node && !author; i++) {
      node = node.parentElement;
      author = node && node.querySelector('[data-tid="author"]');
    }
    const speaker = author ? author.innerText.trim() : '';
    const text = (el.innerText || '').trim();
    if (speaker && text) out.push({speaker, text});
  }
  return out;
}"""


class TeamsBot(BaseBot):
    platform = "teams"
    CAPTION_JS = TEAMS_CAPTION_JS

    async def enable_captions(self) -> bool:
        p = self.page
        if await self.read_captions() is not None:
            return True
        more = [p.locator('#callingButtons-showMoreBtn, [data-tid="more-button"]'),
                p.get_by_role("button", name=rx(r"^more( actions| options)?$"))]
        captions_item = [p.get_by_role("menuitem", name=rx(r"(turn on|show) live captions|^live captions|^captions")),
                         p.get_by_role("menuitemcheckbox", name=rx(r"live captions|^captions"))]
        language_item = [p.get_by_role("menuitem", name=rx(r"language and speech"))]
        try:
            await p.mouse.move(640, 650)
            if not await self.click_if_visible(more):
                return False
            await p.wait_for_timeout(800)
            if not await self.click_if_visible(captions_item):
                if await self.click_if_visible(language_item):
                    await p.wait_for_timeout(800)
                    await self.click_if_visible(captions_item)
            await p.keyboard.press("Escape")
        except Exception:  # noqa: BLE001
            pass
        for _ in range(5):
            await p.wait_for_timeout(1000)
            if await self.read_captions() is not None:
                return True
        return False

    def _leave_button(self):
        p = self.page
        return p.locator('#hangup-button, [data-tid="hangup-main-btn"], [data-tid="call-hangup"], '
                         'button[aria-label^="Leave" i]')

    async def join(self) -> None:
        p = self.page
        await self.status("joining", "Opening Microsoft Teams…")
        await p.goto(self.url, wait_until="domcontentloaded", timeout=60_000)

        continue_in_browser = [
            p.get_by_role("button", name=rx(r"continue on this browser|join on the web instead|"
                                            r"use the web app instead|join on the web")),
            p.get_by_role("link", name=rx(r"continue on this browser|join on the web instead|use the web app instead")),
            p.locator('[data-tid="joinOnWeb"]'),
        ]
        name_box = [
            p.locator('input[data-tid="prejoin-display-name-input"]'),
            p.get_by_placeholder(rx(r"type your name|enter your name|your name|name")),
        ]
        join_btn = [
            p.locator('[data-tid="prejoin-join-button"]'),
            p.get_by_role("button", name=rx(r"^join now")),
        ]

        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            await self.click_if_visible(continue_in_browser)
            if await self.text_on_page(CANT_JOIN):
                await self.screenshot("cant_join")
                raise JoinFailed("Teams says this meeting can't be joined by guests (wrong link, ended, or the "
                                 "organisation blocks guests).")
            if await self.text_on_page(SIGN_IN_NEEDED):
                await self.screenshot("sign_in_needed")
                raise JoinFailed("This Teams meeting only allows signed-in accounts, so a guest bot can't join.")
            if await self.any_visible(name_box + join_btn):
                break
            await self.sleep_or_stop(1.5)
        else:
            await self.screenshot("no_prejoin")
            raise JoinFailed("Teams' join screen didn't appear. The page may have changed.")

        await self.sleep_or_stop(2)
        for box in name_box:
            if await self.is_visible(box):
                await box.first.fill(self.bot_name)
                break

        # Camera off, mic muted. Audio stays on "computer audio" so the bot can hear the call.
        for tid, label in (("toggle-video", r"camera|video"), ("toggle-mute", r"microphone|mic")):
            for switch in (p.locator(f'input[data-tid="{tid}"]'), p.get_by_role("switch", name=rx(label))):
                try:
                    if await self.is_visible(switch) and await switch.first.is_checked():
                        await switch.first.uncheck(timeout=2000)
                        break
                except Exception:  # noqa: BLE001
                    continue
        await self.screenshot("prejoin")

        if not await self.click_if_visible(join_btn, timeout=5000):
            await self.screenshot("no_join_button")
            raise JoinFailed("Couldn't find the 'Join now' button on Teams.")

        lobby_deadline = time.monotonic() + config.LOBBY_TIMEOUT_MINUTES * 60
        said_waiting = False
        last_shot = 0.0
        while time.monotonic() < lobby_deadline:
            if time.monotonic() - last_shot > 30:
                await self.screenshot("lobby")
                last_shot = time.monotonic()
            if await self.is_visible(self._leave_button()):
                await self.screenshot("joined")
                return
            if await self.text_on_page(DENIED):
                await self.screenshot("denied")
                raise JoinFailed("The organiser didn't let the notetaker in.")
            if not said_waiting and await self.text_on_page(WAITING):
                await self.status("waiting_room", "In the Teams lobby, waiting to be admitted…")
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
        await self.page.mouse.move(640, 650)  # wake up a hidden toolbar
        await self.page.wait_for_timeout(1000)
        return not await self.is_visible(self._leave_button())

    async def leave(self) -> None:
        await self.click_if_visible([self._leave_button()])
