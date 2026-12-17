"""Main window — frameless rounded card, home page + settings page."""

from __future__ import annotations

import html
import sys

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import LANGUAGES
from .theme import ACCENT, CARD, DIM, TEXT
from .widgets import MicButton, ToggleSwitch


# --------------------------------------------------------------------- helpers
def pretty_hotkey(spec: str) -> str:
    if not spec:
        return ""
    out = []
    for tok in spec.split("+"):
        tok = tok.strip()
        if not tok:
            continue
        low = tok.lower()
        if low == "<ctrl>":
            out.append("Ctrl")
        elif low == "<alt>":
            out.append("Alt")
        elif low == "<shift>":
            out.append("Shift")
        elif low == "<cmd>":
            out.append("Win")
        elif tok.startswith("<") and tok.endswith(">"):
            name = tok[1:-1]
            if name.startswith("f") and name[1:].isdigit():
                out.append("F" + name[1:])
            else:
                out.append(" ".join(w.capitalize() for w in name.split("_")))
        else:
            out.append(tok.upper())
    return " + ".join(out)


_SPECIAL_KEYS = {
    Qt.Key_Space: "<space>",
    Qt.Key_Tab: "<tab>",
    Qt.Key_Return: "<enter>",
    Qt.Key_Enter: "<enter>",
    Qt.Key_Backspace: "<backspace>",
    Qt.Key_Insert: "<insert>",
    Qt.Key_Delete: "<delete>",
    Qt.Key_Home: "<home>",
    Qt.Key_End: "<end>",
    Qt.Key_PageUp: "<page_up>",
    Qt.Key_PageDown: "<page_down>",
    Qt.Key_Up: "<up>",
    Qt.Key_Down: "<down>",
    Qt.Key_Left: "<left>",
    Qt.Key_Right: "<right>",
    Qt.Key_Print: "<print_screen>",
    Qt.Key_Pause: "<pause>",
    Qt.Key_ScrollLock: "<scroll_lock>",
}


def combo_from_event(ev) -> str | None:
    """Qt key event -> pynput GlobalHotKeys spec, e.g. '<ctrl>+<alt>+d'."""
    mods = ev.modifiers()
    parts: list[str] = []
    if mods & Qt.ControlModifier:
        parts.append("<ctrl>")
    if mods & Qt.AltModifier:
        parts.append("<alt>")
    if mods & Qt.ShiftModifier:
        parts.append("<shift>")
    if mods & Qt.MetaModifier:
        parts.append("<cmd>")

    key = ev.key()
    name: str | None = None
    if key in _SPECIAL_KEYS:
        name = _SPECIAL_KEYS[key]
    elif int(Qt.Key_F1) <= int(key) <= int(Qt.Key_F24):
        name = f"<f{int(key) - int(Qt.Key_F1) + 1}>"
    elif int(Qt.Key_A) <= int(key) <= int(Qt.Key_Z):
        name = chr(ord("a") + int(key) - int(Qt.Key_A))
    elif int(Qt.Key_0) <= int(key) <= int(Qt.Key_9):
        name = chr(ord("0") + int(key) - int(Qt.Key_0))
    else:
        text = (ev.text() or "").strip().lower()
        if len(text) == 1 and text.isprintable():
            name = text
    if not name:
        return None
    # a bare printable key would hijack normal typing — require a modifier
    if not parts and not name.startswith("<"):
        return None
    if not parts and name in ("<space>", "<enter>", "<tab>", "<backspace>", "<delete>"):
        return None
    parts.append(name)
    return "+".join(parts)


