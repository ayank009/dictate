"""Controller — wires speech host, typer, hotkeys, tray, pill and the window."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .config import (
    Config,
    ENGINES,
    ENGINE_KEYS,
    engine_meta,
    language_label,
    speech_code,
)
from .inject import Typer
from .main_window import MainWindow
from .paths import resource, startup_lnk
from .speech import ControlServer, SPEECH_WINDOW_TITLE, SpeechHost, find_browser
from .webdict import SITES, SiteWeb
from .widgets import FieldMic, Pill, paint_mic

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


class HoldTracker:
    """Push-to-talk state machine: fires on_down once every combo key is held,
    on_up the moment any combo key is let go. Keys are pynput canonical keys
    (the same form keyboard.HotKey.parse returns)."""

    def __init__(self, keys, on_down, on_up):
        self.keys = set(keys)
        self._down = on_down
        self._up = on_up
        self._pressed: set = set()
        self.active = False

    def press(self, key) -> None:
        self._pressed.add(key)
        if not self.active and self.keys <= self._pressed:
            self.active = True
            try:
                self._down()
            except Exception:
                log.exception("hold-hotkey start callback failed")

    def release(self, key) -> None:
        self._pressed.discard(key)
        if self.active and not (self.keys <= self._pressed):
            self.active = False
            try:
                self._up()
            except Exception:
                log.exception("hold-hotkey stop callback failed")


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

    def apply(self, spec: str, callback, hold: bool = False,
              on_hold_start=None, on_hold_stop=None) -> None:
        self.stop()
        if not spec:
            return
        from pynput import keyboard

        if not hold:
            listener = keyboard.GlobalHotKeys({spec: callback})
            listener.daemon = True
            listener.start()
            self._listener = listener
            return

        # push-to-talk: GlobalHotKeys cannot see key release, so listen to the
        # raw stream and track the combo keys ourselves.
        tracker = HoldTracker(
            keyboard.HotKey.parse(spec),
            on_hold_start or (lambda: None),
            on_hold_stop or (lambda: None),
        )

        def on_press(key, _listener=None):
            tracker.press(listener.canonical(key))

        def on_release(key, _listener=None):
            tracker.release(listener.canonical(key))

        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.daemon = True
        listener.start()
        self._listener = listener


class Controller(QObject):
    sig_ready = Signal(bool)
    sig_state = Signal(bool)
    sig_result = Signal(str, str)
    sig_error = Signal(str)
    sig_event = Signal(str)
    sig_web_text = Signal(str, str)       # (engine, appended chunk) from a website dictation engine
    sig_web_error = Signal(str, str)      # (engine, short operator-readable reason)
    sig_web_done = Signal(str)            # (engine) website dictation session finished
    sig_web_listening = Signal(str, bool)
    sig_site_status = Signal(str, str)    # (engine, ready | need_login | no_browser | offline | checking)

    sig_toggle = Signal()
    sig_start = Signal()
    sig_stop = Signal()
    sig_show = Signal()
    sig_quit = Signal()
    sig_hold_start = Signal()
    sig_hold_stop = Signal()
    sig_mics = Signal(object)
    sig_mouse_release = Signal(int, int)
    sig_key_press = Signal()
    sig_probe_result = Signal(int, int, int, int)   # token, x, y, editable (-1 own, 0 no, 1 yes)
    sig_fieldmic_click = Signal()
    sig_fieldmic_right = Signal()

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
        self._hold_started = False
        self._tray_notified = False
        self._stopping = False
        self._web_first = True
        self._site_probe_busy: set[str] = set()
        self._web_stop_id = 0
        self._close_on_done: set[str] = set()

        self.typer = Typer(cfg.chunk_chars, cfg.chunk_delay_ms)
        self.hotkeys = HotkeyManager()
        browser_path = find_browser(cfg.browser) or None
        # one hidden-Chrome driver per website engine; env overrides exist so
        # the test bench can point an engine at a local mock page + throwaway
        # profile without touching the operator's logins
        self.webs: dict[str, SiteWeb] = {}
        for key, scfg in SITES.items():
            env = scfg["env"]
            self.webs[key] = SiteWeb(
                site=key,
                browser=browser_path,
                url=os.environ.get(f"{env}_URL") or None,
                port=int(os.environ.get(f"{env}_PORT") or 0) or None,
                profile_dir=os.environ.get(f"{env}_PROFILE") or None,
                on_text=lambda chunk, k=key: self.sig_web_text.emit(k, chunk),
                on_error=lambda msg, k=key: self.sig_web_error.emit(k, msg),
                on_done=lambda k=key: self.sig_web_done.emit(k),
                on_listening=lambda on, k=key: self.sig_web_listening.emit(k, on),
            )

        self.speech = SpeechHost(
            browser=browser_path,
            on_ready=self.sig_ready.emit,
            on_state=self.sig_state.emit,
            on_result=self.sig_result.emit,
            on_error=self.sig_error.emit,
            on_event=self.sig_event.emit,
            on_mics=self.sig_mics.emit,
        )

        self.win = MainWindow(self, cfg)
        self.pill = Pill(62)
        self.pill.clicked.connect(self.toggle)
        self.pill.rightClicked.connect(self._pill_menu)
        self.pill.moved.connect(self._save_pill_pos)

        self.fieldmic = FieldMic()
        # clicks on the bubble are detected by the global mouse listener (the
        # bubble is WS_EX_NOACTIVATE + layered, so native hit-testing can skip
        # it); sig_fieldmic_click carries the toggle instead.
        self.fieldmic.closed.connect(self._on_fieldmic_closed)
        self._fm_rect: tuple | None = None
        self._fm_visible = False
        self._ignore_clicks_until = 0.0
        self._pending_click: tuple | None = None
        self._probe_token = 0
        self._field_probe = None
        self._field_listeners: list = []
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(180)
        self._click_timer.timeout.connect(self._on_field_click_timer)
        self._focus_target = 0
        self._focus_timer = QTimer(self)
        self._focus_timer.setInterval(150)
        self._focus_timer.timeout.connect(self._guard_focus)

        self._tray: QSystemTrayIcon | None = None
        self._pill_menu_obj: QMenu | None = None
        self.ctrl: ControlServer | None = None

        self.sig_ready.connect(self._on_ready)
        self.sig_state.connect(self._on_page_state)
        self.sig_result.connect(self._on_result)
        self.sig_error.connect(self._on_error)
        self.sig_event.connect(self._on_event)
        self.sig_web_text.connect(self._on_web_text)
        self.sig_web_error.connect(self._on_web_error)
        self.sig_web_done.connect(self._on_web_done)
        self.sig_web_listening.connect(self._on_web_listening)
        self.sig_site_status.connect(self.win.set_site_status)
        self.sig_toggle.connect(self.toggle)
        self.sig_start.connect(self.start_listening)
        self.sig_stop.connect(self.stop_listening)
        self.sig_show.connect(self.show_window)
        self.sig_quit.connect(self.quit)
        self.sig_hold_start.connect(self._on_hold_start)
        self.sig_hold_stop.connect(self._on_hold_stop)
        self.sig_mics.connect(self.win.set_mics)
        self.sig_mouse_release.connect(self._on_mouse_release)
        self.sig_key_press.connect(self._on_field_key)
        self.sig_probe_result.connect(self._on_probe_result)
        self.sig_fieldmic_click.connect(self._on_fieldmic_clicked)
        self.sig_fieldmic_right.connect(self.show_window)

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

        if self.cfg.hotkey and not self._apply_hotkey():
            log.warning("saved shortcut was invalid — cleared: %r", self.cfg.hotkey)
            self.cfg.hotkey = ""
            self.cfg.save()
            self.win.keybind.set_spec("")
            self.win.flash("saved shortcut was invalid — cleared", 3000)

        self._setup_tray()
        self._setup_pill()
        self._start_field_mic()
        try:
            # strip any leftover speech-host tab even if it was launched before us
            from .winutil import hide_chrome_windows_async
            hide_chrome_windows_async(0, title=SPEECH_WINDOW_TITLE, duration=8.0)
        except Exception:
            pass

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

    # ------------------------------------------------------------ field mic
    def _start_field_mic(self) -> None:
        if os.name != "nt" or not self.cfg.field_mic:
            return
        if self._field_listeners:
            return
        if self._field_probe is None:
            try:
                from .uia import EditProbe
                self._field_probe = EditProbe(
                    on_result=lambda tok, x, y, ed: self.sig_probe_result.emit(tok, x, y, ed)
                )
                self._field_probe.start()
            except Exception:
                self._field_probe = None
                log.exception("UIA probe unavailable")
        try:
            from pynput import keyboard, mouse
            ml = mouse.Listener(on_click=self._field_mouse_click)
            ml.daemon = True
            ml.start()
            kl = keyboard.Listener(on_press=self._field_key_press)
            kl.daemon = True
            kl.start()
            self._field_listeners = [ml, kl]
        except Exception:
            log.exception("field mic listeners failed")

    def _stop_field_mic(self) -> None:
        for listener in self._field_listeners:
            try:
                listener.stop()
            except Exception:
                pass
        self._field_listeners = []
        if self._field_probe is not None:
            self._field_probe.stop()
            self._field_probe = None
        self._click_timer.stop()
        self._pending_click = None
        self.fieldmic.hide()

    # listener threads
    def _field_mouse_click(self, x, y, button, pressed) -> None:
        if pressed:
            return
        name = getattr(button, "name", "")
        if name not in ("left", "right"):
            return
        r = self._fm_rect
        if r is not None and self._fm_visible:
            rx, ry, rw, rh = r
            if (rx - 4) <= x <= (rx + rw + 4) and (ry - 4) <= y <= (ry + rh + 4):
                if name == "left":
                    if time.monotonic() >= self._ignore_clicks_until:
                        self.sig_fieldmic_click.emit()
                else:
                    self.sig_fieldmic_right.emit()
                return
        if name != "left":
            return
        if time.monotonic() < self._ignore_clicks_until:
            return
        self.sig_mouse_release.emit(int(x), int(y))

    def _field_key_press(self, key) -> None:
        if self._fm_visible and not self.active:
            self.sig_key_press.emit()

    # Qt thread
    def _on_mouse_release(self, x: int, y: int) -> None:
        if not self.cfg.field_mic or self.active or self._stopping:
            return
        if time.monotonic() < self._ignore_clicks_until:
            return
        self._pending_click = (x, y)
        self._click_timer.start()

    def _on_field_click_timer(self) -> None:
        if self.active or self._stopping or self._pending_click is None:
            return
        if time.monotonic() < self._ignore_clicks_until:
            return
        x, y = self._pending_click
        self._pending_click = None
        if self._field_probe is None:
            return
        self._probe_token += 1
        self._field_probe.probe(self._probe_token, x, y)

    def _on_probe_result(self, token: int, x: int, y: int, editable: int) -> None:
        if token != self._probe_token:
            return
        if editable < 0:
            return
        if editable:
            if self.cfg.field_mic and not self.active and not self._stopping:
                self._show_fieldmic(x, y)
        elif not self.active and not self._stopping:
            self.fieldmic.hide()

    def _show_fieldmic(self, x: int, y: int) -> None:
        self.fieldmic.show_at(x, y, listening=self.active)
        g = self.fieldmic.frameGeometry()
        self._fm_rect = (g.x(), g.y(), g.width(), g.height())
        self._fm_visible = True
        QTimer.singleShot(20, lambda: _apply_noactivate(self.fieldmic))

    def _on_fieldmic_closed(self) -> None:
        self._fm_visible = False
        self._fm_rect = None

    def _on_field_key(self) -> None:
        if not self.active and not self._stopping:
            self.fieldmic.hide()

    def _on_fieldmic_clicked(self) -> None:
        self._ignore_clicks_until = time.monotonic() + 0.45
        log.info("fieldmic clicked active=%s stopping=%s", self.active, self._stopping)
        if self.active and not self._stopping:
            self.stop_listening()
        elif not self._stopping:
            self.start_listening()

    # ----------------------------------------------------------- control api
    def control_state(self) -> dict:
        meta = engine_meta(self.cfg.engine)
        return {
            "listening": self.active,
            "ready": self.ready,
            "engine": self.cfg.engine,
            "engine_name": meta["name"],
            "engine_badge": meta["badge"],
            "engine_rank": meta["rank"],
            "engines": [
                {
                    "key": e["key"],
                    "name": e["name"],
                    "badge": e["badge"],
                    "rank": e["rank"],
                    "needs_login": bool(e.get("needs_login")),
                }
                for e in ENGINES
            ],
            "language": self.cfg.language,
            "speech_lang": speech_code(self.cfg.language),
            "language_label": language_label(self.cfg.language),
            "vad": bool(self.cfg.vad_mode),
            "hotkey_hold": bool(self.cfg.hotkey_hold),
            "mic": self.cfg.mic_device,
            "chars": self.cfg.stats_chars,
        }

    # ---------------------------------------------------------- window/state
    def show_window(self) -> None:
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()

    def hide_window(self) -> None:
        """X button / close event: tuck the window away, keep dictate alive
        in the tray + pill. Quit lives in the tray / pill menu."""
        self.win.hide()
        if self._tray is not None and not self._tray_notified:
            self._tray_notified = True
            try:
                self._tray.showMessage(
                    "dictate",
                    "Still running in the tray — click the icon to reopen.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            except Exception:
                pass

    def show_settings(self) -> None:
        self.show_window()
        self.win.stack.setCurrentIndex(1)
        self.speech.request_mics()
        self.request_engine_status()

    def request_engine_status(self) -> None:
        """Probe the selected engine's login status (website engines only)."""
        if self.cfg.engine in self.webs:
            self.request_site_status(self.cfg.engine)

    def request_mics(self) -> None:
        self.speech.request_mics()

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
            if self.fieldmic.isVisible():
                mine.add(int(self.fieldmic.winId()))
            return fg in mine
        except Exception:
            return True

    # --------------------------------------------------------------- actions
    def toggle(self) -> None:
        if self._stopping:
            return
        if self.active:
            self.stop_listening()
        else:
            self.start_listening()

    def start_listening(self) -> None:
        if self.active or self._stopping:
            return
        code = speech_code(self.cfg.language)
        log.info(
            "start listening engine=%s lang=%s (%s -> %s) vad=%s mic=%r",
            self.cfg.engine, self.cfg.language, language_label(self.cfg.language), code,
            self.cfg.vad_mode, self.cfg.mic_device or "default",
        )
        self.active = True
        self.sess = ""
        self.interim = ""
        self._stopping = False
        self.typer = Typer(self.cfg.chunk_chars, self.cfg.chunk_delay_ms)
        self.typing_self = self._foreground_is_mine()
        self._arm_focus_guard()
        if self.cfg.engine in self.webs:
            # website dictation: this engine's hidden Chrome window is the mic —
            # the Web Speech speech page stays idle
            self._web_first = True
            self._web_stop_id += 1
            self.webs[self.cfg.engine].start()
            self.win.set_listening(True)
            self.pill.set_listening(True)
            self.fieldmic.set_listening(True)
            name = SITES[self.cfg.engine]["name"]
            self.win.set_status(f"{name} — opening dictation, speak in a moment…", True)
            return
        self.speech.start_listening(code, vad=self.cfg.vad_mode, mic=self.cfg.mic_device)
        self.win.set_listening(True)
        self.pill.set_listening(True)
        self.fieldmic.set_listening(True)

    def stop_listening(self) -> None:
        if not self.active or self._stopping:
            return
        log.info("stop listening chars=%d engine=%s", len(self.sess), self.cfg.engine)
        self._hold_started = False
        self.interim = ""
        if self.cfg.engine in self.webs:
            # the session thread flushes the tail, clicks the website mic off
            # and reports on_done; the timer is only a hung-browser safety net
            self._stopping = True
            self.win.set_listening(False)
            self.pill.set_listening(False)
            self.fieldmic.set_listening(False)
            self.webs[self.cfg.engine].stop()
            token = self._web_stop_id
            QTimer.singleShot(12000, lambda: self._web_stop_timeout(token))
            return
        self.speech.stop_listening()
        self.win.set_listening(False)
        self.pill.set_listening(False)
        self.fieldmic.set_listening(False)
        self._stopping = True
        self._finish_stop()

    def _web_stop_timeout(self, token: int) -> None:
        if token != self._web_stop_id or not self._stopping:
            return
        log.warning("website dictation stop timed out — finishing anyway")
        self._finish_stop()
        for eng in list(self._close_on_done):
            self._spawn_close_browser(eng)

    def _finish_stop(self) -> None:
        if not self._stopping:
            return
        try:
            self._guard_focus()
        except Exception:
            pass
        self._stopping = False
        self.active = False
        self.interim = ""
        if not self.typing_self:
            self.typer.commit(self.sess, force=True)
        self._stop_focus_guard()
        if self._stats_dirty:
            self._stats_dirty = False
            self.cfg.save()
        self.win.set_listening(False)
        self.pill.set_listening(False)
        self.fieldmic.set_listening(False)
        self.fieldmic.hide()
        self._push_text()

    # ------------------------------------------------------------ focus guard
    def _hidden_chrome_pids(self) -> list:
        roots = []
        try:
            sp = getattr(self.speech, "_proc", None)
            if sp is not None and sp.poll() is None:
                roots.append(int(sp.pid))
        except Exception:
            pass
        for web in getattr(self, "webs", {}).values():
            try:
                p = getattr(web, "_proc", None)
                if p is not None and p.poll() is None:
                    roots.append(int(p.pid))
            except Exception:
                pass
        return roots

    def _is_hidden_chrome_hwnd(self, hwnd: int) -> bool:
        if os.name != "nt" or not hwnd:
            return False
        try:
            from .winutil import is_descendant_pid, window_pid, window_title
            pid = window_pid(hwnd)
            if not pid or pid == os.getpid():
                return False
            roots = self._hidden_chrome_pids()
            if pid in roots:
                return True
            for root in roots:
                if is_descendant_pid(pid, root):
                    return True
            title = window_title(hwnd)
            if title == SPEECH_WINDOW_TITLE:
                return True
            for meta in SITES.values():
                if title == meta.get("name"):
                    return True
        except Exception:
            return False
        return False

    def _arm_focus_guard(self) -> None:
        self._stop_focus_guard()
        if os.name != "nt":
            return
        try:
            from .winutil import foreground_hwnd, window_pid
            fg = foreground_hwnd()
            if fg and window_pid(fg) != os.getpid() and not self._is_hidden_chrome_hwnd(fg):
                self._focus_target = int(fg)
                self._focus_timer.start()
        except Exception:
            log.debug("focus guard arm failed", exc_info=True)

    def _stop_focus_guard(self) -> None:
        try:
            self._focus_timer.stop()
        except Exception:
            pass
        self._focus_target = 0

    def _guard_focus(self) -> None:
        t = self._focus_target
        if not t or not (self.active or self._stopping):
            self._stop_focus_guard()
            return
        try:
            from .winutil import foreground_hwnd, is_window, restore_foreground
            if not is_window(t):
                self._stop_focus_guard()
                return
            fg = foreground_hwnd()
            if fg == t:
                return
            if not self._is_hidden_chrome_hwnd(fg):
                return
            if restore_foreground(t):
                log.info("focus restored after hidden chrome took it -> hwnd=%s", t)
        except Exception:
            log.debug("focus guard failed", exc_info=True)

    def _notify(self, text: str) -> None:
        if self._tray is None:
            return
        try:
            self._tray.showMessage(
                "dictate", text, QSystemTrayIcon.MessageIcon.Warning, 4000,
            )
        except Exception:
            pass

    def set_engine(self, key: str) -> None:
        if key not in ENGINE_KEYS or key == self.cfg.engine:
            return
        old = self.cfg.engine
        was_active = self.active or self._stopping
        if was_active:
            # stop on the engine that is actually running, before flipping cfg
            self.stop_listening()
        self.cfg.engine = key
        self.cfg.save()
        log.info("engine %s -> %s", old, key)
        self.win.set_engine_checked(key)
        if old in self.webs:
            if self._stopping:
                # let the stopping session flush its tail before closing Chrome
                self._close_on_done.add(old)
            else:
                self._spawn_close_browser(old)
        meta = engine_meta(key)
        if was_active:
            self.win.flash(f"engine set to {meta['name']} — start again", 3500)
        elif meta.get("needs_login"):
            self.request_site_status(key)

    # ------------------------------------------------- website dictation engines
    def request_site_status(self, engine: str) -> None:
        if engine not in self.webs or engine in self._site_probe_busy:
            return
        self._site_probe_busy.add(engine)
        self.win.set_site_status(engine, "checking")
        threading.Thread(
            target=self._site_probe, args=(engine,), daemon=True, name=f"{engine}-probe",
        ).start()

    def _site_probe(self, engine: str) -> None:
        try:
            state = self.webs[engine].status()
        except Exception:
            log.exception("%s status probe failed", engine)
            state = "offline"
        finally:
            self._site_probe_busy.discard(engine)
        self.sig_site_status.emit(engine, state)

    def site_login(self, engine: str) -> None:
        if engine not in self.webs:
            return
        self.win.set_site_status(engine, "checking")
        threading.Thread(
            target=self._site_login, args=(engine,), daemon=True, name=f"{engine}-login",
        ).start()

    def _site_login(self, engine: str) -> None:
        try:
            self.webs[engine].open_login(
                lambda state, k=engine: self.sig_site_status.emit(k, state)
            )
        except Exception:
            log.exception("%s login window failed", engine)
            self.sig_site_status.emit(engine, "offline")

    def _spawn_close_browser(self, engine: str) -> None:
        self._close_on_done.discard(engine)
        if engine not in self.webs:
            return
        threading.Thread(
            target=self._close_site_browser, args=(engine,), daemon=True,
            name=f"{engine}-close",
        ).start()

    def _close_site_browser(self, engine: str) -> None:
        try:
            self.webs[engine].close_browser()
        except Exception:
            log.exception("%s browser close failed", engine)

    def set_language(self, key: str) -> None:
        self.cfg.language = key
        self.cfg.save()
        code = speech_code(key)
        self.speech.set_language(code)
        self.win.set_language_checked(key)
        log.info("language -> %s (%s -> %s)", key, language_label(key), code)

    def _apply_hotkey(self) -> bool:
        try:
            self.hotkeys.apply(
                self.cfg.hotkey,
                lambda: self.sig_toggle.emit(),
                hold=bool(self.cfg.hotkey_hold),
                on_hold_start=lambda: self.sig_hold_start.emit(),
                on_hold_stop=lambda: self.sig_hold_stop.emit(),
            )
            return True
        except Exception as e:
            log.warning("hotkey %r rejected: %s", self.cfg.hotkey, e)
            return False

    def set_hotkey(self, spec: str) -> bool:
        old = self.cfg.hotkey
        self.cfg.hotkey = spec
        if not self._apply_hotkey():
            self.cfg.hotkey = old
            self._apply_hotkey()
            return False
        self.cfg.save()
        log.info("hotkey -> %r hold=%s", spec, self.cfg.hotkey_hold)
        return True

    def set_mic(self, device_id: str) -> None:
        self.cfg.mic_device = device_id or ""
        self.cfg.save()
        self.speech.set_mic(self.cfg.mic_device)
        log.info("mic -> %r", self.cfg.mic_device or "default")

    def _on_hold_start(self) -> None:
        if self.active:
            self._hold_started = False
            return
        self._hold_started = True
        self.start_listening()

    def _on_hold_stop(self) -> None:
        if self._hold_started:
            self._hold_started = False
            if self.active:
                self.stop_listening()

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
        elif key == "field_mic":
            if val:
                self._start_field_mic()
            else:
                self._stop_field_mic()
        elif key == "start_with_windows":
            _set_startup(bool(val), self.cfg.start_minimized)
        elif key == "start_minimized" and self.cfg.start_with_windows:
            _set_startup(True, bool(val))
        elif key == "vad_mode":
            self.speech.set_vad(bool(val))
            if self.active and not val:
                self.win.set_status("listening — speak, I'll keep up", True)
        elif key == "hotkey_hold":
            if self.cfg.hotkey:
                self._apply_hotkey()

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
        # the Web Speech page is idle while a website dictation engine runs
        if self.cfg.engine in self.webs:
            return
        if not listening and self.active and not self._stopping:
            log.info("page stopped while active -> stop")
            self.stop_listening()

    def _on_web_listening(self, engine: str, on: bool) -> None:
        if on and engine == self.cfg.engine and self.active and not self._stopping:
            name = SITES[engine]["name"]
            self.win.set_status(f"{name} is hearing you — speak now", True)

    def _on_web_text(self, engine: str, chunk: str) -> None:
        if not chunk:
            return
        if self._web_first:
            # first chunk of the session joins onto earlier text the normal way
            first = chunk.strip()
            if not first:
                return
            self.sess = join(self.sess, first)
            self.done_text = join(self.done_text, first)
            self._web_first = False
            piece = first
        else:
            # later chunks are raw deltas — spacing comes from the website itself
            self.sess += chunk
            self.done_text += chunk
            piece = chunk
        self.cfg.stats_chars += len(piece)
        self._stats_dirty = True
        if self.active and not self.typing_self:
            self.typer.commit(self.sess)
        self._push_text()

    def _on_web_error(self, engine: str, msg: str) -> None:
        log.warning("%s dictation error: %s", engine, msg)
        if engine != self.cfg.engine:
            return
        short = str(msg)[:90]
        self.win.flash(short, 6000)
        self._notify(short)
        if self.active and not self._stopping:
            self.stop_listening()

    def _on_web_done(self, engine: str) -> None:
        if engine in self._close_on_done:
            self._spawn_close_browser(engine)
        if self._stopping:
            self._finish_stop()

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
        if name == "vad_speech":
            if self.cfg.vad_mode:
                self.win.set_status("mic on — hearing you…", True)
        elif name == "vad_silence":
            if self.cfg.vad_mode:
                self.win.set_status("mic idle — speak to wake it", True)
        elif name == "speech":
            self.win.set_status("hearing you…", True)
        elif name == "silence":
            if self.cfg.vad_mode:
                self.win.set_status("mic idle — speak to wake it", True)
            else:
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
            self._stop_focus_guard()
        except Exception:
            pass
        try:
            self._stop_field_mic()
        except Exception:
            pass
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.speech.shutdown()
        except Exception:
            pass
        for engine, web in getattr(self, "webs", {}).items():
            try:
                web.shutdown()
            except Exception:
                log.exception("%s shutdown failed", engine)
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
