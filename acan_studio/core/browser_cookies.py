"""Browser cookie database discovery and macOS permission checks."""

from __future__ import annotations

from pathlib import Path


def browser_cookie_candidates(browser: str, home: str | Path | None = None) -> list[Path]:
    """Return likely cookie database locations without reading cookie contents."""

    home_path = Path(home).expanduser() if home is not None else Path.home()
    browser = (browser or "").lower()

    if browser == "chrome":
        root = home_path / "Library/Application Support/Google/Chrome"
        profiles = ["Default", *(f"Profile {index}" for index in range(1, 10))]
        return [
            root / profile / relative
            for profile in profiles
            for relative in ("Cookies", "Network/Cookies")
        ]

    if browser == "edge":
        root = home_path / "Library/Application Support/Microsoft Edge"
        profiles = ["Default", *(f"Profile {index}" for index in range(1, 10))]
        return [
            root / profile / relative
            for profile in profiles
            for relative in ("Cookies", "Network/Cookies")
        ]

    if browser == "firefox":
        profiles_root = home_path / "Library/Application Support/Firefox/Profiles"
        try:
            return sorted(profiles_root.glob("*/cookies.sqlite"))
        except PermissionError:
            return [profiles_root / "cookies.sqlite"]

    if browser == "safari":
        return [
            home_path / "Library/Cookies/Cookies.binarycookies",
            home_path / "Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies",
        ]

    return []


def browser_cookie_access_status(
    browser: str,
    home: str | Path | None = None,
) -> tuple[str, Path | None]:
    """Return ``readable``, ``permission_denied``, or ``missing`` and a path.

    ``Path.exists`` alone is insufficient on macOS because TCC can reveal that
    Chrome's database exists while denying its contents. Opening a few bytes is
    a non-mutating permission probe and does not inspect individual cookies.
    """

    permission_denied_path = None
    inaccessible_path = None
    for candidate in browser_cookie_candidates(browser, home):
        try:
            if not candidate.is_file():
                continue
            with candidate.open("rb") as cookie_file:
                cookie_file.read(16)
            return "readable", candidate
        except PermissionError:
            permission_denied_path = permission_denied_path or candidate
        except OSError:
            inaccessible_path = inaccessible_path or candidate

    if permission_denied_path is not None:
        return "permission_denied", permission_denied_path
    if inaccessible_path is not None:
        return "permission_denied", inaccessible_path
    return "missing", None
