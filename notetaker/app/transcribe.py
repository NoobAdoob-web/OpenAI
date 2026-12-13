"""Speech-to-text that runs entirely on this computer (faster-whisper). Nothing is uploaded."""
import logging
import os
import threading
from pathlib import Path
from typing import Callable

from . import config

log = logging.getLogger("notetaker.transcribe")
_model = None
_model_lock = threading.Lock()


def _get_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel  # imported lazily: it's slow to load

            _model = WhisperModel(
                config.WHISPER_MODEL,
                device="cpu",
                compute_type="int8",
                cpu_threads=os.cpu_count() or 4,
                download_root=str(config.DATA_DIR / "models" / "whisper"),
            )
        return _model


def _stamp(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def transcribe(audio_path: Path, progress: Callable[[str], None] = lambda _m: None) -> str:
    """Returns the transcript as lines of '[hh:mm:ss] text'. Blocking; run it in a thread."""
    progress("Preparing the speech model (the first time, this downloads ~500 MB)…")
    model = _get_model()
    language = None if config.WHISPER_LANGUAGE in ("", "auto") else config.WHISPER_LANGUAGE
    segments, info = model.transcribe(
        str(audio_path),
        language=language,
        task="translate" if config.TRANSLATE_TO_ENGLISH else "transcribe",
        vad_filter=True,  # skip silence: much faster on long calls
        beam_size=1,
        condition_on_previous_text=False,
    )
    total = max(info.duration or 1.0, 1.0)
    lines: list[str] = []
    last_pct = -1
    for seg in segments:
        text = seg.text.strip()
        if text:
            lines.append(f"[{_stamp(seg.start)}] {text}")
        pct = int(min(seg.end / total, 1.0) * 100)
        if pct >= last_pct + 5:
            last_pct = pct
            progress(f"Transcribing… {pct}%")
    return "\n".join(lines)
