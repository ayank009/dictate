"""Speech host — drives a hidden Chrome window that runs the Web Speech API.

Why a browser: the Web Speech API is the exact recognition engine claude.ai's
mic button uses. It needs no API key and no login. Chrome is used purely as a
runtime; the app launches it once, off-screen, with a throwaway profile, and
talks to the page over a localhost WebSocket.

  app ──http 8765──► speech.html (chrome, offscreen)
  app ◄─ws 8766──── speech.html     result / state / error events
  app ──http 8767──► control endpoints for the OpenCode plugin
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websockets

from .paths import profile_dir, resource

log = logging.getLogger("dictate.speech")

HTTP_PORT = 8765
WS_PORT = 8766
CTRL_PORT = 8767

# OpenCode Desktop's renderer is the only page allowed to drive the app from
# JavaScript; localhost origins stay allowed for the test bench.
CTRL_ALLOWED_ORIGINS = ("oc://renderer",)

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_browser(preferred: str = "") -> str | None:
    if preferred and os.path.exists(preferred):
        return preferred
    for p in BROWSER_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


SPEECH_WINDOW_TITLE = "dictate speech host"


def _close_speech_windows() -> None:
    """Close only our off-screen speech window (matched by title), never other Chrome windows."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        wm_close = 0x0010

        def _cb(hwnd, _lparam):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value == SPEECH_WINDOW_TITLE:
                user32.PostMessageW(hwnd, wm_close, 0, 0)
            return True

        callback = enum_proc(_cb)
        user32.EnumWindows(callback, 0)
    except Exception:
        pass


# --------------------------------------------------------------------- http
class _QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep stderr clean
        pass


