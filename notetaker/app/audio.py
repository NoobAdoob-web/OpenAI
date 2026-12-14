"""Virtual sound card per meeting, and the recorder that saves what the bot hears."""
import asyncio
import logging
import re
import time
from pathlib import Path

log = logging.getLogger("notetaker.audio")


async def _run(*args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {err.decode().strip()}")
    return out.decode().strip()


class VirtualSink:
    """A private 'speaker' for one meeting. The bot's browser plays into it; we record from it."""

    def __init__(self, name: str):
        self.name = name
        self.module_id: str | None = None

    async def create(self) -> None:
        try:
            await _run("pactl", "info")
        except RuntimeError:
            # The sound system isn't running (it can stop after sleep/restart): start it again.
            await _run("/usr/local/bin/start-audio.sh")
        self.module_id = await _run(
            "pactl", "load-module", "module-null-sink",
            f"sink_name={self.name}", f"sink_properties=device.description={self.name}",
        )

    async def remove(self) -> None:
        if self.module_id:
            try:
                await _run("pactl", "unload-module", self.module_id)
            except Exception as e:  # noqa: BLE001
                log.warning("Could not remove sink %s: %s", self.name, e)
            self.module_id = None


class Recorder:
    """Records a sink to a small Opus file and keeps track of how long the call has been silent."""

    def __init__(self, sink: str, out_path: Path, silence_db: int = -50):
        self.sink = sink
        self.out_path = out_path
        self.silence_db = silence_db
        self.proc: asyncio.subprocess.Process | None = None
        self._silent_since: float | None = None
        self._reader: asyncio.Task | None = None
        self.started_at: float | None = None
        self.started_epoch: float = 0.0  # wall-clock start, to line captions up with the audio

    async def start(self) -> None:
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self.proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-nostats", "-loglevel", "info", "-y",
            "-f", "pulse", "-i", f"{self.sink}.monitor",
            # silencedetect reports silences of 5s+; we track how long silence lasts ourselves.
            "-af", f"silencedetect=noise={self.silence_db}dB:d=5",
            "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "24k",
            str(self.out_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        self.started_at = time.monotonic()
        self.started_epoch = time.time()
        self._silent_since = None  # ffmpeg tells us when a silence starts (after 5s of it)
        self._reader = asyncio.create_task(self._read_stderr())

    async def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        start_re = re.compile(r"silence_start: (-?[\d.]+)")
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                break
            text = line.decode(errors="ignore")
            if "silence_end" in text:
                self._silent_since = None
            elif m := start_re.search(text):
                # silence began this many seconds into the recording
                assert self.started_at is not None
                self._silent_since = self.started_at + max(0.0, float(m.group(1)))

    def silent_for(self) -> float:
        """Seconds of continuous silence up to now (0 if someone is talking)."""
        if self._silent_since is None:
            return 0.0
        return time.monotonic() - self._silent_since

    async def stop(self) -> None:
        if not self.proc or self.proc.returncode is not None:
            return
        try:
            assert self.proc.stdin
            self.proc.stdin.write(b"q")  # ask ffmpeg to finish the file cleanly
            await self.proc.stdin.drain()
            await asyncio.wait_for(self.proc.wait(), timeout=15)
        except Exception:  # noqa: BLE001
            self.proc.kill()
            await self.proc.wait()
        if self._reader:
            self._reader.cancel()
