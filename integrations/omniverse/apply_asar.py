"""Put the patched OMNIVERSE extras (dictate mic) into OpenCode's app.asar.

Run only while OpenCode Desktop is closed. It reuses OMNIVERSE's own asar
writer (desktop_brand._set_state) with a stubbed ouc_common, so the archive
layout is exactly what OMNIVERSE itself produces.

    py -3 apply_asar.py            patch (refuses while OpenCode is running)
    py -3 apply_asar.py --check    report the current archive state only
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import types
from pathlib import Path


def opencode_running() -> bool:
    """True/False from tasklist; True (refuse) when it can't be read."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq OpenCode.exe", "/NH"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "OpenCode.exe" in out
    except Exception:
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    local = Path(os.environ["LOCALAPPDATA"])
    scripts = local / "omniverse" / "scripts"
    if not (scripts / "desktop_brand.py").is_file():
        print(f"OMNIVERSE scripts not found: {scripts}")
        return 2

    sys.path.insert(0, str(scripts))

    # desktop_brand only needs these four names from the heavy OMNIVERSE module
    ouc = types.ModuleType("ouc_common")
    ouc.DEST_DIR = local / "omniverse"
    ouc.LOCAL_APPDATA = local
    ouc.L = lambda en, es="": en
    ouc.append_log = lambda path, msg: None
    sys.modules["ouc_common"] = ouc

    # opencode_extras_js imports only PORT from the extras helper
    extras = types.ModuleType("opencode_extras")
    extras.PORT = int(os.environ.get("OUC_EXTRAS_PORT", "41993"))
    sys.modules["opencode_extras"] = extras

    import desktop_brand

    if args.check:
        print(desktop_brand.status())
        return 0

    if opencode_running():
        print("OpenCode Desktop is running; close it first.")
        return 4

    desktop_brand.desktop_running = lambda: False
    ok, msg = desktop_brand._set_state(wordmark=None, banner=None, extras=True)
    print(("ok: " if ok else "failed: ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
