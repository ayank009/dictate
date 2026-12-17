"""Entry point — `python -m app` or the packaged dictate.exe."""

from __future__ import annotations

import argparse
import ctypes
import logging
import sys
import time
import urllib.request

from .paths import log_path

# Held for the whole process lifetime — Windows releases it on exit.
_MUTEX = None


def _acquire_single_instance() -> bool:
    """Named mutex, not a port probe: port probing races when several launchers
    (OpenCode loads a plugin several times, user double-clicks) start at once."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\dictate-single-instance-v1")
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _MUTEX = handle
        return True
    except Exception:
        return True


def _running_instance() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8767/state", timeout=0.6) as r:
            return r.status == 200
    except Exception:
        return False


def _ask_show() -> None:
    try:
        urllib.request.urlopen("http://127.0.0.1:8767/show", timeout=1.5).read()
    except Exception:
        pass


def _setup_logging() -> None:
    try:
        handlers = [logging.FileHandler(log_path(), encoding="utf-8")]
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)-7s %(name)s  %(message)s",
            datefmt="%H:%M:%S",
            handlers=handlers,
        )
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dictate")
    ap.add_argument("--minimized", action="store_true", help="start hidden (pill/tray only)")
    ap.add_argument("--settings", action="store_true", help="open on the settings page")
    ap.add_argument("--quit", action="store_true", help="ask the running instance to quit")
    args = ap.parse_args(argv)

    if args.quit:
        try:
            urllib.request.urlopen("http://127.0.0.1:8767/quit", timeout=1.5).read()
        except Exception:
            pass
        return 0

    if not _acquire_single_instance():
        # Another dictate is already up (or still booting) — ask it to show.
        for _ in range(10):
            _ask_show()
            if _running_instance():
                break
            time.sleep(0.3)
        return 0

    _setup_logging()
    log = logging.getLogger("dictate")
    log.info("==== dictate boot ====")

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("dictate.app")
        except Exception:
            pass

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .app import Controller
    from .config import Config
    from .paths import resource
    from .theme import qss

    app = QApplication(sys.argv[:1])
    app.setApplicationName("dictate")
    icon_path = resource("assets/dictate.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(qss())

    cfg = Config.load()

    # Runtime only: a bare double-click always shows the window; --minimized
    # (plugin, Windows startup) hides it. Never written back into cfg, or the
    # saved "start minimized" setting would be clobbered on quit.
    ctl = Controller(cfg, app, minimized_override=args.minimized)
    ctl.start()
    if args.settings:
        ctl.show_settings()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
