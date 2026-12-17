"""Palette + stylesheet."""

from __future__ import annotations

BG = "#0b0b10"
CARD = "#101018"
CARD2 = "#16161f"
BORDER = "#23232f"
TEXT = "#f2f2f7"
DIM = "#8a8a99"
ACCENT = "#e07856"
ACCENT_HI = "#f2a27c"
GREEN = "#3ddc97"
RED = "#ef4444"

QSS = f"""
* {{
    font-family: "Segoe UI", "Inter", sans-serif;
    color: {TEXT};
}}

QWidget#page {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 22px;
}}

QLabel#brand {{
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 3px;
    color: {TEXT};
}}
QLabel#brandsub {{
    font-size: 10px;
    letter-spacing: 1px;
    color: {DIM};
}}

QPushButton#icon {{
    background: transparent;
    border: none;
    border-radius: 8px;
    color: {DIM};
    font-size: 15px;
    padding: 4px;
}}
QPushButton#icon:hover {{
    background: {CARD2};
    color: {TEXT};
}}

QLabel#status {{
    font-size: 12px;
    color: {DIM};
}}
QLabel#status[active="true"] {{
    color: {ACCENT_HI};
}}

/* language picker (QComboBox) — dark box + dark popup list, because the
   * {{ color }} rule above would otherwise give white text on a light popup. */
QComboBox#lang, QComboBox#mic {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 12px;
    color: {TEXT};
}}
QComboBox#lang:hover, QComboBox#lang:focus,
QComboBox#mic:hover, QComboBox#mic:focus {{
    border-color: {ACCENT};
}}
QComboBox#lang:disabled {{
    color: #55556a;
    background: #0f0f16;
    border-color: #1b1b26;
}}
QComboBox#lang::drop-down, QComboBox#mic::drop-down {{
    border: none;
    width: 26px;
    background: transparent;
}}
QComboBox#lang::down-arrow, QComboBox#mic::down-arrow {{
    image: url(__CHEVRON__);
    width: 12px;
    height: 12px;
}}
QComboBox#lang QAbstractItemView, QComboBox#mic QAbstractItemView {{
    background: {CARD2};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    outline: 0;
    padding: 4px;
    selection-background-color: rgba(224,120,86,0.22);
    selection-color: {ACCENT_HI};
}}
QComboBox#lang QAbstractItemView::item, QComboBox#mic QAbstractItemView::item {{
    padding: 5px 8px;
    min-height: 24px;
    color: {TEXT};
}}
QComboBox#lang QAbstractItemView::item:selected, QComboBox#mic QAbstractItemView::item:selected {{
    background: rgba(224,120,86,0.22);
    color: {ACCENT_HI};
}}

QTextEdit#transcript {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 10px;
    font-size: 14px;
    color: {TEXT};
    selection-background-color: {ACCENT};
}}

QLabel#count {{
    font-size: 11px;
    color: {DIM};
}}

QPushButton#flat {{
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px 12px;
    font-size: 11px;
    color: {DIM};
}}
QPushButton#flat:hover {{
    border-color: {ACCENT};
    color: {ACCENT_HI};
}}

QLabel#section {{
    font-size: 11px;
    letter-spacing: 1px;
    color: {DIM};
}}

QLabel#hint {{
    font-size: 11px;
    color: {DIM};
}}

/* dictation engine cards — ranked picker (1 = most accurate) */
QFrame#engineCard {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#engineCard:hover {{
    border-color: #33334a;
}}
QFrame#engineCard[selected="true"] {{
    border-color: {ACCENT};
    background: #1b1317;
}}
QLabel#engineName {{
    font-size: 12px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#badge {{
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    border-radius: 7px;
    padding: 2px 8px;
    background: #22222e;
    color: {DIM};
    border: 1px solid {BORDER};
}}
QLabel#badge[rank="1"] {{
    background: rgba(224,120,86,0.18);
    color: {ACCENT_HI};
    border: 1px solid rgba(224,120,86,0.45);
}}
QLabel#badge[rank="2"] {{
    background: rgba(61,220,151,0.14);
    color: {GREEN};
    border: 1px solid rgba(61,220,151,0.35);
}}
QLabel#badge[rank="3"] {{
    background: rgba(147,197,253,0.12);
    color: #a8c7fa;
    border: 1px solid rgba(147,197,253,0.30);
}}
QLabel#badge[rank="4"] {{
    background: #22222e;
    color: {DIM};
    border: 1px solid {BORDER};
}}
QLabel#tick {{
    font-size: 12px;
    font-weight: 700;
    color: {ACCENT_HI};
}}
QPushButton#loginBtn {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 5px 12px;
    font-size: 11px;
    color: {TEXT};
}}
QPushButton#loginBtn:hover {{
    border-color: {ACCENT};
    color: {ACCENT_HI};
}}
QLabel#loginState {{
    font-size: 10px;
    color: {DIM};
}}
QLabel#loginState[state="ok"] {{
    color: {GREEN};
}}
QLabel#loginState[state="bad"] {{
    color: {ACCENT_HI};
}}

QPushButton#keybind {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12px;
    color: {TEXT};
    text-align: left;
}}
QPushButton#keybind:hover {{ border-color: {ACCENT}; }}

QFrame#divider {{
    background: {BORDER};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* popup menus (pill right-click + tray). Without these the * {{ color }} rule
   paints white text on the platform's light menu background — invisible items. */
QMenu {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 6px;
    color: {TEXT};
}}
QMenu::item {{
    background: transparent;
    padding: 7px 28px 7px 12px;
    border-radius: 8px;
    font-size: 12px;
    color: {TEXT};
}}
QMenu::item:selected {{
    background: rgba(224,120,86,0.18);
    color: {ACCENT_HI};
}}
QMenu::item:disabled {{
    color: {DIM};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 6px 8px;
}}
QMenu::icon {{
    padding-left: 6px;
}}

QToolTip {{
    background: {CARD2};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 11px;
}}

/* dark scrollbars (language popup, transcript) */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #2e2e3d;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: #44445a; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ height: 0px; }}
"""


def qss() -> str:
    """QSS with the dropdown chevron image resolved to an absolute file path."""
    try:
        from .paths import resource

        chev = resource("assets/chevron.png")
        url = chev.as_posix() if chev.exists() else ""
    except Exception:
        url = ""
    return QSS.replace("__CHEVRON__", url)
