"""Filesystem locations used by the app."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import APP_SLUG


def app_data_dir() -> Path:
    """Per-user directory holding settings, the mod library, caches and backups."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_SLUG


def default_minecraft_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / ".minecraft"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "minecraft"
    return Path.home() / ".minecraft"


def default_library_dir() -> Path:
    return app_data_dir() / "library"


def cache_dir() -> Path:
    return app_data_dir() / "cache"


def icon_cache_dir() -> Path:
    return cache_dir() / "icons"


def backups_dir() -> Path:
    return app_data_dir() / "backups"


def settings_file() -> Path:
    return app_data_dir() / "settings.json"


def ensure_dirs() -> None:
    for path in (app_data_dir(), cache_dir(), icon_cache_dir(), backups_dir()):
        path.mkdir(parents=True, exist_ok=True)


def resource_path(*parts: str) -> Path:
    """Locate a bundled asset, both when running from source and when frozen.

    PyInstaller unpacks bundled data into ``sys._MEIPASS`` at runtime.
    """
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root.joinpath(*parts)


def looks_like_minecraft_dir(path: Path) -> bool:
    """A directory is plausible if it has the bits a launcher always creates."""
    path = Path(path)
    if not path.is_dir():
        return False
    return any((path / name).exists() for name in ("versions", "launcher_profiles.json", "assets"))


def open_in_file_manager(path: Path) -> None:
    """Reveal a folder in the OS file manager. Never raises."""
    path = Path(path)
    try:
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606  - intentional shell open
        else:
            # Pass the path as an argv entry so spaces and quotes can't break it.
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, str(path)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
