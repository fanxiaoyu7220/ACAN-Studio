"""Settings persistence helpers shared across ACAN Studio."""

from __future__ import annotations

import json
from pathlib import Path


def default_settings(
    creator_dir: str | Path,
    *,
    settings_version: int = 2,
    is_macos: bool = True,
) -> dict:
    """Return default application settings."""

    return {
        "settings_version": settings_version,
        "download_dir": str(creator_dir),
        "browser": "自动",
        "use_browser_cookie": False,
        "cookie_source": "不使用",
        "cookies_txt": "",
        "use_hardware_accel": bool(is_macos),
        "auth_api_url": "",
        "install_wizard_dismissed": False,
    }


def load_settings(
    settings_path: str | Path,
    creator_dir: str | Path,
    *,
    settings_version: int = 2,
    is_macos: bool = True,
) -> dict:
    """Load persisted settings while safely migrating older versions."""

    defaults = default_settings(
        creator_dir,
        settings_version=settings_version,
        is_macos=is_macos,
    )
    path = Path(settings_path)
    try:
        if path.exists():
            with path.open("r", encoding="utf-8") as file:
                saved = json.load(file)
            defaults.update({key: value for key, value in saved.items() if key in defaults})
            try:
                saved_version = int(saved.get("settings_version", 1))
            except (TypeError, ValueError):
                saved_version = 1
            if saved_version < settings_version:
                defaults["use_browser_cookie"] = False
                defaults["cookie_source"] = "不使用"
    except Exception:
        pass
    return defaults


def save_settings(settings_path: str | Path, settings: dict) -> None:
    """Write settings atomically-enough to disk in UTF-8 JSON."""

    path = Path(settings_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(settings, file, ensure_ascii=False, indent=2)