# ------------------------------------------------------------------ drag bar
class DragBar(QWidget):
    """Header strip that drags the frameless window."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._press: QPoint | None = None
        self._win: QPoint | None = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._win = self.window().frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._press is not None and self._win is not None:
            self.window().move(self._win + (e.globalPosition().toPoint() - self._press))

    def mouseReleaseEvent(self, e):
        self._press = None
        self._win = None


# --------------------------------------------------------------- keybind btn
class KeybindButton(QPushButton):
    recorded = Signal(str)

    def __init__(self, spec: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("keybind")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._spec = spec
        self._capturing = False
        self._render()

    def set_spec(self, spec: str) -> None:
        self._spec = spec
        self._render()

    def _render(self) -> None:
        if self._capturing:
            self.setText("Press your keys…   (Esc clears)")
        elif self._spec:
            self.setText(pretty_hotkey(self._spec))
        else:
            self.setText("Not set — click to record")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._capturing = True
            self.setFocus(Qt.MouseFocusReason)
            self._render()

    def keyPressEvent(self, e):
        if not self._capturing:
            super().keyPressEvent(e)
            return
        key = e.key()
        if key == Qt.Key_Escape and e.modifiers() == Qt.NoModifier:
            self._capturing = False
            self._spec = ""
            self._render()
            self.recorded.emit("")
            self.clearFocus()
            return
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
            return
        spec = combo_from_event(e)
        if not spec:
            self.setText("Add Ctrl / Alt / Shift…")
            return
        self._capturing = False
        self._spec = spec
        self._render()
        self.recorded.emit(spec)
        self.clearFocus()

    def focusOutEvent(self, e):
        if self._capturing:
            self._capturing = False
            self._render()
        super().focusOutEvent(e)


# ---------------------------------------------------------------- main window
class MainWindow(QWidget):
    def __init__(self, controller, cfg, parent=None):
        super().__init__(parent)
        self.ctl = controller
        self.cfg = cfg
        self._ready = False
        self._listening = False
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._refresh_status)

        self.setWindowTitle("dictate")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(470, 800)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)

        page = QWidget(self)
        page.setObjectName("page")
        outer.addWidget(page)

        page_l = QVBoxLayout(page)
        page_l.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(page)
        self.stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        page_l.addWidget(self.stack)

        self.stack.addWidget(self._build_home())
        self.stack.addWidget(self._build_settings())

    # ------------------------------------------------------------- home page
    def _build_home(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 20)
        v.setSpacing(10)

        # header
        bar = DragBar()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background: {ACCENT}; border-radius: 5px;")
        h.addWidget(dot)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        brand = QLabel("DICTATE")
        brand.setObjectName("brand")
        sub = QLabel("voice typing · no key needed")
        sub.setObjectName("brandsub")
        titles.addWidget(brand)
        titles.addWidget(sub)
        h.addLayout(titles)
        h.addStretch(1)

        gear = QPushButton("⚙")
        gear.setObjectName("icon")
        gear.setToolTip("Settings")
        gear.setFixedSize(32, 32)
        gear.setCursor(Qt.PointingHandCursor)
        gear.clicked.connect(self._open_settings)
        h.addWidget(gear)

        close = QPushButton("✕")
        close.setObjectName("icon")
        close.setToolTip("Hide to tray — dictate keeps running in the background")
        close.setFixedSize(32, 32)
        close.setCursor(Qt.PointingHandCursor)
        close.clicked.connect(self.ctl.hide_window)
        h.addWidget(close)
        v.addWidget(bar)

        # mic
        v.addSpacing(10)
        mic_row = QHBoxLayout()
        mic_row.addStretch(1)
        self.mic = MicButton(148)
        self.mic.clicked.connect(self.ctl.toggle)
        mic_row.addWidget(self.mic)
        mic_row.addStretch(1)
        v.addLayout(mic_row)

        self.status = QLabel("starting speech engine…")
        self.status.setObjectName("status")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setProperty("active", "false")
        v.addWidget(self.status)

        # language picker — every language Chrome's Web Speech engine knows.
        # Auto detect (Hindi/English per phrase) is the default; Hinglish
        # (Roman English) and हिन्दी (Hindi) stay one click away.
        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_lbl = QLabel("LANGUAGE")
        lang_lbl.setObjectName("section")
        lang_row.addWidget(lang_lbl)
        self.lang_combo = QComboBox()
        self.lang_combo.setObjectName("lang")
        self.lang_combo.setCursor(Qt.PointingHandCursor)
        self.lang_combo.setMaxVisibleItems(18)
        self.lang_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.lang_combo.setMinimumContentsLength(22)
        for key, (_code, label) in LANGUAGES.items():
            self.lang_combo.addItem(label, key)
        idx = self.lang_combo.findData(self.cfg.language)
        self.lang_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        self.lang_combo.setToolTip(
            "Auto detect listens with Hindi + English recognizers together and "
            "types whichever language you actually spoke — English in English, "
            "Hindi in देवनागरी.\n"
            "Hinglish (Roman English) always types Roman letters; हिन्दी (Hindi) "
            "always types देवनागरी."
        )
        lang_row.addWidget(self.lang_combo, 1)
        v.addLayout(lang_row)

        # transcript
        self.transcript = QTextEdit()
        self.transcript.setObjectName("transcript")
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("Your words will appear here as you speak…")
        self.transcript.setMinimumHeight(230)
        v.addWidget(self.transcript, 1)

        # footer
        foot = QHBoxLayout()
        self.count = QLabel("0 chars")
        self.count.setObjectName("count")
        foot.addWidget(self.count)
        foot.addStretch(1)

        copy_btn = QPushButton("Copy")
        copy_btn.setObjectName("flat")
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.clicked.connect(self._copy)
        foot.addWidget(copy_btn)

        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("flat")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self.ctl.clear_text)
        foot.addWidget(clear_btn)
        v.addLayout(foot)
        return w

    # --------------------------------------------------------- settings page
    def _build_settings(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 20)
        v.setSpacing(12)

        bar = DragBar()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        back = QPushButton("‹")
        back.setObjectName("icon")
        back.setFixedSize(32, 32)
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        h.addWidget(back)
        sec = QLabel("SETTINGS")
        sec.setObjectName("section")
        h.addWidget(sec)
        h.addStretch(1)
        v.addWidget(bar)

        # shortcut
        v.addWidget(self._section("SHORTCUT"))
        self.keybind = KeybindButton(self.cfg.hotkey)
        self.keybind.recorded.connect(self._on_hotkey)
        v.addWidget(self.keybind)
        hint = QLabel("Click, then press your key combo. Esc clears it. Nothing is set by default — the pill, the mic and the OpenCode command work without a shortcut.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        v.addWidget(hint)

        self._toggles: dict[str, ToggleSwitch] = {}
        v.addLayout(self._toggle_row("Hold shortcut to keep mic on (push-to-talk)", "hotkey_hold"))

        v.addWidget(self._divider())
        v.addWidget(self._section("GENERAL"))
        v.addLayout(self._toggle_row("Type live while I speak", "type_live"))
        v.addLayout(self._toggle_row("Mic only while I speak (voice activated)", "vad_mode"))
        v.addLayout(self._toggle_row("Floating mic pill", "pill_enabled"))
        v.addLayout(self._toggle_row("Start with Windows", "start_with_windows"))
        v.addLayout(self._toggle_row("Start minimized", "start_minimized"))

        v.addWidget(self._divider())
        v.addWidget(self._section("MICROPHONE"))
        self.mic_combo = QComboBox()
        self.mic_combo.setObjectName("mic")
        self.mic_combo.setCursor(Qt.PointingHandCursor)
        self.mic_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.mic_combo.setMinimumContentsLength(24)
        self.mic_combo.addItem("System default microphone", "")
        self.mic_combo.currentIndexChanged.connect(self._on_mic_changed)
        v.addWidget(self.mic_combo)
        mic_hint = QLabel("Pick the input device. Echo cancellation, noise suppression and auto gain stay on automatically for cleaner recognition.")
        mic_hint.setObjectName("hint")
        mic_hint.setWordWrap(True)
        v.addWidget(mic_hint)

        v.addWidget(self._divider())
        v.addWidget(self._section("SPEECH ENGINE"))

        from .speech import find_browser

        browser = find_browser(self.cfg.browser)
        eng = QLabel("Chrome Web Speech — the same engine claude.ai's mic uses. No API key, no login. It never stops on its own when you pause.")
        eng.setObjectName("hint")
        eng.setWordWrap(True)
        v.addWidget(eng)

        bpath = QLabel(("Browser: " + browser) if browser else "Browser: Chrome / Edge not found")
        bpath.setObjectName("hint")
        bpath.setWordWrap(True)
        v.addWidget(bpath)

        v.addStretch(1)
        ver = QLabel(f"dictate  v1.2  ·  {self.cfg.stats_chars} chars dictated so far")
        ver.setObjectName("hint")
        v.addWidget(ver)
        return w

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("section")
        return lbl

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("divider")
        line.setFrameShape(QFrame.NoFrame)
        line.setFixedHeight(1)
        return line

    def _toggle_row(self, text: str, key: str) -> QHBoxLayout:
        row = QHBoxLayout()
        lbl = QLabel(text)
        row.addWidget(lbl)
        row.addStretch(1)
        sw = ToggleSwitch(getattr(self.cfg, key))
        sw.toggled.connect(lambda val, k=key: self.ctl.set_option(k, val))
        self._toggles[key] = sw
        row.addWidget(sw)
        return row

    # ---------------------------------------------------------------- actions
    def _open_settings(self) -> None:
        self.stack.setCurrentIndex(1)
        self.ctl.request_mics()

    def _on_hotkey(self, spec: str) -> None:
        ok = self.ctl.set_hotkey(spec)
        self.keybind.set_spec(self.cfg.hotkey)
        if not ok:
            self.flash("shortcut not set — key combo not supported")

    def _on_lang_changed(self, index: int) -> None:
        key = self.lang_combo.itemData(index)
        if key and key != self.cfg.language:
            self.ctl.set_language(key)

    def _on_mic_changed(self, index: int) -> None:
        if not hasattr(self, "mic_combo"):
            return
        device = self.mic_combo.itemData(index) or ""
        if device != self.cfg.mic_device:
            self.ctl.set_mic(device)

    def set_mics(self, devices) -> None:
        if not hasattr(self, "mic_combo"):
            return
        current = self.cfg.mic_device or ""
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        self.mic_combo.addItem("System default microphone", "")
        seen = set()
        for d in devices or []:
            if not isinstance(d, dict):
                continue
            did = d.get("id") or ""
            label = (d.get("label") or "").strip() or "Microphone"
            if not did or did in seen:
                continue
            seen.add(did)
            self.mic_combo.addItem(label, did)
        idx = self.mic_combo.findData(current)
        if idx < 0 and current:
            self.mic_combo.addItem(f"{current[:18]}… (not connected)", current)
            idx = self.mic_combo.count() - 1
        self.mic_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.mic_combo.blockSignals(False)

    def _copy(self) -> None:
        text = self.ctl.full_text()
        if text:
            QApplication.clipboard().setText(text)
            self.flash("copied")
        else:
            self.flash("nothing to copy")

    # ------------------------------------------------------------ controller io
    def set_ready(self, ok: bool) -> None:
        self._ready = ok
        self._refresh_status()

    def set_listening(self, on: bool) -> None:
        self._listening = on
        self.mic.set_listening(on)
        self._refresh_status()

    def set_status(self, text: str, active: bool = False) -> None:
        self._flash_timer.stop()
        self._apply_status(text, active)

    def flash(self, text: str, ms: int = 1800) -> None:
        self._apply_status(text, self._listening)
        self._flash_timer.start(ms)

    def _refresh_status(self) -> None:
        if self._listening:
            self._apply_status("listening — speak, I'll keep up", True)
        elif self._ready:
            self._apply_status("ready — click the mic or your shortcut", False)
        else:
            self._apply_status("starting speech engine…", False)

    def _apply_status(self, text: str, active: bool) -> None:
        self.status.setText(text)
        self.status.setProperty("active", "true" if active else "false")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def set_text(self, done: str, interim: str) -> None:
        if not done and not interim:
            self.transcript.clear()
        else:
            body = html.escape(done)
            if interim:
                if body:
                    body += " "
                body += (
                    f'<span style="color:{DIM}; font-style:italic;">'
                    f"{html.escape(interim)}</span>"
                )
            self.transcript.setHtml(
                f'<span style="color:{TEXT}; white-space:pre-wrap;">{body}</span>'
            )
            cur = self.transcript.textCursor()
            cur.movePosition(cur.MoveOperation.End)
            self.transcript.setTextCursor(cur)
        self.count.setText(f"{len(done)} chars")

    def set_language_checked(self, key: str) -> None:
        idx = self.lang_combo.findData(key)
        if idx >= 0 and idx != self.lang_combo.currentIndex():
            self.lang_combo.blockSignals(True)
            self.lang_combo.setCurrentIndex(idx)
            self.lang_combo.blockSignals(False)

    def closeEvent(self, e):
        # X / Alt+F4 tucks the window into the tray; quitting is tray/pill menu,
        # --quit or POST /quit only.
        if getattr(self.ctl, "_quitting", False):
            e.accept()
            return
        e.ignore()
        self.ctl.hide_window()
