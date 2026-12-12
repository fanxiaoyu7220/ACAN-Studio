"""Subprocess streaming, throttling, progress parsing, and cancellation."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

from acan_studio.core.ffmpeg_ops import is_ffmpeg_progress_key_line, parse_ffmpeg_progress


YTDLP_PERCENT_PATTERN = re.compile(r"\[download\]\s+(?P<percent>\d+(?:\.\d+)?)%")
YTDLP_SPEED_PATTERN = re.compile(r"\bat\s+(?P<speed>\S+/s)")
YTDLP_ETA_PATTERN = re.compile(r"\bETA\s+(?P<eta>\S+)")


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    output: str
    cancelled: bool = False


def parse_ytdlp_progress(line: str) -> dict | None:
    """Parse yt-dlp ``[download] XX.X% at ... ETA ...`` lines."""

    percent_match = YTDLP_PERCENT_PATTERN.search(line or "")
    if not percent_match:
        return None

    speed_match = YTDLP_SPEED_PATTERN.search(line)
    eta_match = YTDLP_ETA_PATTERN.search(line)
    return {
        "percent": float(percent_match.group("percent")),
        "speed": speed_match.group("speed") if speed_match else "",
        "eta": eta_match.group("eta") if eta_match else "",
    }


def is_noisy_command_line(line: str) -> bool:
    """Return True for high-frequency download/transcode progress lines."""

    text = (line or "").strip()
    if not text:
        return False
    lowered = text.lower()
    if is_ffmpeg_progress_key_line(text):
        return True
    if lowered.startswith("[download]") and "%" in lowered:
        return True
    return " time=" in lowered and (" bitrate=" in lowered or " speed=" in lowered)


def terminate_process(process: subprocess.Popen | None) -> None:
    """Terminate a running subprocess and its child process group."""

    if process is None or process.poll() is not None:
        return
    if os.name == "posix":
        try:
            pgid = os.getpgid(process.pid)
            os.killpg(pgid, signal.SIGTERM)
            return
        except OSError:
            pass
    try:
        process.terminate()
    except OSError:
        pass


def _force_kill_if_alive(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            return
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def run_streaming_command(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    on_log: Callable[[str], None] | None = None,
    on_progress: Callable[[dict], None] | None = None,
    cancel_event: threading.Event | None = None,
    on_process_change: Callable[[subprocess.Popen | None], None] | None = None,
    duration_seconds: float = 0.0,
    min_noisy_interval: float = 0.8,
) -> CommandResult:
    """Execute ``command`` while streaming throttled logs and progress updates."""

    if cancel_event and cancel_event.is_set():
        return CommandResult(returncode=-1, output="", cancelled=True)

    output_lines: list[str] = []
    pending_noisy = ""
    last_emit_at = 0.0
    ffmpeg_state: dict = {}

    def emit_log(message: str) -> None:
        if on_log is not None and message:
            on_log(message)

    def flush_noisy() -> None:
        nonlocal pending_noisy, last_emit_at
        if pending_noisy:
            emit_log(pending_noisy)
            pending_noisy = ""
            last_emit_at = time.monotonic()

    popen_kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
        "env": env,
    }
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    elif os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    process = subprocess.Popen(command, **popen_kwargs)
    if on_process_change is not None:
        on_process_change(process)

    stop_watcher = threading.Event()
    if cancel_event is not None:
        def _watch_cancel() -> None:
            while not stop_watcher.wait(0.05):
                if cancel_event.is_set():
                    terminate_process(process)
                    return

        threading.Thread(target=_watch_cancel, daemon=True).start()

    cancelled = False
    try:
        if process.stdout:
            for line in process.stdout:
                if cancel_event and cancel_event.is_set():
                    cancelled = True
                    terminate_process(process)
                    break

                clean_line = line.rstrip()
                if not clean_line:
                    continue

                if is_ffmpeg_progress_key_line(clean_line):
                    if on_progress is not None and duration_seconds > 0:
                        ff_progress = parse_ffmpeg_progress(clean_line, duration_seconds, ffmpeg_state)
                        if ff_progress:
                            on_progress(ff_progress)
                    continue

                output_lines.append(clean_line)
                if not is_noisy_command_line(clean_line):
                    flush_noisy()
                    emit_log(clean_line)
                else:
                    now = time.monotonic()
                    if now - last_emit_at >= min_noisy_interval:
                        last_emit_at = now
                        pending_noisy = ""
                        emit_log(clean_line)
                    else:
                        pending_noisy = clean_line

                if on_progress is not None:
                    yt_progress = parse_ytdlp_progress(clean_line)
                    if yt_progress:
                        on_progress(yt_progress)

        if cancel_event and cancel_event.is_set():
            cancelled = True
            terminate_process(process)

        try:
            returncode = process.wait(timeout=3 if cancelled else None)
        except subprocess.TimeoutExpired:
            _force_kill_if_alive(process)
            returncode = process.wait()
    finally:
        stop_watcher.set()
        if process.stdout:
            try:
                process.stdout.close()
            except OSError:
                pass
        flush_noisy()
        if on_process_change is not None:
            on_process_change(None)

    return CommandResult(
        returncode=returncode,
        output="\n".join(output_lines).strip(),
        cancelled=cancelled,
    )
