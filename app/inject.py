"""Text injection on Windows — SendInput unicode with retractable state.

The Typer remembers exactly what it wrote into the focused field so it can
retract an unstable tail when the speech engine rewrites a word mid-sentence.
That is what makes live dictation safe: `i want to` -> `i want to go home`
costs two appends and zero rewrites.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time

IS_WIN = sys.platform == "win32"

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    VK_BACK = 0x08

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT

    def _key(vk: int, scan: int, flags: int) -> INPUT:
        return INPUT(
            type=INPUT_KEYBOARD,
            u=_INPUTUNION(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)),
        )

    def _send(events: list) -> int:
        if not events:
            return 0
        arr = (INPUT * len(events))(*events)
        return int(user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)))

    def _utf16_units(ch: str) -> list[int]:
        b = ch.encode("utf-16-le")
        return [int.from_bytes(b[i : i + 2], "little") for i in range(0, len(b), 2)]


class Typer:
    def __init__(self, chunk_chars: int = 24, delay_ms: int = 6):
        self.chunk_chars = max(4, int(chunk_chars))
        self.delay = max(0, int(delay_ms)) / 1000.0
        self.typed = ""
        self._last = 0.0
        self._min_gap = 0.012
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self.typed = ""

    def commit(self, target: str, force: bool = False) -> None:
        if not IS_WIN:
            self.typed = target
            return
        with self._lock:
            now = time.perf_counter()
            if not force and (now - self._last) < self._min_gap:
                return
            if target == self.typed:
                return
            self._last = now
            self._reconcile(target)

    # ------------------------------------------------------------------
    def _reconcile(self, target: str) -> None:
        old = self.typed
        if target.startswith(old):
            self._type_text(target[len(old):])
            self.typed = target
            return
        if old.startswith(target):
            self._backspace(len(old) - len(target))
            self.typed = target
            return
        n = 0
        for a, b in zip(old, target):
            if a != b:
                break
            n += 1
        self._backspace(len(old) - n)
        self._type_text(target[n:])
        self.typed = target

    def _type_text(self, text: str) -> None:
        if not text:
            return
        step = self.chunk_chars
        for i in range(0, len(text), step):
            piece = text[i : i + step]
            events = []
            for ch in piece:
                for unit in _utf16_units(ch):
                    events.append(_key(0, unit, KEYEVENTF_UNICODE))
                    events.append(_key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
            _send(events)
            if self.delay:
                time.sleep(self.delay)

    def _backspace(self, count: int) -> None:
        if count <= 0:
            return
        step = self.chunk_chars
        left = count
        while left > 0:
            n = min(step, left)
            events = []
            for _ in range(n):
                events.append(_key(VK_BACK, 0x0E, 0))
                events.append(_key(VK_BACK, 0x0E, KEYEVENTF_KEYUP))
            _send(events)
            left -= n
            if self.delay:
                time.sleep(self.delay)
