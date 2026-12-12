"""Modern pywebview desktop application for ACAN Studio."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, Request, getproxies

from acan_studio import __version__
from acan_studio.core.auth import AuthManager
from acan_studio.core.browser_cookies import browser_cookie_access_status
from acan_studio.core.downloader import (
    build_subtitle_attempts,
    build_yt_dlp_download_attempts,
)
from acan_studio.core.errors import platform_stage_suggestion
from acan_studio.core.ffmpeg_ops import (
    build_compress_pass_commands,
    build_edit_ready_mp4_command,
    build_enhance_ffmpeg_command,
    is_edit_ready_stream_info,
    with_ffmpeg_progress_args,
)
from acan_studio.core.media import (
    build_mp3_to_wav_command,
    calculate_target_bitrates,
    classify_content_type,
    detect_platform,
    extract_first_url,
    format_duration,
    format_file_size,
    segments_from_srt,
    segments_to_srt,
    srt_to_plain_text,
)
from acan_studio.core.network import create_https_context, create_https_opener
from acan_studio.core.process_runner import run_streaming_command, terminate_process
from acan_studio.core.settings_store import load_settings, save_settings


APP_NAME = "LumaBox"
SETTINGS_VERSION = 2
if sys.platform == "win32":
    _WIN_APPDATA = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    CREATOR_DIR = Path.home() / "Videos" / "LumaBox"
    LEGACY_APP_SUPPORT_DIR = _WIN_APPDATA / "ACAN Studio"
    APP_SUPPORT_DIR = _WIN_APPDATA / "LumaBox"
    COMMON_TOOL_DIRS: list[str] = []
elif sys.platform == "darwin":
    CREATOR_DIR = Path.home() / "Movies" / "Creator"
    LEGACY_APP_SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "ACAN Studio"
    APP_SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "LumaBox"
    COMMON_TOOL_DIRS = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
        "/opt/local/bin",
    ]
else:
    CREATOR_DIR = Path.home() / "Videos" / "LumaBox"
    LEGACY_APP_SUPPORT_DIR = Path.home() / ".config" / "ACAN Studio"
    APP_SUPPORT_DIR = Path.home() / ".config" / "LumaBox"
    COMMON_TOOL_DIRS = ["/usr/local/bin", "/usr/bin", "/bin"]

SETTINGS_PATH = APP_SUPPORT_DIR / "settings.json"
AUTH_SESSION_PATH = APP_SUPPORT_DIR / "auth_session.json"
AUTH_MOCK_STORE_PATH = APP_SUPPORT_DIR / "auth_mock_users.json"
EMBEDDED_TOOL_DIR_NAME = "tools"
EMBEDDED_TESSDATA_DIR_NAME = "tessdata"
EMBEDDED_MODEL_DIR_NAME = "models"
FASTER_WHISPER_MODEL_DIR_NAME = "faster-whisper-base"
OCR_OUTPUT_NAME = "video_ocr_text.txt"

VIDEO_DIR_NAME = "Video"
NOTE_DIR_NAME = "Note"
FIXED_DIR_NAME = "Fixed"
SUBTITLE_DIR_NAME = "Subtitles"
OCR_DIR_NAME = "OCR_Text"
TRANSCRIPT_DIR_NAME = "Transcript"
COMPRESSED_DIR_NAME = "Compressed"
ENHANCED_DIR_NAME = "Enhanced"

CONTENT_TYPE_MESSAGES = {
    "video": "视频",
    "note": "图文/笔记",
    "live": "直播",
    "collection": "合集",
    "profile": "用户主页",
    "unknown": "未知",
}

DOWNLOAD_PLATFORMS = {
    "bilibili": {"name": "B站", "folder_name": "Bilibili", "hosts": ("bilibili.com", "b23.tv")},
    "xiaohongshu": {"name": "小红书", "folder_name": "Xiaohongshu", "hosts": ("xiaohongshu.com", "xhslink.com", "xhs.com")},
    "weibo": {"name": "微博", "folder_name": "Weibo", "hosts": ("weibo.com", "weibo.cn", "m.weibo.cn")},
    "youtube": {"name": "YouTube", "folder_name": "YouTube", "hosts": ("youtube.com", "youtu.be")},
    "douyin": {"name": "抖音", "folder_name": "Douyin", "hosts": ("douyin.com", "v.douyin.com", "iesdouyin.com")},
    "mangotv": {"name": "芒果TV", "folder_name": "MangoTV", "hosts": ("mgtv.com", "hunantv.com", "mangotv.com")},
}
UNKNOWN_PLATFORM = {"name": "Other", "folder_name": "Other"}
BROWSER_CHOICES = {"自动": "chrome", "Chrome": "chrome", "Safari": "safari", "Edge": "edge", "Firefox": "firefox"}

YTDLP_EXPECTED_DURATION_PATTERN = re.compile(r"ACAN_EXPECTED_DURATION=(?P<duration>\d+(?:\.\d+)?)")
YTDLP_DOWNLOADED_FILE_PATTERN = re.compile(r"ACAN_DOWNLOADED_FILE=(?P<path>.+)")
WEIBO_VISITOR_URL_KEYWORDS = ("passport.weibo.com", "passport.weibo.com/visitor", "/visitor/visitor")
DOUYIN_JINGXUAN_ERROR_MESSAGE = (
    "检测到这是抖音精选页链接。\n\n目前 yt-dlp 不支持直接下载精选页。\n\n"
    "请点击进入具体视频页面后，使用：分享 → 复制链接，再粘贴到 ACAN Studio 下载。"
)


class _CancelledError(Exception):
    pass


def _desktop_ui_dir() -> Path:
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "acan_studio" / "desktop_ui")
    candidates.append(Path(__file__).resolve().parent / "desktop_ui")
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return candidates[-1]


class DesktopAPI:
    """Thread-safe bridge exposed to the pywebview frontend."""

    _module_probe_cache: dict[str, bool] = {}

    def __init__(self) -> None:
        self._configure_embedded_environment()
        self._migrate_legacy_app_support()
        self.settings = load_settings(
            SETTINGS_PATH,
            CREATOR_DIR,
            settings_version=SETTINGS_VERSION,
            is_macos=(sys.platform == "darwin"),
        )
        self.auth = AuthManager(
            AUTH_SESSION_PATH,
            AUTH_MOCK_STORE_PATH,
            api_base_url=self.settings.get("auth_api_url", ""),
        )
        self.window = None
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._process_lock = threading.Lock()
        self._active_process = None
        self.worker_thread: threading.Thread | None = None

        self._logs: list[str] = []
        self._status_kind = "idle"
        self._status_text = "准备就绪"
        self._working = False
        self._progress_percent = 0.0
        self._progress_text = "任务进度：等待开始"
        self._env_checks: list[dict] = []
        self._last_command = ""
        self._last_reveal_path = ""
        self._last_final_url = ""
        self._last_platform_name = "Other"
        self._pending_alert: dict | None = None

        self._prepare_folders()
        self._log("欢迎使用 光匣 · LumaBox")
        self._log(f"素材库位置：{self._download_root()}")
        self.recheck_env()

    @staticmethod
    def _migrate_legacy_app_support() -> None:
        """Preserve existing settings, cookies, and sessions when renaming from ACAN Studio."""
        if SETTINGS_PATH.exists() or not LEGACY_APP_SUPPORT_DIR.is_dir():
            return
        APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
        for name in ("cookies.txt", "auth_session.json", "auth_mock_users.json", "settings.json"):
            src = LEGACY_APP_SUPPORT_DIR / name
            dst = APP_SUPPORT_DIR / name
            if src.is_file() and not dst.exists():
                shutil.copy2(src, dst)
                if name != "settings.json":
                    try:
                        os.chmod(dst, 0o600)
                    except OSError:
                        pass
        if SETTINGS_PATH.is_file():
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                old_cookie = str(LEGACY_APP_SUPPORT_DIR / "cookies.txt")
                new_cookie = str(APP_SUPPORT_DIR / "cookies.txt")
                if data.get("cookies_txt") == old_cookie and Path(new_cookie).is_file():
                    data["cookies_txt"] = new_cookie
                    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

    def attach_window(self, window) -> None:
        self.window = window

    # ------------------------------------------------------------------
    # State & logging helpers
    # ------------------------------------------------------------------
    def _log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self._logs.append(f"[{timestamp}] {message}")
            if len(self._logs) > 3000:
                self._logs = self._logs[-2500:]

    def _set_working(self, working: bool, status_text: str, status_kind: str | None = None) -> None:
        with self._lock:
            self._working = working
            self._status_text = status_text
            if status_kind:
                self._status_kind = status_kind
            elif working:
                self._status_kind = "working"
            elif status_text == "完成":
                self._status_kind = "done"
            elif status_text in ("操作失败", "已停止", "已取消"):
                self._status_kind = "error"
            else:
                self._status_kind = "idle"

    def _set_progress(self, percent: float, text: str) -> None:
        with self._lock:
            self._progress_percent = max(0.0, min(100.0, float(percent)))
            self._progress_text = text

    def _apply_progress(self, progress: dict) -> None:
        percent = max(0.0, min(100.0, float(progress.get("percent", 0.0))))
        label = progress.get("label") or "任务进度"
        parts = [f"{label}：{percent:.1f}%"]
        if progress.get("speed"):
            parts.append(f"速度：{progress['speed']}")
        if progress.get("eta"):
            parts.append(f"剩余：{progress['eta']}")
        self._set_progress(percent, "｜".join(parts))

    def _alert(self, title: str, message: str) -> None:
        with self._lock:
            self._pending_alert = {"title": title, "message": message}

    def get_state(self, since_log_index: int = 0) -> dict:
        with self._lock:
            start = max(0, min(int(since_log_index), len(self._logs)))
            logs = self._logs[start:]
            alert = self._pending_alert
            self._pending_alert = None
            return {
                "version": __version__,
                "downloadDir": str(self._download_root()),
                "logs": logs,
                "logTotal": len(self._logs),
                "statusKind": self._status_kind,
                "statusText": self._status_text,
                "working": self._working,
                "progressPercent": self._progress_percent,
                "progressText": self._progress_text,
                "envChecks": list(self._env_checks),
                "lastCommand": self._last_command,
                "lastRevealPath": self._last_reveal_path,
                "pendingAlert": alert,
                "auth": self.auth.status_payload(),
            }

    # ------------------------------------------------------------------
    # Account & quota endpoints
    # ------------------------------------------------------------------
    def auth_status(self) -> dict:
        return self.auth.status_payload()

    def auth_send_sms(self, phone: str) -> dict:
        res = self.auth.send_sms_code(phone)
        return {
            "ok": res.ok,
            "message": res.message,
            "debugCode": res.debug_code,
        }

    def auth_login_sms(self, phone: str, code: str, nickname: str = "") -> dict:
        res = self.auth.login_with_sms(phone, code, nickname)
        if res.ok and res.user:
            self._log(f"账号已通过验证码登录：{res.user.display_account()}（{'Pro 会员' if res.user.plan == 'pro' else '免费版'}）")
        return {"ok": res.ok, "message": res.message, "auth": self.auth.status_payload()}

    def auth_login(self, phone: str, password: str) -> dict:
        res = self.auth.login(phone, password)
        if res.ok and res.user:
            self._log(f"账号已登录：{res.user.display_account()}（{'Pro 会员' if res.user.plan == 'pro' else '免费版'}）")
        return {"ok": res.ok, "message": res.message, "auth": self.auth.status_payload()}

    def auth_register(self, phone: str, password: str, nickname: str = "") -> dict:
        res = self.auth.register(phone, password, nickname)
        if res.ok and res.user:
            self._log(f"新账号注册并登录：{res.user.display_account()}")
        return {"ok": res.ok, "message": res.message, "auth": self.auth.status_payload()}

    def auth_logout(self) -> dict:
        acct = self.auth.current_user.display_account() if self.auth.current_user else ""
        self.auth.logout()
        if acct:
            self._log(f"账号已退出登录：{acct}")
        return {"ok": True, "auth": self.auth.status_payload()}

    def auth_redeem_code(self, code: str) -> dict:
        res = self.auth.redeem_code(code)
        if res.ok:
            self._log(res.message)
        return {"ok": res.ok, "message": res.message, "auth": self.auth.status_payload()}

    def auth_toggle_demo_pro(self) -> dict:
        res = self.auth.toggle_demo_pro()
        if res.ok:
            self._log(res.message)
        return {"ok": res.ok, "message": res.message, "auth": self.auth.status_payload()}

    def _require_logged_in(self) -> dict | None:
        if not self.auth.current_user:
            return {"ok": False, "authRequired": True, "error": "请先登录账号后再使用此功能。"}
        return None

    def _authorize_and_consume(self, action_name: str) -> dict | None:
        allowed, reason, gate = self.auth.check_and_consume_quota(action_name)
        if allowed:
            return None
        self._log(f"权限校验未通过：{reason}")
        return {
            "ok": False,
            "error": reason,
            "authRequired": gate == "auth",
            "upgradeRequired": gate == "upgrade",
        }

    def clear_logs(self) -> dict:
        with self._lock:
            self._logs.clear()
        self._log("日志窗口已清空")
        return {"ok": True}

    def copy_text(self, text: str) -> dict:
        try:
            content = text or ""
            if sys.platform == "darwin":
                subprocess.run(["pbcopy"], input=content, text=True, check=True)
            elif sys.platform == "win32":
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                    input=content,
                    text=True,
                    encoding="utf-8",
                    check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                subprocess.run(["xclip", "-selection", "clipboard"], input=content, text=True, check=True)
            self._log("内容已复制到剪贴板")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------
    # Preview, folders, and settings
    # ------------------------------------------------------------------
    def preview_url(self, raw_text: str) -> dict:
        url = extract_first_url(raw_text)
        if not url:
            return {"platform": "", "contentType": "等待识别"}
        platform = self._detect_platform(url)
        ctype = classify_content_type(url, platform["name"])
        return {
            "platform": platform["name"],
            "contentType": CONTENT_TYPE_MESSAGES.get(ctype, "未知"),
        }

    def _download_root(self) -> Path:
        return Path(self.settings.get("download_dir") or str(CREATOR_DIR)).expanduser()

    def _prepare_folders(self) -> None:
        root = self._download_root()
        for item in DOWNLOAD_PLATFORMS.values():
            platform_root = root / item["folder_name"]
            for folder_name in (VIDEO_DIR_NAME, FIXED_DIR_NAME, SUBTITLE_DIR_NAME, OCR_DIR_NAME, TRANSCRIPT_DIR_NAME):
                (platform_root / folder_name).mkdir(parents=True, exist_ok=True)
            if item["name"] in ("抖音", "小红书"):
                (platform_root / NOTE_DIR_NAME).mkdir(parents=True, exist_ok=True)
            if item["name"] == "微博":
                (platform_root / "Audio").mkdir(parents=True, exist_ok=True)
        (root / UNKNOWN_PLATFORM["folder_name"]).mkdir(parents=True, exist_ok=True)
        (root / "Audio").mkdir(parents=True, exist_ok=True)
        (root / COMPRESSED_DIR_NAME).mkdir(parents=True, exist_ok=True)
        (root / ENHANCED_DIR_NAME).mkdir(parents=True, exist_ok=True)

    def get_settings(self) -> dict:
        return dict(self.settings)

    def save_settings_payload(self, payload: dict) -> dict:
        self.settings["download_dir"] = str(payload.get("download_dir") or CREATOR_DIR)
        self.settings["use_hardware_accel"] = bool(payload.get("use_hardware_accel", sys.platform == "darwin"))
        self.settings["browser"] = payload.get("browser") or "自动"
        source = payload.get("cookie_source") or "不使用"
        self.settings["cookie_source"] = source
        self.settings["use_browser_cookie"] = source == "浏览器"
        self.settings["cookies_txt"] = str(payload.get("cookies_txt") or "")
        if "auth_api_url" in payload:
            self.settings["auth_api_url"] = str(payload.get("auth_api_url") or "").strip()
            self.auth = AuthManager(
                AUTH_SESSION_PATH,
                AUTH_MOCK_STORE_PATH,
                api_base_url=self.settings["auth_api_url"],
            )
        save_settings(SETTINGS_PATH, self.settings)
        self._prepare_folders()
        self._log("设置已保存")
        self.recheck_env()
        return {"ok": True}

    def pick_directory(self, initial: str = "") -> str:
        if not self.window:
            return ""
        import webview

        result = self.window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=initial or str(self._download_root()),
        )
        return str(result[0]) if result else ""

    def pick_cookies_file(self) -> str:
        if not self.window:
            return ""
        import webview

        result = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            file_types=("Cookies (*.txt)", "All files (*.*)"),
        )
        return str(result[0]) if result else ""

    def _pick_video_files(self, allow_multiple: bool = True) -> list[str]:
        if not self.window:
            return []
        import webview

        result = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=allow_multiple,
            file_types=("Video files (*.mp4;*.mov;*.mkv;*.avi;*.m4v;*.webm)", "All files (*.*)"),
        )
        return [str(p) for p in result] if result else []

    def _pick_mp3_file(self) -> str:
        if not self.window:
            return ""
        import webview

        result = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("MP3 files (*.mp3)", "All files (*.*)"),
        )
        return str(result[0]) if result else ""

    def open_library(self) -> dict:
        self._prepare_folders()
        library = self._download_root()
        self._open_finder(library)
        self._log(f"已打开素材库：{library}")
        return {"ok": True}

    def open_current_platform(self) -> dict:
        platform_urls = {
            "抖音": "https://www.douyin.com",
            "小红书": "https://www.xiaohongshu.com",
            "微博": "https://weibo.com",
            "YouTube": "https://www.youtube.com",
            "B站": "https://www.bilibili.com",
            "芒果TV": "https://www.mgtv.com",
        }
        url = platform_urls.get(self._last_platform_name) or self._last_final_url or str(self._download_root())
        webbrowser.open(url)
        self._log(f"已打开：{url}")
        return {"ok": True}

    def reveal_last_file(self) -> dict:
        if self._last_reveal_path:
            self._open_finder(Path(self._last_reveal_path))
        return {"ok": True}

    def open_full_disk_access(self) -> dict:
        if sys.platform != "darwin":
            return {"ok": False, "message": "该设置仅适用于 macOS。"}
        try:
            subprocess.Popen(
                ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"],
                env=self._command_environment(),
            )
        except OSError as exc:
            return {"ok": False, "message": f"无法打开系统设置：{exc}"}
        msg = (
            "请在“隐私与安全性 → 完全磁盘访问权限”中允许 ACAN Studio，"
            "然后完全退出并重新打开应用。\n\n也可改为在设置中导入 Cookies.txt。"
        )
        self._log(msg)
        return {"ok": True, "message": msg}

    # ------------------------------------------------------------------
    # Tool discovery & environment checks
    # ------------------------------------------------------------------
    @staticmethod
    def _embedded_resource_roots() -> list[Path]:
        roots: list[Path] = []

        def add(path):
            if not path:
                return
            try:
                resolved = Path(path).expanduser().resolve()
            except Exception:
                return
            if resolved not in roots:
                roots.append(resolved)

        add(os.environ.get("ACAN_STUDIO_EMBEDDED_TOOLS_DIR"))
        add(getattr(sys, "_MEIPASS", None))
        if getattr(sys, "frozen", False):
            try:
                exe = Path(sys.executable).resolve()
                add(exe.parent.parent / "Resources")
                add(exe.parent)
            except Exception:
                pass
        return roots

    @classmethod
    def _bundled_tool_path(cls, tool_name: str) -> str | None:
        names = [tool_name]
        if sys.platform == "win32" and not tool_name.lower().endswith(".exe"):
            names.insert(0, f"{tool_name}.exe")
        for root in cls._embedded_resource_roots():
            for name in names:
                for candidate in (root / EMBEDDED_TOOL_DIR_NAME / name, root / name):
                    if candidate.is_file() and (sys.platform == "win32" or os.access(candidate, os.X_OK)):
                        return str(candidate)
        return None

    @classmethod
    def _bundled_tessdata_dir(cls) -> Path | None:
        for root in cls._embedded_resource_roots():
            candidate = root / EMBEDDED_TESSDATA_DIR_NAME
            if candidate.is_dir():
                return candidate
        return None

    @classmethod
    def _bundled_whisper_model_dir(cls) -> Path | None:
        for root in cls._embedded_resource_roots():
            candidate = root / EMBEDDED_MODEL_DIR_NAME / FASTER_WHISPER_MODEL_DIR_NAME
            if candidate.is_dir() and (candidate / "model.bin").is_file():
                return candidate
        return None

    @classmethod
    def _configure_embedded_environment(cls) -> None:
        tool_dirs = [str(r / EMBEDDED_TOOL_DIR_NAME) for r in cls._embedded_resource_roots() if (r / EMBEDDED_TOOL_DIR_NAME).is_dir()]
        if tool_dirs:
            os.environ["PATH"] = os.pathsep.join([*tool_dirs, os.environ.get("PATH", "")])
        tessdata_dir = cls._bundled_tessdata_dir()
        if tessdata_dir:
            os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)

    def _command_environment(self) -> dict[str, str]:
        env = os.environ.copy()
        tool_dirs = [str(r / EMBEDDED_TOOL_DIR_NAME) for r in self._embedded_resource_roots() if (r / EMBEDDED_TOOL_DIR_NAME).is_dir()]
        env["PATH"] = os.pathsep.join([*tool_dirs, *COMMON_TOOL_DIRS, env.get("PATH", "")])
        tessdata_dir = self._bundled_tessdata_dir()
        if tessdata_dir:
            env["TESSDATA_PREFIX"] = str(tessdata_dir)
        return env

    def _find_tool(self, tool_name: str) -> str | None:
        bundled = self._bundled_tool_path(tool_name)
        if bundled:
            return bundled
        path = shutil.which(tool_name)
        if path:
            return path
        for folder in COMMON_TOOL_DIRS:
            candidate = Path(folder) / tool_name
            if candidate.exists() and os.access(candidate, os.X_OK):
                return str(candidate)
        return None

    def _detect_ocr_engine(self) -> dict | None:
        if sys.platform == "darwin":
            vision = self._find_tool("acan-vision-ocr")
            if vision:
                return {"kind": "vision", "name": "macOS Vision（内置）", "path": vision}
        try:
            import paddleocr  # noqa: F401
            return {"kind": "paddle", "name": "PaddleOCR", "path": ""}
        except Exception:
            pass
        tesseract = self._find_tool("tesseract")
        if tesseract:
            try:
                import PIL  # noqa: F401
                import pytesseract  # noqa: F401
                return {"kind": "tesseract", "name": "Tesseract", "path": tesseract}
            except Exception:
                pass
        return None

    @classmethod
    def _detect_transcript_engine(cls) -> dict | None:
        if cls._faster_whisper_available():
            bundled = cls._bundled_whisper_model_dir()
            return {"kind": "faster-whisper", "name": "faster-whisper（内置模型）" if bundled else "faster-whisper"}
        cli = shutil.which("whisper")
        if cli:
            return {"kind": "whisper-cli", "name": "Whisper", "path": cli}
        return None

    @classmethod
    def _faster_whisper_available(cls) -> bool:
        cached = cls._module_probe_cache.get("faster_whisper")
        if cached is not None:
            return cached
        try:
            import faster_whisper  # noqa: F401
            cls._module_probe_cache["faster_whisper"] = True
            return True
        except Exception:
            cls._module_probe_cache["faster_whisper"] = False
            return False

    @staticmethod
    def _browser_available(browser_label: str) -> bool:
        candidates = {
            "自动": ["/Applications/Google Chrome.app"],
            "Chrome": ["/Applications/Google Chrome.app"],
            "Safari": ["/Applications/Safari.app", "/System/Applications/Safari.app"],
            "Edge": ["/Applications/Microsoft Edge.app"],
            "Firefox": ["/Applications/Firefox.app"],
        }
        return any(Path(path).exists() for path in candidates.get(browser_label, []))

    def recheck_env(self) -> dict:
        threading.Thread(target=self._recheck_env_worker, daemon=True).start()
        return {"ok": True}

    def _recheck_env_worker(self) -> None:
        items: list[dict] = []
        self._log(f"LumaBox 版本：{__version__}")

        def add(ok: bool, label: str) -> None:
            items.append({"ok": ok, "label": label})
            self._log(f"环境检查：{'✓' if ok else '⚠'} {label}")

        add(bool(self._find_tool("yt-dlp")), "yt-dlp 下载器")
        add(bool(self._find_tool("deno")), "Deno (YouTube JS)")
        add(bool(self._find_tool("ffmpeg")), "FFmpeg 转码")
        add(bool(self._find_tool("ffprobe")), "FFprobe 媒体探测")
        ocr = self._detect_ocr_engine()
        add(bool(ocr), f"OCR：{ocr['name']}" if ocr else "OCR 未安装")
        tr = self._detect_transcript_engine()
        add(bool(tr), f"语音：{tr['name']}" if tr else "Whisper 未安装")

        try:
            ca_count = create_https_context().cert_store_stats()["x509_ca"]
            add(ca_count > 0, f"HTTPS 证书 ({ca_count})")
        except Exception:
            add(False, "HTTPS 证书异常")

        cookie_source = self.settings.get("cookie_source", "不使用")
        browser_label = self.settings.get("browser", "自动")
        if cookie_source == "Cookies.txt":
            cpath = self.settings.get("cookies_txt", "").strip()
            ok = bool(cpath and Path(cpath).expanduser().is_file())
            add(ok, "Cookies.txt 可读取" if ok else "Cookies.txt 未找到")
        elif cookie_source == "浏览器" and self.settings.get("use_browser_cookie", False):
            display = "Chrome" if browser_label == "自动" else browser_label
            if not self._browser_available(browser_label):
                add(False, f"{display} 未安装")
            else:
                status, _ = browser_cookie_access_status(BROWSER_CHOICES.get(browser_label, "chrome"))
                add(status == "readable", f"{display} Cookie" + (" 可读取" if status == "readable" else " 无权限"))
        else:
            add(True, "Cookie 未启用（可选）")

        with self._lock:
            self._env_checks = items

    def check_cookie_status(self) -> dict:
        cookie_source = self.settings.get("cookie_source", "不使用")
        if cookie_source == "不使用":
            msg = "Cookie 当前未启用。下载公开视频不需要 Cookie；如需登录下载请到设置中开启。"
        elif cookie_source == "Cookies.txt":
            cpath = self.settings.get("cookies_txt", "").strip()
            ok = bool(cpath and Path(cpath).expanduser().is_file())
            msg = f"Cookies.txt 可读取：{cpath}" if ok else "Cookies.txt 文件不存在，请在设置中重新导入。"
        else:
            browser_label = self.settings.get("browser", "自动")
            display = "Chrome" if browser_label == "自动" else browser_label
            status, _ = browser_cookie_access_status(BROWSER_CHOICES.get(browser_label, "chrome"))
            if status == "readable":
                msg = f"{display} Cookie 数据库可读取。"
            elif status == "permission_denied":
                msg = f"macOS 阻止读取 {display} Cookie。建议在设置中改用 Cookies.txt，或在系统设置授予完全磁盘访问权限。"
            else:
                msg = f"未找到 {display} Cookie 数据库。"
        self._log(msg)
        return {"ok": True, "message": msg}

    # ------------------------------------------------------------------
    # Task execution & cancellation
    # ------------------------------------------------------------------
    def _set_active_process(self, process) -> None:
        with self._process_lock:
            self._active_process = process

    def cancel_task(self) -> dict:
        if not (self.worker_thread and self.worker_thread.is_alive()):
            return {"ok": False}
        self._cancel_event.set()
        self._set_working(True, "正在停止任务...")
        self._log("正在停止当前任务，请稍候...")
        with self._process_lock:
            proc = self._active_process
        terminate_process(proc)
        return {"ok": True}

    def _run_cmd(self, command: list[str], *, duration_seconds: float = 0.0, progress_label: str = "任务进度", progress_range=(0.0, 100.0)):
        start_pct, end_pct = progress_range

        def on_progress(progress):
            raw = max(0.0, min(100.0, float(progress.get("percent", 0.0))))
            scaled = start_pct + (end_pct - start_pct) * (raw / 100.0)
            payload = dict(progress)
            payload["percent"] = scaled
            payload["label"] = progress_label
            self._apply_progress(payload)

        return run_streaming_command(
            command,
            env=self._command_environment(),
            on_log=self._log,
            on_progress=on_progress,
            cancel_event=self._cancel_event,
            on_process_change=self._set_active_process,
            duration_seconds=duration_seconds,
        )

    def _finish_cancelled(self) -> None:
        self._log("任务已手动停止。")
        self._set_progress(0.0, "任务进度：已停止")
        self._set_working(False, "已停止", "error")

    # ------------------------------------------------------------------
    # Online video workflow
    # ------------------------------------------------------------------
    def _detect_platform(self, url: str) -> dict:
        checks = [
            DOWNLOAD_PLATFORMS["douyin"],
            DOWNLOAD_PLATFORMS["youtube"],
            DOWNLOAD_PLATFORMS["bilibili"],
            DOWNLOAD_PLATFORMS["xiaohongshu"],
            DOWNLOAD_PLATFORMS["weibo"],
            DOWNLOAD_PLATFORMS["mangotv"],
        ]
        return detect_platform(url, checks, UNKNOWN_PLATFORM)

    def _cookie_args(self) -> list[str]:
        source = self.settings.get("cookie_source", "不使用")
        cpath = self.settings.get("cookies_txt", "").strip()
        if source == "Cookies.txt" and cpath and Path(cpath).expanduser().is_file():
            return ["--cookies", str(Path(cpath).expanduser())]
        if source != "浏览器" or not self.settings.get("use_browser_cookie", False):
            return []
        browser = BROWSER_CHOICES.get(self.settings.get("browser", "自动"), "chrome")
        return ["--cookies-from-browser", browser]

    @staticmethod
    def _system_proxy_url() -> str:
        try:
            proxies = getproxies()
        except (OSError, ValueError):
            return ""
        for k in ("https", "http", "all"):
            val = (proxies.get(k) or "").strip()
            if val:
                return val
        return ""

    def _resolve_redirect_url(self, url: str, platform: dict) -> str:
        if platform["name"] == "微博":
            class NoRedirect(HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    return None
            try:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with create_https_opener(NoRedirect()).open(req, timeout=8):
                    pass
                return url
            except HTTPError as exc:
                loc = exc.headers.get("Location", "").lower()
                if any(k in loc for k in WEIBO_VISITOR_URL_KEYWORDS):
                    self._log("检测到微博跳转 visitor，继续使用原始链接。")
                return url
            except Exception:
                return url

        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with create_https_opener().open(req, timeout=8) as resp:
                return resp.geturl().strip() or url
        except Exception as exc:
            self._log(f"短链解析失败，使用原链接：{exc}")
            return url

    def start_online_task(self, raw_text: str, mode: str) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行，请稍等或点击停止任务。"}
        if gate := self._require_logged_in():
            return gate
        url = extract_first_url(raw_text)
        if not url:
            return {"ok": False, "error": "没有检测到有效的 http/https 视频链接。"}
        if gate := self._authorize_and_consume(mode or "在线任务"):
            return gate

        self._cancel_event.clear()
        self._set_working(True, "正在解析链接...")
        self._set_progress(0.0, "任务进度：正在解析链接")
        self.worker_thread = threading.Thread(
            target=self._online_workflow_worker,
            args=(raw_text.strip(), url, mode or "下载视频"),
            daemon=True,
        )
        self.worker_thread.start()
        return {"ok": True}

    def _online_workflow_worker(self, raw_text: str, url: str, mode: str) -> None:
        try:
            platform = self._detect_platform(url)
            short_hosts = ("v.douyin.com", "xhslink.com", "b23.tv", "m.weibo.cn", "youtu.be")
            should_resolve = platform["name"] in ("抖音", "小红书", "微博", "YouTube", "B站") or any(h in url.lower() for h in short_hosts)
            resolved_url = self._resolve_redirect_url(url, platform) if should_resolve else url
            if self._cancel_event.is_set():
                return self._finish_cancelled()

            orig_platform = platform
            platform = self._detect_platform(resolved_url)
            download_url = resolved_url
            if orig_platform["name"] == "芒果TV":
                platform = orig_platform
                download_url = url
            if orig_platform["name"] == "微博" and any(k in resolved_url.lower() for k in WEIBO_VISITOR_URL_KEYWORDS):
                platform = orig_platform
                download_url = url

            self._last_final_url = download_url
            self._last_platform_name = platform["name"]
            ctype = classify_content_type(download_url, platform["name"])
            self._log(f"识别平台：{platform['name']}｜类型：{CONTENT_TYPE_MESSAGES.get(ctype, '未知')}")
            self._log(f"目标链接：{download_url}")

            parsed = urlparse(download_url)
            if platform["name"] == "抖音" and "/jingxuan" in parsed.path and parse_qs(parsed.query).get("modal_id"):
                self._alert("提示", DOUYIN_JINGXUAN_ERROR_MESSAGE)
                self._set_working(False, "操作失败")
                return

            root = self._download_root()
            proot = root / platform["folder_name"]
            is_other = platform["name"] == "Other"
            dest_dir = proot if is_other else proot / VIDEO_DIR_NAME
            fixed_dir = proot if is_other else proot / FIXED_DIR_NAME
            sub_dir = proot if is_other else proot / SUBTITLE_DIR_NAME
            ocr_dir = proot if is_other else proot / OCR_DIR_NAME
            tr_dir = proot if is_other else proot / TRANSCRIPT_DIR_NAME
            note_dir = proot if is_other else proot / NOTE_DIR_NAME
            for d in (proot, dest_dir, fixed_dir, sub_dir, ocr_dir, tr_dir, note_dir):
                d.mkdir(parents=True, exist_ok=True)

            if ctype == "note" or mode == "图文提取模式":
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                note_path = note_dir / f"{platform['folder_name'].lower()}_note_{ts}.txt"
                note_path.write_text(f"{platform['name']}图文/笔记\n\n{raw_text}\n\n链接：{download_url}\n", encoding="utf-8")
                self._last_reveal_path = str(note_path)
                self._open_finder(note_path)
                self._log(f"图文链接已保存：{note_path}")
                self._set_progress(100.0, "任务进度：完成")
                self._set_working(False, "完成")
                return

            if ctype in ("live", "collection", "profile"):
                msg = f"当前内容类型是{CONTENT_TYPE_MESSAGES[ctype]}，暂不支持直接作为普通视频下载。"
                self._alert("提示", msg)
                self._set_working(False, "操作失败")
                return

            need_dl = mode in ("下载视频", "下载并修复", "画面文字 OCR", "音频转文字", "下载 + 修复 + 字幕 + OCR + 音频转文字")
            should_fix = mode in ("下载并修复", "下载 + 修复 + 字幕 + OCR + 音频转文字") or (platform["name"] == "YouTube" and mode == "下载视频")
            need_subs = mode in ("提取字幕", "下载 + 修复 + 字幕 + OCR + 音频转文字")
            need_ocr = mode in ("画面文字 OCR", "下载 + 修复 + 字幕 + OCR + 音频转文字")
            need_tr = mode in ("音频转文字", "下载 + 修复 + 字幕 + OCR + 音频转文字")

            tools = {}
            for t in ("yt-dlp", "deno", "ffmpeg", "ffprobe"):
                p = self._find_tool(t)
                if p:
                    tools[t] = p

            if "yt-dlp" not in tools:
                self._alert("缺少依赖", "未找到 yt-dlp，请先检查工具环境。")
                self._set_working(False, "操作失败")
                return
            if (should_fix or need_ocr or need_tr) and "ffmpeg" not in tools:
                self._alert("缺少依赖", "未找到 ffmpeg，无法进行转码/抽帧/提取音频。")
                self._set_working(False, "操作失败")
                return

            ocr_engine = self._detect_ocr_engine() if need_ocr else None
            if need_ocr and not ocr_engine:
                self._alert("缺少依赖", "未检测到 OCR 引擎。")
                self._set_working(False, "操作失败")
                return

            tr_engine = self._detect_transcript_engine() if need_tr else None
            if need_tr and not tr_engine:
                self._alert("缺少依赖", "未检测到语音识别引擎 Whisper / faster-whisper。")
                self._set_working(False, "操作失败")
                return

            engine = {"id": "ytdlp", "name": "Engine A：yt-dlp"}
            attempts = build_yt_dlp_download_attempts(
                platform,
                download_url,
                dest_dir,
                engine,
                cookie_args=self._cookie_args(),
                deno_path=tools.get("deno"),
                curl_path=self._find_tool("curl"),
                proxy_url=self._system_proxy_url(),
            )
            sub_attempts = build_subtitle_attempts(
                platform,
                download_url,
                sub_dir,
                cookie_args=self._cookie_args(),
                deno_path=tools.get("deno"),
            )

            def resolve_cmd(cmd):
                return [tools.get(cmd[0], cmd[0]), *cmd[1:]]

            resolved_attempts = [(name, resolve_cmd(cmd)) for name, cmd in attempts]
            resolved_subs = [(name, resolve_cmd(cmd)) for name, cmd in sub_attempts]
            with self._lock:
                copy_src = resolved_subs[-1][1] if mode == "提取字幕" else resolved_attempts[-1][1]
                self._last_command = " ".join(shlex.quote(x) for x in copy_src)

            self._set_working(True, f"正在执行：{mode}")
            started_at = datetime.now().timestamp()
            downloaded_path: Path | None = None
            fixed_path: Path | None = None
            ocr_path: Path | None = None
            transcript_paths: list[Path] = []
            sub_txts: list[Path] = []

            if need_dl:
                ok, out = self._run_attempts(resolved_attempts, platform["name"], mode, "下载")
                if not ok:
                    return
                downloaded_path = self._extract_downloaded_file(out, dest_dir) or self._latest_file_since(dest_dir, started_at)
                if not downloaded_path:
                    self._alert("提示", "下载结束但未找到生成的视频文件，请查看日志。")
                    self._set_working(False, "操作失败")
                    return

                expected_dur = self._extract_expected_duration(out)
                if expected_dur and "ffprobe" in tools:
                    _, _, actual_dur = self._probe_stream_details(downloaded_path, tools["ffprobe"])
                    if actual_dur > 0:
                        tolerance = max(15.0, expected_dur * 0.02)
                        if actual_dur + tolerance < expected_dur:
                            downloaded_path = self._mark_incomplete_download(downloaded_path, actual_dur)
                            exp_text = format_duration(expected_dur)
                            act_text = format_duration(actual_dur)
                            self._log(f"完整性校验失败：页面时长 {exp_text}，实际仅 {act_text}（已标记 INCOMPLETE）")
                            if platform["name"] == "芒果TV" and actual_dur <= 330 and expected_dur >= 600:
                                msg = (
                                    f"芒果TV只返回了 {act_text} 的试看流，完整视频应为 {exp_text}。\n\n"
                                    "该文件已保留并标记为不完整，程序已停止后续处理。\n"
                                    "请确认：1) Chrome 中已登录有该片播放权限的芒果TV账号，并在播放页刷新确认能完整播放；"
                                    "2) 重新导出最新 Cookies.txt 导入设置。\n"
                                    "如仍只有试看流，说明平台未向下载器提供完整流或受会员/版权保护，ACAN Studio 不能绕过权限。"
                                )
                            else:
                                msg = f"下载文件不完整：页面时长 {exp_text}，实际仅 {act_text}。\n\n文件已保留并标记为不完整，请检查网络或登录状态后重试。"
                            self._alert("下载不完整（试看流）", msg)
                            self._set_working(False, "操作失败")
                            return

                self._log(f"下载完成：{downloaded_path}")

            if should_fix and downloaded_path:
                self._log("正在生成剪映兼容 MP4...")
                fixed_path = self._transcode_edit_ready(downloaded_path, fixed_dir, tools["ffmpeg"], tools.get("ffprobe"))
                self._log(f"剪映兼容版已生成：{fixed_path}")

            if need_subs:
                self._log("正在提取字幕...")
                sub_start = datetime.now().timestamp()
                ok, _ = self._run_attempts(resolved_subs, platform["name"], mode, "字幕")
                if ok:
                    for srt in sorted(sub_dir.rglob("*.srt")):
                        if srt.stat().st_mtime >= sub_start - 1:
                            txt = srt.with_suffix(".txt")
                            txt.write_text(srt_to_plain_text(srt.read_text(encoding="utf-8", errors="ignore")), encoding="utf-8")
                            sub_txts.append(txt)
                            self._log(f"字幕已生成：{txt}")
                elif mode == "提取字幕":
                    return

            if need_ocr and downloaded_path:
                ocr_path = self._run_ocr(downloaded_path, ocr_dir, tools["ffmpeg"], ocr_engine)
                self._log(f"OCR 文本已生成：{ocr_path}")

            if need_tr and downloaded_path:
                transcript_paths = self._run_transcribe(downloaded_path, tr_dir, tools["ffmpeg"], tr_engine, tools.get("ffprobe"))

            reveal = (transcript_paths[0] if transcript_paths else None) or fixed_path or ocr_path or (sub_txts[0] if sub_txts else downloaded_path)
            if reveal:
                self._last_reveal_path = str(reveal)
                self._open_finder(reveal)
            self._set_progress(100.0, f"{mode}：已完成")
            self._set_working(False, "完成")
        except _CancelledError:
            self._finish_cancelled()
        except Exception as exc:
            self._log(f"任务失败：{exc}")
            self._alert("任务失败", str(exc))
            self._set_working(False, "操作失败")

    def _run_attempts(self, attempts, platform_name: str, mode: str, stage: str) -> tuple[bool, str]:
        outputs = []
        for idx, (name, cmd) in enumerate(attempts, start=1):
            if self._cancel_event.is_set():
                raise _CancelledError()
            self._log(name)
            res = self._run_cmd(cmd, progress_label="下载进度")
            if res.output:
                outputs.append(res.output)
            if res.cancelled or self._cancel_event.is_set():
                raise _CancelledError()
            if res.returncode == 0:
                return True, "\n".join(outputs)
            if idx < len(attempts):
                self._log(f"{name}失败，准备自动重试...")
        combined = "\n".join(outputs)
        suggestion = platform_stage_suggestion(platform_name, stage, combined)
        self._alert("任务失败", f"平台：{platform_name}\n阶段：{stage}\n\n建议：{suggestion}")
        self._set_working(False, "操作失败")
        return False, combined

    # ------------------------------------------------------------------
    # Local tools
    # ------------------------------------------------------------------
    def start_extract_mp3(self) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行。"}
        if gate := self._require_logged_in():
            return gate
        files = self._pick_video_files(allow_multiple=False)
        if not files:
            return {"ok": True}
        if gate := self._authorize_and_consume("提取 MP3"):
            return gate
        ffmpeg = self._find_tool("ffmpeg")
        if not ffmpeg:
            self._alert("缺少依赖", "未找到 ffmpeg。")
            return {"ok": False}

        input_path = Path(files[0])
        output_path = self._unique_path(self._download_root() / "Audio", input_path.stem, ".mp3")
        cmd = with_ffmpeg_progress_args([ffmpeg, "-y", "-i", str(input_path), "-vn", "-codec:a", "libmp3lame", "-q:a", "2", str(output_path)])
        self._launch_simple_ffmpeg("提取 MP3", cmd, input_path, output_path)
        return {"ok": True}

    def start_mp3_to_wav(self) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行。"}
        if gate := self._require_logged_in():
            return gate
        file_path = self._pick_mp3_file()
        if not file_path:
            return {"ok": True}
        if gate := self._authorize_and_consume("MP3 转 WAV"):
            return gate
        ffmpeg = self._find_tool("ffmpeg")
        if not ffmpeg:
            self._alert("缺少依赖", "未找到 ffmpeg。")
            return {"ok": False}

        input_path = Path(file_path)
        output_path = self._unique_path(self._download_root() / "Audio", input_path.stem, ".wav")
        cmd = with_ffmpeg_progress_args(build_mp3_to_wav_command(ffmpeg, input_path, output_path))
        self._launch_simple_ffmpeg("MP3 转 WAV", cmd, input_path, output_path)
        return {"ok": True}

    def _launch_simple_ffmpeg(self, label: str, cmd: list[str], input_path: Path, output_path: Path) -> None:
        self._cancel_event.clear()
        self._set_working(True, f"正在{label}")
        self._set_progress(0.0, f"{label}：准备开始")

        def worker():
            try:
                _, _, dur = self._probe_stream_details(input_path, self._find_tool("ffprobe"))
                res = self._run_cmd(cmd, duration_seconds=dur, progress_label=label)
                if res.cancelled or self._cancel_event.is_set():
                    return self._finish_cancelled()
                if res.returncode != 0:
                    raise RuntimeError(res.output[-600:] if res.output else "FFmpeg 执行失败")
                self._last_reveal_path = str(output_path)
                self._open_finder(output_path)
                self._log(f"{label}完成：{output_path}")
                self._set_progress(100.0, f"{label}：已完成")
                self._set_working(False, "完成")
            except Exception as exc:
                self._alert("失败", str(exc))
                self._set_working(False, "操作失败")

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def start_local_transcript(self) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行。"}
        if gate := self._require_logged_in():
            return gate
        files = self._pick_video_files(allow_multiple=False)
        if not files:
            return {"ok": True}
        if gate := self._authorize_and_consume("本地音频转文字"):
            return gate
        ffmpeg = self._find_tool("ffmpeg")
        tr_engine = self._detect_transcript_engine()
        if not ffmpeg or not tr_engine:
            self._alert("缺少依赖", "需要 ffmpeg 与 Whisper/faster-whisper 才能转文字。")
            return {"ok": False}

        video_path = Path(files[0])
        tr_dir = self._download_root() / "Other" / TRANSCRIPT_DIR_NAME
        tr_dir.mkdir(parents=True, exist_ok=True)
        self._cancel_event.clear()
        self._set_working(True, "正在音频转文字")
        self._set_progress(0.0, "音频转文字：准备开始")

        def worker():
            try:
                paths = self._run_transcribe(video_path, tr_dir, ffmpeg, tr_engine, self._find_tool("ffprobe"))
                self._last_reveal_path = str(paths[0])
                self._open_finder(paths[0])
                self._set_progress(100.0, "音频转文字：已完成")
                self._set_working(False, "完成")
            except _CancelledError:
                self._finish_cancelled()
            except Exception as exc:
                self._alert("音频转文字失败", str(exc))
                self._set_working(False, "操作失败")

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()
        return {"ok": True}

    def start_compress_video(self, target_mb: float) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行。"}
        if gate := self._require_logged_in():
            return gate
        files = self._pick_video_files(allow_multiple=True)
        if not files:
            return {"ok": True}
        if gate := self._authorize_and_consume("压缩视频"):
            return gate
        ffmpeg = self._find_tool("ffmpeg")
        ffprobe = self._find_tool("ffprobe")
        if not ffmpeg or not ffprobe:
            self._alert("缺少依赖", "需要 ffmpeg 和 ffprobe 才能压缩视频。")
            return {"ok": False}

        out_dir = self._download_root() / COMPRESSED_DIR_NAME
        out_dir.mkdir(parents=True, exist_ok=True)
        self._cancel_event.clear()
        self._set_working(True, "正在压缩视频")
        self._set_progress(0.0, "压缩视频：正在读取视频信息")

        def worker():
            try:
                total = len(files)
                last_out = None
                for i, fp in enumerate(files, start=1):
                    if self._cancel_event.is_set():
                        raise _CancelledError()
                    inp = Path(fp)
                    _, _, dur = self._probe_stream_details(inp, ffprobe)
                    if dur <= 0:
                        raise ValueError(f"无法读取视频时长：{inp.name}")
                    v_kbps, a_kbps = calculate_target_bitrates(target_mb, dur)
                    outp = self._unique_path(out_dir, f"{inp.stem}_compressed_{target_mb:g}MB", ".mp4")
                    last_out = outp
                    s_pct, m_pct, e_pct = (i - 1) / total * 100.0, (i - 0.5) / total * 100.0, i / total * 100.0
                    with tempfile.TemporaryDirectory(prefix="acan_pass_") as tdir:
                        p1, p2 = build_compress_pass_commands(
                            ffmpeg, inp, outp, v_kbps, a_kbps,
                            Path(tdir) / "pass", "/dev/null", include_progress=True,
                        )
                        self._log(f"[{i}/{total}] 压缩 {inp.name} → 目标 {target_mb:g}MB ({v_kbps}k)")
                        r1 = self._run_cmd(p1, duration_seconds=dur, progress_label=f"压缩第1遍 ({i}/{total})", progress_range=(s_pct, m_pct))
                        if r1.cancelled or self._cancel_event.is_set():
                            raise _CancelledError()
                        if r1.returncode != 0:
                            raise RuntimeError(r1.output[-500:])
                        r2 = self._run_cmd(p2, duration_seconds=dur, progress_label=f"压缩第2遍 ({i}/{total})", progress_range=(m_pct, e_pct))
                        if r2.cancelled or self._cancel_event.is_set():
                            raise _CancelledError()
                        if r2.returncode != 0:
                            raise RuntimeError(r2.output[-500:])
                    self._log(f"压缩完成：{outp} ({format_file_size(outp.stat().st_size)})")

                if last_out:
                    self._last_reveal_path = str(last_out)
                    self._open_finder(last_out)
                self._set_progress(100.0, "压缩视频：已完成")
                self._set_working(False, "完成")
            except _CancelledError:
                self._finish_cancelled()
            except Exception as exc:
                self._alert("压缩失败", str(exc))
                self._set_working(False, "操作失败")

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()
        return {"ok": True}

    def start_enhance_video(self, mode: str) -> dict:
        if self.worker_thread and self.worker_thread.is_alive():
            return {"ok": False, "error": "当前已有任务正在执行。"}
        if gate := self._require_logged_in():
            return gate
        files = self._pick_video_files(allow_multiple=True)
        if not files:
            return {"ok": True}
        if gate := self._authorize_and_consume(mode or "画质增强"):
            return gate
        ffmpeg = self._find_tool("ffmpeg")
        ffprobe = self._find_tool("ffprobe")
        if not ffmpeg:
            self._alert("缺少依赖", "未找到 ffmpeg。")
            return {"ok": False}

        out_dir = self._download_root() / ENHANCED_DIR_NAME
        out_dir.mkdir(parents=True, exist_ok=True)
        self._cancel_event.clear()
        self._set_working(True, f"正在{mode}")
        self._set_progress(0.0, f"{mode}：准备开始")

        def worker():
            try:
                use_hw = sys.platform == "darwin" and bool(self.settings.get("use_hardware_accel", True))
                total = len(files)
                last_out = None
                for i, fp in enumerate(files, start=1):
                    if self._cancel_event.is_set():
                        raise _CancelledError()
                    inp = Path(fp)
                    outp = self._unique_path(out_dir, f"{inp.stem}_enhanced_4k", ".mp4")
                    last_out = outp
                    _, _, dur = self._probe_stream_details(inp, ffprobe)
                    s_pct, e_pct = (i - 1) / total * 100.0, i / total * 100.0
                    self._log(f"[{i}/{total}] {mode}：{inp.name}")
                    cmd = build_enhance_ffmpeg_command(ffmpeg, inp, outp, mode, hardware_accel=use_hw, include_progress=True)
                    res = self._run_cmd(cmd, duration_seconds=dur, progress_label=f"{mode} ({i}/{total})", progress_range=(s_pct, e_pct))
                    if res.cancelled or self._cancel_event.is_set():
                        raise _CancelledError()
                    if res.returncode != 0 and use_hw:
                        self._log("VideoToolbox 失败，回退 CPU libx264 编码...")
                        cmd = build_enhance_ffmpeg_command(ffmpeg, inp, outp, mode, hardware_accel=False, include_progress=True)
                        res = self._run_cmd(cmd, duration_seconds=dur, progress_label=f"{mode} ({i}/{total})", progress_range=(s_pct, e_pct))
                        if res.cancelled or self._cancel_event.is_set():
                            raise _CancelledError()
                    if res.returncode != 0:
                        raise RuntimeError(res.output[-500:])
                    self._log(f"增强完成：{outp}")

                if last_out:
                    self._last_reveal_path = str(last_out)
                    self._open_finder(last_out)
                self._set_progress(100.0, f"{mode}：已完成")
                self._set_working(False, "完成")
            except _CancelledError:
                self._finish_cancelled()
            except Exception as exc:
                self._alert("画质增强失败", str(exc))
                self._set_working(False, "操作失败")

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Media processing helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _probe_stream_details(input_path: Path, ffprobe_path: str | None):
        if not ffprobe_path:
            return None, None, 0.0
        try:
            proc = subprocess.run(
                [ffprobe_path, "-v", "error", "-show_entries", "stream=codec_type,codec_name,pix_fmt:format=duration", "-of", "json", str(input_path)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
            )
            data = json.loads(proc.stdout or "{}")
            vs = next((s for s in data.get("streams") or [] if s.get("codec_type") == "video"), None)
            aus = next((s for s in data.get("streams") or [] if s.get("codec_type") == "audio"), None)
            dur = float(data.get("format", {}).get("duration") or 0.0)
            return vs, aus, dur
        except Exception:
            return None, None, 0.0

    def _transcode_edit_ready(self, input_path: Path, fixed_dir: Path, ffmpeg: str, ffprobe: str | None) -> Path:
        outp = self._unique_path(fixed_dir, f"{input_path.stem}_fixed", ".mp4")
        vs, aus, dur = self._probe_stream_details(input_path, ffprobe)
        if is_edit_ready_stream_info(vs, aus):
            self._log("原视频编码已兼容 H.264/AAC，执行快速无损重封装...")
            res = self._run_cmd(
                build_edit_ready_mp4_command(ffmpeg, input_path, outp, stream_copy=True, include_progress=True),
                duration_seconds=dur, progress_label="重封装进度",
            )
            if res.cancelled or self._cancel_event.is_set():
                raise _CancelledError()
            if res.returncode == 0:
                return outp
        use_hw = sys.platform == "darwin" and bool(self.settings.get("use_hardware_accel", True))
        if use_hw:
            res = self._run_cmd(
                build_edit_ready_mp4_command(ffmpeg, input_path, outp, hardware_accel=True, include_progress=True),
                duration_seconds=dur, progress_label="转码进度",
            )
            if res.cancelled or self._cancel_event.is_set():
                raise _CancelledError()
            if res.returncode == 0:
                return outp
        res = self._run_cmd(
            build_edit_ready_mp4_command(ffmpeg, input_path, outp, hardware_accel=False, include_progress=True),
            duration_seconds=dur, progress_label="转码进度",
        )
        if res.cancelled or self._cancel_event.is_set():
            raise _CancelledError()
        if res.returncode != 0:
            raise RuntimeError(res.output[-500:])
        return outp

    def _run_ocr(self, video_path: Path, ocr_dir: Path, ffmpeg: str, engine: dict) -> Path:
        from PIL import Image

        outp = ocr_dir / OCR_OUTPUT_NAME
        seen, lines = set(), []
        with tempfile.TemporaryDirectory(prefix="acan_ocr_") as tdir:
            res = self._run_cmd([ffmpeg, "-y", "-i", str(video_path), "-vf", "fps=1/2", str(Path(tdir) / "frame_%05d.png")], progress_label="OCR 抽帧")
            if res.cancelled or self._cancel_event.is_set():
                raise _CancelledError()
            frames = sorted(Path(tdir).glob("frame_*.png"))
            last_sig, skipped = None, 0
            for idx, frame in enumerate(frames, start=1):
                if self._cancel_event.is_set():
                    raise _CancelledError()
                self._set_progress(idx / len(frames) * 100.0 if frames else 100.0, f"OCR 进度 ({idx}/{len(frames)})")
                with Image.open(frame) as img:
                    sig = list(img.convert("L").resize((32, 32)).getdata())
                if last_sig and sum(abs(a - b) for a, b in zip(last_sig, sig)) / len(sig) < 1.5:
                    skipped += 1
                    continue
                last_sig = sig
                if engine["kind"] == "vision":
                    proc = subprocess.run([engine["path"], str(frame)], capture_output=True, text=True, timeout=90, env=self._command_environment())
                    text = proc.stdout if proc.returncode == 0 else ""
                elif engine["kind"] == "tesseract":
                    import pytesseract
                    pytesseract.pytesseract.tesseract_cmd = engine["path"]
                    text = pytesseract.image_to_string(Image.open(frame), lang="chi_sim+eng")
                else:
                    text = ""
                for line in text.splitlines():
                    cleaned = re.sub(r"\s+", " ", line).strip()
                    if cleaned and cleaned.lower() not in seen:
                        seen.add(cleaned.lower())
                        lines.append(cleaned)
            self._log(f"OCR 识别完成：共 {len(frames)} 帧，跳过 {skipped} 帧相似画面")
        if not lines:
            lines.append("未识别到明显的画面文字。")
        outp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return outp

    def _run_transcribe(self, video_path: Path, tr_dir: Path, ffmpeg: str, engine: dict, ffprobe: str | None) -> list[Path]:
        txt_path = self._unique_path(tr_dir, f"{video_path.stem}_transcript", ".txt")
        srt_path = txt_path.with_suffix(".srt")
        _, _, dur = self._probe_stream_details(video_path, ffprobe)
        with tempfile.TemporaryDirectory(prefix="acan_tr_") as tdir:
            wav = Path(tdir) / f"{video_path.stem}.wav"
            cmd = with_ffmpeg_progress_args([ffmpeg, "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", str(wav)])
            res = self._run_cmd(cmd, duration_seconds=dur, progress_label="提取音频", progress_range=(0.0, 20.0))
            if res.cancelled or self._cancel_event.is_set():
                raise _CancelledError()
            if res.returncode != 0:
                raise RuntimeError("音频提取失败")

            self._set_progress(25.0, "语音识别：正在加载模型")
            segments = []
            if engine["kind"] == "faster-whisper":
                from faster_whisper import WhisperModel
                if not hasattr(DesktopAPI, "_fw_model"):
                    bundled = self._bundled_whisper_model_dir()
                    DesktopAPI._fw_model = WhisperModel(str(bundled) if bundled else "base", device="cpu", compute_type="int8")
                segs, info = DesktopAPI._fw_model.transcribe(str(wav), language=None, initial_prompt="以下音频可能包含中文采访、口播或普通话内容。")
                total_d = dur or getattr(info, "duration", 0.0) or 0.0
                for seg in segs:
                    if self._cancel_event.is_set():
                        raise _CancelledError()
                    segments.append({"start": seg.start, "end": seg.end, "text": seg.text})
                    if total_d > 0:
                        self._set_progress(25.0 + 75.0 * min(1.0, float(seg.end) / float(total_d)), "语音识别中...")
            else:
                with tempfile.TemporaryDirectory(prefix="acan_wcli_") as wdir:
                    r = self._run_cmd([engine["path"], str(wav), "--model", "base", "--output_dir", wdir, "--output_format", "srt"], progress_label="Whisper CLI")
                    if r.cancelled or self._cancel_event.is_set():
                        raise _CancelledError()
                    srts = list(Path(wdir).glob("*.srt"))
                    if srts:
                        segments = segments_from_srt(srts[0].read_text(encoding="utf-8", errors="ignore"))

        plain = "\n".join(s["text"].strip() for s in segments if s["text"].strip()) or "未识别到清晰语音内容。"
        txt_path.write_text(plain + "\n", encoding="utf-8")
        srt_path.write_text(segments_to_srt(segments), encoding="utf-8")
        self._log(f"转文字输出：{txt_path}")
        return [txt_path, srt_path]

    @staticmethod
    def _extract_expected_duration(output: str) -> float | None:
        matches = list(YTDLP_EXPECTED_DURATION_PATTERN.finditer(output or ""))
        if not matches:
            return None
        try:
            dur = float(matches[-1].group("duration"))
        except (TypeError, ValueError):
            return None
        return dur if dur > 0 else None

    @staticmethod
    def _mark_incomplete_download(video_path: Path, actual_duration: float) -> Path:
        if re.search(r"_INCOMPLETE_\d+s(?:_\d+)?$", video_path.stem):
            return video_path
        seconds = max(0, int(round(actual_duration)))
        cand = video_path.with_name(f"{video_path.stem}_INCOMPLETE_{seconds}s{video_path.suffix}")
        idx = 2
        while cand.exists():
            cand = video_path.with_name(f"{video_path.stem}_INCOMPLETE_{seconds}s_{idx}{video_path.suffix}")
            idx += 1
        try:
            return video_path.rename(cand)
        except OSError:
            return video_path

    @staticmethod
    def _extract_downloaded_file(output: str, dest_dir: Path) -> Path | None:
        matches = list(YTDLP_DOWNLOADED_FILE_PATTERN.finditer(output or ""))
        if not matches:
            return None
        cand = Path(matches[-1].group("path").strip()).expanduser()
        try:
            cand = cand.resolve()
            dest = dest_dir.resolve()
        except OSError:
            return None
        if cand.is_relative_to(dest) and cand.is_file() and cand.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
            return cand
        return None

    @staticmethod
    def _latest_file_since(folder: Path, started_at: float) -> Path | None:
        cands = []
        for p in folder.rglob("*"):
            if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
                try:
                    mt = p.stat().st_mtime
                    if mt >= started_at - 3:
                        cands.append((mt, p))
                except OSError:
                    pass
        cands.sort(reverse=True)
        return cands[0][1] if cands else None

    @staticmethod
    def _unique_path(directory: Path, stem: str, suffix: str) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        safe = stem.strip() or "output"
        cand = directory / f"{safe}{suffix}"
        idx = 2
        while cand.exists():
            cand = directory / f"{safe}_{idx}{suffix}"
            idx += 1
        return cand

    def _open_finder(self, path: Path) -> None:
        try:
            if sys.platform == "darwin":
                if path.is_file():
                    subprocess.run(["open", "-R", str(path)], check=False)
                else:
                    subprocess.run(["open", str(path)], check=False)
            elif sys.platform == "win32":
                if path.is_file():
                    subprocess.run(["explorer", f"/select,{path}"], check=False)
                else:
                    os.startfile(str(path))  # type: ignore[attr-defined]
            else:
                target = path.parent if path.is_file() else path
                subprocess.run(["xdg-open", str(target)], check=False)
        except Exception as exc:
            self._log(f"打开文件管理器失败：{exc}")


def launch_desktop_app() -> None:
    """Launch the pywebview modern desktop window."""
    import webview

    api = DesktopAPI()
    ui_entry = str(_desktop_ui_dir() / "index.html")
    window = webview.create_window(
        "光匣 · LumaBox",
        url=ui_entry,
        js_api=api,
        width=1040,
        height=700,
        min_size=(860, 620),
        background_color="#0b0c15",
        text_select=True,
    )
    api.attach_window(window)
    webview.start(debug=False)
