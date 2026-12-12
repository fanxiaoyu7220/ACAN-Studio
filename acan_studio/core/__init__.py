"""Dependency-light core helpers for ACAN Studio."""

from .auth import DEFAULT_FREE_DAILY_LIMIT, AuthManager, AuthResult, AuthUser
from .browser_cookies import browser_cookie_access_status, browser_cookie_candidates
from .downloader import build_subtitle_attempts, build_yt_dlp_download_attempts
from .errors import platform_stage_suggestion
from .ffmpeg_ops import (
    build_compress_pass_commands,
    build_edit_ready_mp4_command,
    build_enhance_ffmpeg_command,
    is_edit_ready_stream_info,
    parse_ffmpeg_progress,
    with_ffmpeg_progress_args,
)
from .media import (
    build_mp3_to_wav_command,
    calculate_target_bitrates,
    classify_content_type,
    detect_platform,
    extract_first_url,
    format_duration,
    format_file_size,
    format_srt_time,
    parse_srt_time,
    segments_from_srt,
    segments_to_srt,
    srt_to_plain_text,
)
from .process_runner import (
    CommandResult,
    parse_ytdlp_progress,
    run_streaming_command,
    terminate_process,
)
from .settings_store import default_settings, load_settings, save_settings

__all__ = [
    "CommandResult",
    "browser_cookie_access_status",
    "browser_cookie_candidates",
    "build_compress_pass_commands",
    "build_edit_ready_mp4_command",
    "build_enhance_ffmpeg_command",
    "build_mp3_to_wav_command",
    "build_subtitle_attempts",
    "build_yt_dlp_download_attempts",
    "calculate_target_bitrates",
    "classify_content_type",
    "default_settings",
    "detect_platform",
    "extract_first_url",
    "format_duration",
    "format_file_size",
    "format_srt_time",
    "is_edit_ready_stream_info",
    "load_settings",
    "parse_ffmpeg_progress",
    "parse_srt_time",
    "parse_ytdlp_progress",
    "platform_stage_suggestion",
    "run_streaming_command",
    "save_settings",
    "segments_from_srt",
    "segments_to_srt",
    "srt_to_plain_text",
    "terminate_process",
    "with_ffmpeg_progress_args",
]
