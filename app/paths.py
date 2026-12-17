"""Paths — works both from source and from a PyInstaller one-file exe."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "dictate"


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
    p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource(rel: str) -> Path:
    """A file bundled next to the code, or unpacked by PyInstaller into _MEIPASS."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = Path(meipass) / rel
        if p.exists():
            return p
    return Path(__file__).resolve().parents[1] / rel


def config_path() -> Path:
    return data_dir() / "config.json"


def profile_dir() -> Path:
    p = data_dir() / "browser-profile"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_path() -> Path:
    return data_dir() / "dictate.log"


def web_profile_dir(engine: str) -> Path:
    """Persistent Chrome profile holding one website engine's login."""
    p = data_dir() / f"{engine}-profile"
    p.mkdir(parents=True, exist_ok=True)
    return p


def chatgpt_profile_dir() -> Path:
    """Persistent Chrome profile holding the one-time chatgpt.com login."""
    return web_profile_dir("chatgpt")


def startup_lnk() -> Path:
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "dictate.lnk"
