"""Turns a transcript into meeting minutes using a local AI model (Ollama)."""
import logging
import re
from typing import Callable

import httpx

from . import config

log = logging.getLogger("notetaker.minutes")

MINUTES_FORMAT = """MEETING: [title]  |  DATE: [date]  |  CLIENT/PROJECT: [name, or TBC]
ATTENDEES: [names mentioned, or "Not identified"]

## 1. Summary
(3–4 lines, plain English)

## 2. Key discussion points
(bullets, grouped by topic)

## 3. Decisions made
(only things clearly agreed)

## 4. Action items
| Action | Owner | Due date | Status |
|---|---|---|---|
(If no owner or date was stated, write "TBC" – do not guess.)

## 5. Open questions / risks

## 6. Next meeting
(if mentioned)

## Follow-up email
(a short, professional email to attendees summarising decisions and action items, ready to paste into Outlook or Gmail)"""

RULES = """Rules: Use only what is in the transcript. Do not invent numbers, names or dates.
Lines may start with the speaker's name ("Name: words"). Use those names for attendees and owners,
but only name an owner when the transcript makes it clear who will do it.
Keep it concise. Use British/Indian English spelling. Reply in Markdown."""

# Same prompt the user can paste into Microsoft Copilot with a transcript.
COPILOT_PROMPT = f"""You are my meeting minutes assistant. Using the transcript below, write minutes in this exact format:

{MINUTES_FORMAT}

{RULES}"""

CHUNK_WORDS = 3000


class MinutesError(Exception):
    pass


def _clean(text: str) -> str:
    """Removes 'thinking' blocks and a ```markdown wrapper some models add."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    m = re.fullmatch(r"```[a-zA-Z]*\s*\n(.*?)\n?```", text, flags=re.DOTALL)
    return (m.group(1) if m else text).strip()


async def ollama_status() -> dict:
    """Is the minutes AI running, and is the model downloaded?"""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{config.OLLAMA_URL}/api/tags")
            r.raise_for_status()
            names = {m.get("name", "") for m in r.json().get("models", [])}
    except Exception:  # noqa: BLE001
        return {"running": False, "model": config.OLLAMA_MODEL, "model_ready": False}
    wanted = config.OLLAMA_MODEL
    ready = wanted in names or (":" not in wanted and f"{wanted}:latest" in names)
    return {"running": True, "model": wanted, "model_ready": ready}


async def _pull_model(progress: Callable[[str], None]) -> None:
    progress(f"Downloading the AI model '{config.OLLAMA_MODEL}' (first time only, a few GB)…")
    async with httpx.AsyncClient(timeout=None) as client:
        async with client.stream("POST", f"{config.OLLAMA_URL}/api/pull",
                                 json={"model": config.OLLAMA_MODEL, "stream": True}) as r:
            r.raise_for_status()
            last = -1
            async for line in r.aiter_lines():
                if '"error"' in line:
                    raise MinutesError(f"Ollama couldn't download the model: {line}")
                m = re.search(r'"total":(\d+).*"completed":(\d+)', line)
                if m and int(m.group(1)) > 0:
                    pct = int(int(m.group(2)) * 100 / int(m.group(1)))
                    if pct >= last + 5:
                        last = pct
                        progress(f"Downloading the AI model… {pct}%")


async def _chat(prompt: str) -> str:
    async with httpx.AsyncClient(timeout=httpx.Timeout(1800, connect=10)) as client:
        r = await client.post(f"{config.OLLAMA_URL}/api/chat", json={
            "model": config.OLLAMA_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_ctx": 8192, "temperature": 0.2},
        })
        if r.status_code >= 400:
            raise MinutesError(f"Ollama error {r.status_code}: {r.text[:300]}")
        return _clean(r.json()["message"]["content"])


async def write_minutes(transcript: str, title: str, date: str,
                        progress: Callable[[str], None] = lambda _m: None,
                        speakers: list[str] | None = None) -> str:
    status = await ollama_status()
    if not status["running"]:
        raise MinutesError("The Ollama app isn't running on this computer, so minutes weren't written. "
                           "Start Ollama, then click 'Write minutes again'. The transcript is ready.")
    if not status["model_ready"]:
        await _pull_model(progress)

    words = transcript.split()
    header = f"Meeting title: {title}\nMeeting date: {date}\n"
    if speakers:
        header += f"People who spoke: {', '.join(speakers)}\n"

    if len(words) > CHUNK_WORDS + 500:
        # Long call: take notes part by part, then write the minutes from the notes.
        chunks = [" ".join(words[i:i + CHUNK_WORDS]) for i in range(0, len(words), CHUNK_WORDS)]
        notes = []
        for n, chunk in enumerate(chunks, 1):
            progress(f"Writing minutes… reading part {n} of {len(chunks)}")
            notes.append(await _chat(
                f"These are part {n} of {len(chunks)} of a meeting transcript. Write detailed notes: "
                "topics discussed, any decisions, any action items (with who/when if stated), numbers, "
                "dates and open questions. Use only what is in the text. Bullet points only.\n\n"
                f"TRANSCRIPT PART {n}:\n{chunk}"
            ))
        source = "\n\n".join(f"NOTES FROM PART {i}:\n{t}" for i, t in enumerate(notes, 1))
        source_label = "the meeting notes below (taken from the full transcript)"
    else:
        source = f"TRANSCRIPT:\n{transcript}"
        source_label = "the transcript below"

    progress("Writing minutes…")
    return await _chat(
        f"You are my meeting minutes assistant. Using {source_label}, write minutes in this exact format:\n\n"
        f"{MINUTES_FORMAT}\n\n{RULES}\n\n{header}\n{source}"
    )
