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

QPushButton#lang {{
    background: {CARD2};
    border: 1px solid {BORDER};
    border-radius: 13px;
    padding: 6px 12px;
    font-size: 11px;
    color: {DIM};
}}
QPushButton#lang:hover {{ color: {TEXT}; }}
QPushButton#lang:checked {{
    background: rgba(224,120,86,0.16);
    border: 1px solid {ACCENT};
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
"""
