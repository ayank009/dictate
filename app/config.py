"""JSON config at %LOCALAPPDATA%\\dictate\\config.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields

from .paths import config_path

LANGUAGES = {
    "hi-IN": "Hinglish",
    "en-IN": "English (IN)",
    "en-US": "English (US)",
}


@dataclass
class Config:
    # speech
    language: str = "hi-IN"            # hi-IN transcribes Hindi + English code-switching
    # typing
    type_live: bool = True             # words appear while you speak
    chunk_chars: int = 24
    chunk_delay_ms: int = 6
    # hotkey — empty by default. The operator picks his own.
    hotkey: str = ""                   # pynput syntax, e.g. "<ctrl>+<alt>+d"
    # window
    pill_enabled: bool = True
    pill_x: int = -1                   # -1 = remember / default (right edge, mid screen)
    pill_y: int = -1
    start_minimized: bool = False
    start_with_windows: bool = False
    # browser used as the speech runtime
    browser: str = ""                  # empty = auto-detect chrome / edge
    stats_chars: int = 0

    def save(self) -> None:
        # atomic: a crash mid-write must never leave a truncated config that
        # silently resets every saved setting on next launch.
        try:
            path = config_path()
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
            )
            tmp.replace(path)
        except Exception:
            pass

    @classmethod
    def load(cls) -> "Config":
        c = cls()
        try:
            raw = json.loads(config_path().read_text(encoding="utf-8"))
        except Exception:
            return c
        known = {f.name for f in fields(cls)}
        for k, v in raw.items():
            if k in known:
                setattr(c, k, v)
        return c
