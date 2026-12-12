"""FFmpeg command builders and progress parsing shared across ACAN Studio."""

from __future__ import annotations

from pathlib import Path


_PROGRESS_NOISE_PREFIXES = (
    "frame=",
    "fps=",
    "stream_",
    "bitrate=",
    "total_size=",
    "out_time_us=",
    "out_time_ms=",
    "out_time=",
    "dup_frames=",
    "drop_frames=",
    "speed=",
    "progress=",
)


def is_ffmpeg_progress_key_line(line: str) -> bool:
    """Return True for raw ``-progress pipe:1`` telemetry lines."""

    stripped = (line or "").strip().lower()
    return stripped.startswith(_PROGRESS_NOISE_PREFIXES)


def _format_eta(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _parse_out_time_text(value: str) -> float | None:
    parts = (value or "").strip().split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
        return max(0.0, hours * 3600 + minutes * 60 + seconds)
    except ValueError:
        return None


def parse_ffmpeg_progress(
    line: str,
    duration_seconds: float,
    state: dict | None = None,
) -> dict | None:
    """Parse ``ffmpeg -progress pipe:1`` lines into ``percent/speed/eta``.

    ``state`` accumulates fields across lines in a single progress block until
    ``progress=continue`` or ``progress=end`` arrives.
    """

    if not duration_seconds or duration_seconds <= 0:
        return None
    text = (line or "").strip()
    if "=" not in text:
        return None
    key, value = text.split("=", 1)
    key = key.strip()
    value = value.strip()
    tracker = state if state is not None else {}

    if key in ("out_time_us", "out_time_ms"):
        try:
            micros = int(value)
            if micros >= 0:
                tracker["out_seconds"] = micros / 1_000_000.0
        except ValueError:
            pass
        return None

    if key == "out_time":
        parsed = _parse_out_time_text(value)
        if parsed is not None:
            tracker["out_seconds"] = parsed
        return None

    if key == "speed":
        tracker["speed"] = value if value and value != "N/A" else ""
        return None

    if key != "progress":
        return None

    if value == "end":
        return {
            "percent": 100.0,
            "speed": tracker.get("speed", ""),
            "eta": "00:00",
        }

    out_seconds = tracker.get("out_seconds")
    if out_seconds is None:
        return None

    percent = max(0.0, min(99.9, (out_seconds / float(duration_seconds)) * 100.0))
    speed_text = tracker.get("speed", "")
    eta_text = ""
    if speed_text.endswith("x"):
        try:
            speed_factor = float(speed_text[:-1])
            if speed_factor > 0:
                remaining = max(0.0, (float(duration_seconds) - out_seconds) / speed_factor)
                eta_text = _format_eta(remaining)
        except ValueError:
            pass

    return {
        "percent": percent,
        "speed": speed_text,
        "eta": eta_text,
    }


def with_ffmpeg_progress_args(command: list[str]) -> list[str]:
    """Insert ``-progress pipe:1 -nostats`` right after the ffmpeg binary."""

    if not command:
        return []
    if "-progress" in command:
        return list(command)
    return [str(command[0]), "-progress", "pipe:1", "-nostats", *[str(arg) for arg in command[1:]]]


def is_edit_ready_stream_info(video_stream: dict | None, audio_stream: dict | None = None) -> bool:
    """Return True when streams are already H.264 (yuv420p) + AAC (or no audio)."""

    if not video_stream:
        return False
    video_codec = (video_stream.get("codec_name") or "").lower()
    pix_fmt = (video_stream.get("pix_fmt") or "").lower()
    if video_codec != "h264" or pix_fmt != "yuv420p":
        return False
    if audio_stream is not None:
        audio_codec = (audio_stream.get("codec_name") or "").lower()
        if audio_codec and audio_codec != "aac":
            return False
    return True


def build_edit_ready_mp4_command(
    ffmpeg_path: str | Path,
    input_path: str | Path,
    output_path: str | Path,
    *,
    hardware_accel: bool = False,
    stream_copy: bool = False,
    include_progress: bool = False,
) -> list[str]:
    """Build an ffmpeg command producing a Jianying-compatible H.264/AAC MP4."""

    if stream_copy:
        command = [
            str(ffmpeg_path),
            "-y",
            "-i",
            str(input_path),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    elif hardware_accel:
        command = [
            str(ffmpeg_path),
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "h264_videotoolbox",
            "-q:v",
            "68",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    else:
        command = [
            str(ffmpeg_path),
            "-y",
            "-i",
            str(input_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]

    return with_ffmpeg_progress_args(command) if include_progress else command


def build_enhance_ffmpeg_command(
    ffmpeg_path: str | Path,
    input_path: str | Path,
    output_path: str | Path,
    mode: str,
    *,
    hardware_accel: bool = False,
    include_progress: bool = False,
) -> list[str]:
    """Build an ffmpeg command for fast or 4K video enhancement."""

    if mode == "快速增强":
        vf_filter = "hqdn3d=0.8:0.8:3:3,unsharp=3:3:0.4:3:3:0.2"
        preset = "medium"
        vt_quality = "68"
    else:
        vf_filter = "scale=3840:-2:flags=lanczos,hqdn3d=1.5:1.5:6:6,unsharp=5:5:0.8:3:3:0.4"
        preset = "slow"
        vt_quality = "72"

    if hardware_accel:
        video_args = ["-c:v", "h264_videotoolbox", "-q:v", vt_quality]
    else:
        video_args = ["-c:v", "libx264", "-preset", preset, "-crf", "18"]

    command = [
        str(ffmpeg_path),
        "-y",
        "-i",
        str(input_path),
        "-vf",
        vf_filter,
        *video_args,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    return with_ffmpeg_progress_args(command) if include_progress else command


def build_compress_pass_commands(
    ffmpeg_path: str | Path,
    input_path: str | Path,
    output_path: str | Path,
    video_bitrate_kbps: int,
    audio_bitrate_kbps: int,
    passlog_prefix: str | Path,
    null_output: str,
    *,
    include_progress: bool = False,
) -> tuple[list[str], list[str]]:
    """Build two-pass libx264 compression commands targeting a specific bitrate."""

    pass1 = [
        str(ffmpeg_path),
        "-y",
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-b:v",
        f"{video_bitrate_kbps}k",
        "-pass",
        "1",
        "-passlogfile",
        str(passlog_prefix),
        "-an",
        "-f",
        "mp4",
        str(null_output),
    ]
    pass2 = [
        str(ffmpeg_path),
        "-y",
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-b:v",
        f"{video_bitrate_kbps}k",
        "-pass",
        "2",
        "-passlogfile",
        str(passlog_prefix),
        "-c:a",
        "aac",
        "-b:a",
        f"{audio_bitrate_kbps}k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    if include_progress:
        return with_ffmpeg_progress_args(pass1), with_ffmpeg_progress_args(pass2)
    return pass1, pass2
