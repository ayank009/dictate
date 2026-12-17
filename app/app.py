"""Controller — wires speech host, typer, hotkeys, tray, pill and the window."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .config import Config, language_label, speech_code
from .inject import Typer
from .main_window import MainWindow
from .paths import resource, startup_lnk
from .speech import ControlServer, SpeechHost, find_browser
from .widgets import Pill, paint_mic

log = logging.getLogger("dictate")


def join(a: str, b: str) -> str:
    if not b:
        return a
    if not a:
        return b
    if a.endswith(" ") or b.startswith(" "):
        return a + b
    if b[0] in ",.!?;:%)]}":
        return a + b
    return a + " " + b


def _apply_noactivate(widget) -> None:
    """Win32 WS_EX_NOACTIVATE so clicking the pill never steals focus."""
    if os.name != "nt":
        return
    try:
        hwnd = int(widget.winId())
        user32 = ctypes.windll.user32
        gwl_exstyle = -20
        ws_ex_noactivate = 0x08000000
        ws_ex_toolwindow = 0x00000080
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        ex = get_long(hwnd, gwl_exstyle)
        set_long(hwnd, gwl_exstyle, ex | ws_ex_noactivate | ws_ex_toolwindow)
    except Exception:
        log.debug("noactivate failed", exc_info=True)


def _set_startup(enable: bool, minimized: bool = True) -> None:
    lnk = startup_lnk()
    try:
        if not enable:
            if lnk.exists():
                lnk.unlink()
            return
        if getattr(sys, "frozen", False):
            target = sys.executable
            arguments = "--minimized" if minimized else ""
            workdir = str(Path(sys.executable).parent)
        else:
            py = Path(sys.executable)
            pyw = py.with_name("pythonw.exe")
            target = str(pyw if pyw.exists() else py)
            arguments = ("-m app --minimized" if minimized else "-m app")
            workdir = str(Path(__file__).resolve().parents[1])
        lnk.parent.mkdir(parents=True, exist_ok=True)

        def q(s: str) -> str:
            return "'" + s.replace("'", "''") + "'"

        script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut({q(str(lnk))}); "
            f"$s.TargetPath = {q(target)}; "
            f"$s.Arguments = {q(arguments)}; "
            f"$s.WorkingDirectory = {q(workdir)}; "
            "$s.WindowStyle = 7; $s.Description = 'dictate'; $s.Save()"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, timeout=20, creationflags=flags,
        )
    except Exception:
        log.exception("startup shortcut change failed")


def _make_tray_icon() -> QIcon:
    # use the real app icon (assets/dictate.ico) so tray, taskbar, shortcut
    # and installer all show the same mark; paint a fallback if it's missing.
    for name in ("assets/dictate.ico", "assets/dictate.png"):
        p = resource(name)
        if p.exists():
            icon = QIcon(str(p))
            if not icon.isNull():
                return icon
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    grad = QRadialGradient(QPointF(32, 22), 58)
    grad.setColorAt(0.0, QColor("#f2a27c"))
    grad.setColorAt(1.0, QColor("#c85f3a"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    paint_mic(p, 32, 33, 34, QColor("#ffffff"))
    p.end()
    return QIcon(pm)


class HotkeyManager:
    def __init__(self):
        self._listener = None

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def apply(self, spec: str, callback) -> None:
        self.stop()
        if not spec:
            return
        from pynput import keyboard

        listener = keyboard.GlobalHotKeys({spec: callback})
        listener.daemon = True
        listener.start()
        self._listener = listener


class Controller(QObject):
    sig_ready = Signal(bool)
    sig_state = Signal(bool)
    sig_result = Signal(str, str)
    sig_error = Signal(str)
    sig_event = Signal(str)

    sig_toggle = Signal()
    sig_start = Signal()
    sig_stop = Signal()
    sig_show = Signal()
    sig_quit = Signal()

    def __init__(self, cfg: Config, app: QApplication, minimized_override: bool | None = None):
        super().__init__()
        self.cfg = cfg
        self.app = app
        self.minimized_override = minimized_override
        self.ready = False
        self.active = False
        self.done_text = ""
        self.sess = ""
        self.interim = ""
        self.typing_self = False
        self._quitting = False
        self._stats_dirty = False

        self.typer = Typer(cfg.chunk_chars, cfg.chunk_delay_ms)
        self.hotkeys = HotkeyManager()

        self.speech = SpeechHost(
            browser=find_browser(cfg.browser) or None,
            on_ready=self.sig_ready.emit,
            on_state=self.sig_state.emit,
            on_result=self.sig_result.emit,
            on_error=self.sig_error.emit,
            on_event=self.sig_event.emit,
        )

        self.win = MainWindow(self, cfg)
        self.pill = Pill(62)
        self.pill.clicked.connect(self.toggle)
        self.pill.rightClicked.connect(self._pill_menu)
        self.pill.moved.connect(self._save_pill_pos)

        self._tray: QSystemTrayIcon | None = None
        self._pill_menu_obj: QMenu | None = None
        self.ctrl: ControlServer | None = None

        self.sig_ready.connect(self._on_ready)
        self.sig_state.connect(self._on_page_state)
        self.sig_result.connect(self._on_result)
        self.sig_error.connect(self._on_error)
        self.sig_event.connect(self._on_event)
        self.sig_toggle.connect(self.toggle)
        self.sig_start.connect(self.start_listening)
        self.sig_stop.connect(self.stop_listening)
        self.sig_show.connect(self.show_window)
        self.sig_quit.connect(self.quit)

    # ------------------------------------------------------------------ boot
    def start(self) -> None:
        self.speech.start()

        try:
            self.ctrl = ControlServer(
                get_state=self.control_state,
                on_toggle=lambda: self.sig_toggle.emit(),
                on_start=lambda: self.sig_start.emit(),
                on_stop=lambda: self.sig_stop.emit(),
                on_show=lambda: self.sig_show.emit(),
                on_quit=lambda: self.sig_quit.emit(),
            )
        except OSError:
            # Port taken by another instance — the mutex should prevent this,
            # but never let it take the whole app down.
            log.exception("control server bind failed (port %s busy)", 8767)

        if self.cfg.hotkey:
            try:
                self.hotkeys.apply(self.cfg.hotkey, lambda: self.sig_toggle.emit())
            except Exception:
                log.exception("bad saved hotkey %r", self.cfg.hotkey)
                self.cfg.hotkey = ""
                self.cfg.save()
                self.win.keybind.set_spec("")
                self.win.flash("saved shortcut was invalid — cleared", 3000)

        self._setup_tray()
        self._setup_pill()

        hide = self.cfg.start_minimized if self.minimized_override is None else self.minimized_override
        if hide:
            self.win.hide()
        else:
            self.win.show()

    def _setup_pill(self) -> None:
        if not self.cfg.pill_enabled:
            return
        screen = QApplication.primaryScreen().availableGeometry()
        x = self.cfg.pill_x if self.cfg.pill_x >= 0 else screen.right() - 62 - 26
        y = self.cfg.pill_y if self.cfg.pill_y >= 0 else screen.center().y() - 31
        self.pill.move(x, y)
        self.pill.show()
        QTimer.singleShot(40, lambda: _apply_noactivate(self.pill))

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(_make_tray_icon(), self)
        tray.setToolTip("dictate — voice typing")

        menu = QMenu()
        a_open = menu.addAction("Open dictate")
        a_toggle = menu.addAction("Start / stop listening")
        a_settings = menu.addAction("Settings")
        menu.addSeparator()
        a_quit = menu.addAction("Quit")
        a_open.triggered.connect(self.show_window)
        a_toggle.triggered.connect(lambda: self.sig_toggle.emit())
        a_settings.triggered.connect(self.show_settings)
        a_quit.triggered.connect(self.quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        tray.show()
        self._tray = tray

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _pill_menu(self, pos: QPoint) -> None:
        if self._pill_menu_obj is None:
            m = QMenu()
            a_open = m.addAction("Open dictate")
            a_settings = m.addAction("Settings")
            a_toggle = m.addAction("Start / stop listening")
            m.addSeparator()
            a_quit = m.addAction("Quit")
            a_open.triggered.connect(self.show_window)
            a_settings.triggered.connect(self.show_settings)
            a_toggle.triggered.connect(lambda: self.sig_toggle.emit())
            a_quit.triggered.connect(self.quit)
            self._pill_menu_obj = m
        self._pill_menu_obj.popup(pos)

    def _save_pill_pos(self) -> None:
        self.cfg.pill_x = self.pill.x()
        self.cfg.pill_y = self.pill.y()
        self.cfg.save()

    # ----------------------------------------------------------- control api
    def control_state(self) -> dict:
        return {
            "listening": self.active,
            "ready": self.ready,
            "language": self.cfg.language,
            "speech_lang": speech_code(self.cfg.language),
            "language_label": language_label(self.cfg.language),
            "chars": self.cfg.stats_chars,
        }

    # ---------------------------------------------------------- window/state
    def show_window(self) -> None:
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()

    def show_settings(self) -> None:
        self.show_window()
        self.win.stack.setCurrentIndex(1)

    def _foreground_is_mine(self) -> bool:
        try:
            if os.name != "nt":
                return False
            fg = ctypes.windll.user32.GetForegroundWindow()
            mine = set()
            if self.win.isVisible():
                mine.add(int(self.win.winId()))
            if self.pill.isVisible():
                mine.add(int(self.pill.winId()))
            return fg in mine
        except Exception:
            return True

    # --------------------------------------------------------------- actions
    def toggle(self) -> None:
        if self.active:
            self.stop_listening()
        else:
            self.start_listening()

    def start_listening(self) -> None:
        if self.active:
            return
        code = speech_code(self.cfg.language)
        log.info("start listening lang=%s (%s -> %s)", self.cfg.language, language_label(self.cfg.language), code)
        self.active = True
        self.sess = ""
        self.interim = ""
        self.typer = Typer(self.cfg.chunk_chars, self.cfg.chunk_delay_ms)
        self.typing_self = self._foreground_is_mine()
        self.speech.start_listening(code)
        self.win.set_listening(True)
        self.pill.set_listening(True)

    def stop_listening(self) -> None:
        if not self.active:
            return
        log.info("stop listening chars=%d", len(self.sess))
        self.active = False
        self.interim = ""
        self.speech.stop_listening()
        if not self.typing_self:
            self.typer.commit(self.sess, force=True)
        if self._stats_dirty:
            self._stats_dirty = False
            self.cfg.save()
        self.win.set_listening(False)
        self.pill.set_listening(False)
        self._push_text()

    def set_language(self, key: str) -> None:
        self.cfg.language = key
        self.cfg.save()
        code = speech_code(key)
        self.speech.set_language(code)
        self.win.set_language_checked(key)
        log.info("language -> %s (%s -> %s)", key, language_label(key), code)

    def set_hotkey(self, spec: str) -> bool:
        old = self.cfg.hotkey
        try:
            self.hotkeys.apply(spec, lambda: self.sig_toggle.emit())
        except Exception as e:
            log.warning("hotkey %r rejected: %s", spec, e)
            try:
                self.hotkeys.apply(old, lambda: self.sig_toggle.emit())
            except Exception:
                pass
            return False
        self.cfg.hotkey = spec
        self.cfg.save()
        log.info("hotkey -> %r", spec)
        return True

    def set_option(self, key: str, val) -> None:
        if not hasattr(self.cfg, key):
            return
        setattr(self.cfg, key, val)
        self.cfg.save()
        log.info("option %s=%r", key, val)
        if key == "pill_enabled":
            if val:
                self.pill.show()
                QTimer.singleShot(40, lambda: _apply_noactivate(self.pill))
            else:
                self.pill.hide()
        elif key == "start_with_windows":
            _set_startup(bool(val), self.cfg.start_minimized)
        elif key == "start_minimized" and self.cfg.start_with_windows:
            _set_startup(True, bool(val))

    def clear_text(self) -> None:
        self.done_text = ""
        self.interim = ""
        self._push_text()

    def full_text(self) -> str:
        return self.done_text

    # ----------------------------------------------------- speech callbacks
    def _on_ready(self, has_sr: bool) -> None:
        self.ready = bool(has_sr)
        self.win.set_ready(self.ready)
        if not has_sr:
            self.win.flash("Web Speech not available — update Chrome", 5000)

    def _on_page_state(self, listening: bool) -> None:
        if not listening and self.active:
            log.info("page stopped while active -> stop")
            self.stop_listening()

    def _on_result(self, final: str, interim: str) -> None:
        final = (final or "").strip()
        interim = (interim or "").strip()
        if final:
            self.sess = join(self.sess, final)
            self.done_text = join(self.done_text, final)
            self.cfg.stats_chars += len(final)
            self._stats_dirty = True
            if not self.typing_self:
                self.typer.commit(self.sess)
        self.interim = interim if self.active else ""
        if self.active and self.cfg.type_live and interim and not self.typing_self:
            target = join(self.sess, interim) if self.sess else interim
            self.typer.commit(target)
        self._push_text()

    def _on_error(self, err: str) -> None:
        err = str(err)
        if err in ("no-speech", "aborted"):
            return
        log.warning("speech error: %s", err)
        if err in ("not-allowed", "service-not-allowed"):
            self.win.flash("microphone blocked — allow it in the speech window", 5000)
            if self.active:
                self.stop_listening()
        elif err == "network":
            self.win.flash("speech service unreachable — check internet", 4000)
        else:
            self.win.flash(err[:80], 3000)

    def _on_event(self, name: str) -> None:
        if not self.active:
            return
        if name == "speech":
            self.win.set_status("hearing you…", True)
        elif name == "silence":
            self.win.set_status("listening — speak, I'll keep up", True)

    def _push_text(self) -> None:
        self.win.set_text(self.done_text, self.interim if self.active else "")

    # ------------------------------------------------------------------ quit
    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        log.info("quit")
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.speech.shutdown()
        except Exception:
            pass
        try:
            if self.ctrl is not None:
                self.ctrl.stop()
        except Exception:
            pass
        try:
            self.cfg.save()
        except Exception:
            pass
        if self._tray is not None:
            self._tray.hide()
        self.pill.hide()
        self.win.hide()
        QApplication.instance().quit()
