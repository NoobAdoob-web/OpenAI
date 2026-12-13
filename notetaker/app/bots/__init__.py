"""Meeting bots and link handling."""
from urllib.parse import parse_qs, unquote, urlparse

from .base import BaseBot, JoinFailed, StoppedByUser  # noqa: F401
from .meet import MeetBot
from .teams import TeamsBot


def clean_link(url: str) -> str:
    """Unwraps Outlook 'Safe Links' and Google redirect links, so pasted links just work."""
    url = url.strip().strip("<>").strip()
    for _ in range(3):
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        qs = parse_qs(parsed.query)
        if host.endswith("safelinks.protection.outlook.com") and "url" in qs:
            url = unquote(qs["url"][0])
        elif host in {"www.google.com", "google.com"} and parsed.path == "/url" and ("q" in qs or "url" in qs):
            url = unquote((qs.get("q") or qs.get("url"))[0])
        else:
            break
    return url


def detect_platform(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    if host == "meet.google.com":
        return "meet"
    if host in {"teams.microsoft.com", "teams.live.com", "teams.microsoft.us", "gov.teams.microsoft.us"} \
            or host.endswith(".teams.microsoft.com"):
        return "teams"
    return None


BOTS = {"meet": MeetBot, "teams": TeamsBot}