def _serve_page() -> ThreadingHTTPServer:
    host_dir = str(resource("host"))
    import functools
    import http.server

    class PageHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

    handler = functools.partial(PageHandler, directory=host_dir)
    httpd = ThreadingHTTPServer(("127.0.0.1", HTTP_PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True, name="speech-http").start()
    return httpd


# ------------------------------------------------------------------ control
class ControlServer:
    """Tiny local HTTP bridge so the OpenCode plugin can toggle listening."""

    def __init__(self, get_state, on_toggle, on_start, on_stop, on_show=None, on_quit=None):
        self.get_state = get_state
        self.on_toggle = on_toggle
        self.on_start = on_start
        self.on_stop = on_stop
        self.on_show = on_show or (lambda: None)
        self.on_quit = on_quit or (lambda: None)
        outer = self

        class H(_QuietHandler):
            def _cors(self) -> None:
                origin = self.headers.get("Origin", "")
                if origin and (origin in CTRL_ALLOWED_ORIGINS
                               or origin.startswith(("http://127.0.0.1", "http://localhost"))):
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Dictate")

            def _json(self, obj, code=200):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self._cors()
                self.end_headers()
                self.wfile.write(body)

            def _act(self, fn, name):
                # A custom header can't be set by an <img>/link, so a random web
                # page can't start or stop the mic behind the operator's back.
                if self.headers.get("X-Dictate") != "1":
                    return self._json({"ok": False, "error": "missing X-Dictate header"}, 403)
                fn()
                return self._json({"ok": True, "action": name})

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self._cors()
                self.end_headers()

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/state":
                    return self._json(outer.get_state())
                if path == "/toggle":
                    return self._act(outer.on_toggle, "toggle")
                if path == "/start":
                    return self._act(outer.on_start, "start")
                if path == "/stop":
                    return self._act(outer.on_stop, "stop")
                if path == "/show":
                    return self._act(outer.on_show, "show")
                if path == "/quit":
                    return self._act(outer.on_quit, "quit")
                return self._json({"error": "not found"}, 404)

            def do_POST(self):
                return self.do_GET()

        self._httpd = ThreadingHTTPServer(("127.0.0.1", CTRL_PORT), H)
        threading.Thread(target=self._httpd.serve_forever, daemon=True, name="control").start()

    def stop(self):
        try:
            self._httpd.shutdown()
        except Exception:
            pass


# ------------------------------------------------------------------- speech
class SpeechHost:
    def __init__(self, browser: str | None = None,
                 on_ready=None, on_state=None, on_result=None,
                 on_error=None, on_event=None, on_mics=None):
        self.browser = browser or find_browser()
        self.on_ready = on_ready or (lambda *a: None)
        self.on_state = on_state or (lambda *a: None)
        self.on_result = on_result or (lambda *a: None)
        self.on_error = on_error or (lambda *a: None)
        self.on_event = on_event or (lambda *a: None)
        self.on_mics = on_mics or (lambda *a: None)

        self._client = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_ready = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._stopping = False
        self._last_seen = time.time()
        self._last_launch = 0.0
        self._want_listen = False
        self._want_lang = "auto"           # Auto detect (Hindi / English) default
        self._want_vad = False
        self._want_mic = ""
        self._want_mics = False
        self._bind_failed = False

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._httpd = _serve_page()
        threading.Thread(target=self._asyncio_thread, daemon=True, name="speech-ws").start()
        self._loop_ready.wait(5)
        self._launch_browser()
        threading.Thread(target=self._watchdog, daemon=True, name="speech-watchdog").start()

    def _asyncio_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop

        async def main():
            async with websockets.serve(self._ws_handler, "127.0.0.1", WS_PORT, max_size=None,
                                        ping_interval=None):
                self._loop_ready.set()
                await asyncio.Event().wait()

        try:
            loop.run_until_complete(main())
        except Exception:
            # Port already bound by another instance: this host can never receive
            # the page, so it must never restart the shared browser either.
            self._bind_failed = True
            self._loop_ready.set()
            log.exception("ws loop died")

    async def _ws_handler(self, ws):
        self._client = ws
        self._last_seen = time.time()
        log.info("speech page connected")
        try:
            async for raw in ws:
                self._last_seen = time.time()
                try:
                    m = json.loads(raw)
                except Exception:
                    continue
                t = m.get("type")
                if t == "ready":
                    self.on_ready(bool(m.get("hasSR")))
                    if self._want_listen:
                        await ws.send(json.dumps(self._start_payload()))
                    if self._want_mics:
                        self._want_mics = False
                        await ws.send(json.dumps({"cmd": "listMics"}))
                elif t == "result":
                    self.on_result(m.get("final", ""), m.get("interim", ""))
                elif t == "state":
                    self.on_state(bool(m.get("listening")))
                elif t == "error":
                    self.on_error(m.get("error", "unknown"))
                elif t == "event":
                    self.on_event(m.get("name", ""))
                elif t == "mics":
                    self.on_mics(m.get("devices", []))
        except Exception:
            pass
        finally:
            if self._client is ws:
                self._client = None
            log.info("speech page disconnected")

    # ---------------------------------------------------------------- chrome
    def _launch_browser(self) -> None:
        if self._bind_failed:
            return
        if not self.browser:
            log.error("no Chrome/Edge found")
            self.on_error("no browser")
            return
        if self._proc is not None and self._proc.poll() is None:
            return
        url = f"http://127.0.0.1:{HTTP_PORT}/speech.html"
        args = [
            self.browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir()}",
            "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-default-apps",
            "--disable-sync",
            "--disable-translate",
            "--do-not-de-elevate",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
            "--window-size=300,140",
            "--window-position=-32000,-32000",
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._last_launch = time.time()
            self._proc = subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            log.info("browser launched pid=%s", self._proc.pid)
            try:
                from .winutil import hide_chrome_windows_async
                hide_chrome_windows_async(self._proc.pid, title=SPEECH_WINDOW_TITLE)
            except Exception:
                log.debug("taskbar hide watcher failed", exc_info=True)
        except Exception as e:
            log.exception("browser launch failed")
            self.on_error(f"browser: {e}")

    def _watchdog(self) -> None:
        # Ground truth is the page's websocket, not the launcher process: Chrome's
        # launcher can exit after handing off to the real browser process.
        while not self._stopping:
            time.sleep(2.0)
            if self._stopping or self._bind_failed:
                return
            if time.time() - self._last_launch < 4.0:
                continue
            stale = self._client is None and (time.time() - self._last_seen) > 8.0
            if stale:
                log.info("restarting browser (stale page)")
                _close_speech_windows()
                if self._proc is not None and self._proc.poll() is None:
                    try:
                        self._proc.terminate()
                    except Exception:
                        pass
                self._last_seen = time.time()
                self._launch_browser()

    # ---------------------------------------------------------------- public
    def send(self, obj: dict) -> None:
        loop, ws = self._loop, self._client
        if loop is None or ws is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(ws.send(json.dumps(obj)), loop)
        except Exception:
            pass

    def ensure_client(self, timeout: float = 6.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self._client is not None:
                return True
            if self._last_launch == 0.0:
                self._launch_browser()
            time.sleep(0.1)
        return self._client is not None

    def _start_payload(self) -> dict:
        return {
            "cmd": "start",
            "lang": self._want_lang,
            "vad": bool(self._want_vad),
            "mic": self._want_mic or "",
        }

    def start_listening(self, lang: str, vad: bool | None = None, mic: str | None = None) -> bool:
        self._want_listen = True
        self._want_lang = lang
        if vad is not None:
            self._want_vad = bool(vad)
        if mic is not None:
            self._want_mic = mic or ""
        if self._client is not None:
            self.send(self._start_payload())
            return True
        # page not connected yet — wait in a background thread so the UI never blocks
        threading.Thread(target=self._deferred_start, daemon=True, name="speech-deferred").start()
        return True

    def _deferred_start(self) -> None:
        if self.ensure_client(timeout=8.0) and self._want_listen:
            self.send(self._start_payload())

    def stop_listening(self) -> None:
        self._want_listen = False
        self.send({"cmd": "stop"})

    def set_language(self, lang: str) -> None:
        self._want_lang = lang
        self.send({"cmd": "setLang", "lang": lang})

    def set_vad(self, enabled: bool) -> None:
        self._want_vad = bool(enabled)
        self.send({"cmd": "setVad", "vad": bool(enabled)})

    def set_mic(self, device: str) -> None:
        self._want_mic = device or ""
        self.send({"cmd": "setMic", "mic": self._want_mic})

    def request_mics(self) -> None:
        if self._client is not None:
            self.send({"cmd": "listMics"})
        else:
            self._want_mics = True

    def shutdown(self) -> None:
        self._stopping = True
        try:
            self.send({"cmd": "stop"})
        except Exception:
            pass
        if not self._bind_failed:
            _close_speech_windows()
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
            except Exception:
                pass
