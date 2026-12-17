"""Launcher entry for PyInstaller — and a plain `python run.py`."""

from __future__ import annotations

import multiprocessing

from app.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
