"""Who said what: matches the transcript's timings with the names shown in the meeting's live captions."""
import json
from collections import Counter
from pathlib import Path

from .transcribe import Segment

CAPTION_LAG = 1.0      # captions appear about a second after the words are spoken
MERGE_GAP = 1.5        # join a speaker's consecutive sentences if the pause is shorter than this
MAX_LINE_CHARS = 700


def load_events(path: Path) -> list[tuple[float, str]]:
    events = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
                events.append((float(e["t"]) - CAPTION_LAG, str(e["speaker"])))
            except (ValueError, KeyError):
                continue
    return sorted(events)


def assign(segments: list[Segment], events: list[tuple[float, str]]) -> list[str | None]:
    """For each transcript segment, the name of who was speaking (or None if unknown)."""
    names: list[str | None] = []
    for start, end, _text in segments:
        votes = Counter(sp for t, sp in events if start - 0.5 <= t <= end + 1.0)
        if votes:
            names.append(votes.most_common(1)[0][0])
            continue
        mid = (start + end) / 2
        nearest = min(events, key=lambda e: abs(e[0] - mid), default=None)
        names.append(nearest[1] if nearest and abs(nearest[0] - mid) <= 5 else None)
    return names


def _stamp(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_transcript(segments: list[Segment], events: list[tuple[float, str]]) -> tuple[str, list[str]]:
    """Returns ('[hh:mm:ss] Name: words' lines, names of the people who spoke, in order of first speaking)."""
    names = assign(segments, events) if events else [None] * len(segments)
    lines: list[list] = []  # [start, end, name, text]
    for (start, end, text), name in zip(segments, names):
        if lines and lines[-1][2] == name and start - lines[-1][1] <= MERGE_GAP \
                and len(lines[-1][3]) + len(text) < MAX_LINE_CHARS:
            lines[-1][1] = end
            lines[-1][3] += " " + text
        else:
            lines.append([start, end, name, text])
    out = [f"[{_stamp(s)}] {n}: {t}" if n else f"[{_stamp(s)}] {t}" for s, _e, n, t in lines]
    order: list[str] = []
    for n in names:
        if n and n not in order:
            order.append(n)
    return "\n".join(out), order
