"""Route OpenCode's composer mic button through the dictate app.

OMNIVERSE injects the mic button into OpenCode Desktop by putting
``opencode_extras_js.py``'s script into app.asar's index.html. This patch
changes that source once: a click starts/stops the local dictate app, which
listens with its own selected engine (ChatGPT / Gemini / Claude website
dictation or Chrome Web Speech) and types into the focused composer. The
built-in whisper recorder stays as a fallback when dictate is not running.

Run it again after an OMNIVERSE update. It is idempotent; if the anchors are
gone it stops without writing and prints what to check.

    py -3 patch_extras.py            patch %LOCALAPPDATA%\\omniverse\\scripts\\opencode_extras_js.py
    py -3 patch_extras.py --check    only report whether the patch is present
"""

from __future__ import annotations

import argparse
import os
import shutil
import time
from pathlib import Path

MARK = "/*dictate-mic*/"

OLD_ONMIC = """  async function onMic(b) {
    if (rec.on) return stopRec(true);
    if (b.dataset.state === "busy") return;
    closePop();
    let st;
    try { st = await apiJson("/voice/status"); } catch (e) { return showNoOpenhop(b); }
    if (!st.installed) return showInstall(b, st);
    startRec(b);
  }"""

NEW_ONMIC = """  // /*dictate-mic*/ the mic button drives the dictate app when it is running:
  // dictate listens with its selected engine (ChatGPT / Gemini / Claude web or
  // Chrome Web Speech) and types into the focused composer. Its own window
  // stays in the tray. The built-in whisper recorder below is the fallback.
  const DICTATE = "http://127.0.0.1:8767";
  const dict = { on: false, btn: null, t0: 0, timer: 0, poll: 0, working: false, stopping: false };

  async function dictateJson(path, act) {
    const opts = { cache: "no-store" };
    if (act) opts.headers = { "X-Dictate": "1" };
    const r = await fetch(DICTATE + path, opts);
    if (!r.ok) throw new Error("dictate " + r.status);
    return r.json();
  }

  function dictBtn() {
    if (dict.btn && dict.btn.isConnected) return dict.btn;
    const cur = document.querySelector("[data-component=composer] .ohx-mic");
    if (cur) dict.btn = cur;
    return dict.btn;
  }

  function dictEnd() {
    clearInterval(dict.timer);
    clearInterval(dict.poll);
    dict.on = false;
    const b = dict.btn;
    dict.btn = null;
    if (b && b.isConnected) setBtn(b, "idle");
  }

  function dictateAttach(b) {
    clearInterval(dict.timer);
    clearInterval(dict.poll);
    dict.on = true;
    dict.btn = b;
    dict.t0 = Date.now();
    setBtn(b, "rec");
    dict.timer = setInterval(() => {
      const cur = dictBtn();
      if (!cur) return;
      const t = cur.querySelector(".ohx-lbl");
      if (t) t.textContent = fmt((Date.now() - dict.t0) / 1000);
      cur.querySelectorAll(".ohx-bars i").forEach((bar, i) => {
        bar.style.height = 3 + Math.round((0.55 + 0.45 * Math.sin(Date.now() / 160 + i * 1.1)) * 11) + "px";
      });
    }, 120);
    dict.poll = setInterval(async () => {
      const cur = dictBtn();
      if (cur && cur.dataset.state !== "rec") setBtn(cur, "rec");
      let s;
      try { s = await dictateJson("/state"); } catch (e) { return dictEnd(); }
      if (!s || !s.listening) dictEnd();
    }, 750);
  }

  async function dictateStart(b) {
    const editor = editorFor(b);
    if (editor) { try { editor.focus(); } catch (e) {} }
    try { await dictateJson("/start", true); } catch (e) { return false; }
    dictateAttach(b);
    return true;
  }

  async function dictateStop(b) {
    if (dict.stopping) return;
    dict.stopping = true;
    try {
      const cur = b || dictBtn();
      clearInterval(dict.timer);
      clearInterval(dict.poll);
      dict.on = false;
      if (!cur) { dict.btn = null; return; }
      const editor = editorFor(cur);
      if (editor) { try { editor.focus(); } catch (e) {} }
      setBtn(cur, "busy");
      try { await dictateJson("/stop", true); } catch (e) { setBtn(cur, "idle"); dict.btn = null; return; }
      const until = Date.now() + 15000;
      while (Date.now() < until) {
        await sleep(300);
        let s;
        try { s = await dictateJson("/state"); } catch (e) { break; }
        if (!s || !s.listening) break;
      }
      if (cur.isConnected) setBtn(cur, "idle");
      dict.btn = null;
    } finally {
      dict.stopping = false;
    }
  }

  async function onMic(b) {
    if (rec.on) return stopRec(true);
    if (dict.on) return dictateStop(b);
    if (dict.working || b.dataset.state === "busy") return;
    dict.working = true;
    try {
      closePop();
      let ds = null;
      try { ds = await dictateJson("/state"); } catch (e) { ds = null; }
      if (ds && typeof ds.listening === "boolean") {
        if (ds.listening) return await dictateStop(b);
        if (await dictateStart(b)) return;
        return info(b, "dictate didn't start",
          "Open dictate, check the selected engine, then try the mic again.", 4500);
      }
      // dictate isn't running: the built-in transcriber stays as a fallback
      let st;
      try { st = await apiJson("/voice/status"); } catch (e) { return showNoOpenhop(b); }
      if (!st.installed) return showInstall(b, st);
      startRec(b);
    } finally {
      dict.working = false;
    }
  }"""

OLD_KEYDOWN = """  on(document, "keydown", (e) => {
    if (!rec.on) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); stopRec(false); }
    else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); stopRec(true); }
  }, true);"""

NEW_KEYDOWN = """  on(document, "keydown", (e) => {
    if (dict.on) {
      if (e.key === "Escape" || (e.key === "Enter" && !e.shiftKey)) {
        e.preventDefault(); e.stopPropagation(); dictateStop(dictBtn());
      }
      return;
    }
    if (!rec.on) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); stopRec(false); }
    else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); stopRec(true); }
  }, true);"""

OLD_ADDMIC = """    b.addEventListener("mousedown", (e) => e.preventDefault()); // keep the caret in the chat box
    b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); onMic(b); });
    actions.insertBefore(b, actions.firstChild);"""

NEW_ADDMIC = """    b.addEventListener("mousedown", (e) => e.preventDefault()); // keep the caret in the chat box
    b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); onMic(b); });
    b.addEventListener("contextmenu", (e) => {
      e.preventDefault(); e.stopPropagation();
      dictateJson("/show", true).catch(() => {});
    });
    actions.insertBefore(b, actions.firstChild);
    // a session started from dictate's hotkey or pill shows up on the button too
    dictateJson("/state").then((s) => {
      if (!s) return;
      if (s.engine_name) b.title = "Dictate - " + s.engine_name;
      if (s.listening && !dict.on && b.isConnected) dictateAttach(b);
    }).catch(() => {});"""

OLD_DISPOSE = """    dispose() {
      mo.disconnect();
      offs.forEach((f) => f());
      if (rec.on) cleanup();
      clearInterval(pollT);"""

NEW_DISPOSE = """    dispose() {
      mo.disconnect();
      offs.forEach((f) => f());
      dictEnd();
      if (rec.on) cleanup();
      clearInterval(pollT);"""

REPLACEMENTS = (
    ("onMic", OLD_ONMIC, NEW_ONMIC),
    ("keydown", OLD_KEYDOWN, NEW_KEYDOWN),
    ("addMic", OLD_ADDMIC, NEW_ADDMIC),
    ("dispose", OLD_DISPOSE, NEW_DISPOSE),
)


def default_source() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "omniverse" / "scripts" / "opencode_extras_js.py"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=default_source())
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    src: Path = args.file
    if not src.is_file():
        print(f"not found: {src}")
        return 2
    text = src.read_text(encoding="utf-8").replace("\r\n", "\n")
    if MARK in text:
        print(f"already patched: {src}")
        return 0
    if args.check:
        print(f"not patched: {src}")
        return 1

    missing = [name for name, old, _ in REPLACEMENTS if old not in text]
    if missing:
        print("anchor(s) not found: " + ", ".join(missing))
        print("OMNIVERSE's script changed; update the anchors in this patcher.")
        return 3

    for _, old, new in REPLACEMENTS:
        text = text.replace(old, new, 1)

    backup = src.with_name(src.name + ".bak-dictate-" + time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(src, backup)
    with src.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"patched: {src}")
    print(f"backup:  {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
