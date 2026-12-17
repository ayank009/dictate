"""ChatGPT website dictation — drives chatgpt.com's own mic in a hidden Chrome.

No API key: the hidden Chrome runs on its own persistent profile
(%LOCALAPPDATA%\\dictate\\chatgpt-profile) that is signed in once from
Settings > ChatGPT > Login.  A session thread clicks the composer's dictation
button, polls the composer text every 250 ms and emits only the newly
appended delta, so dictate types the same words the website heard.

DOM selectors are heuristics (contenteditable #prompt-textarea + the
data-testid="composer-speech-button" mic button) and the live site could not
be reached from the build bench — the flow is verified against a local mock
page with the same structure.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import subprocess
import threading
import time
from urllib.parse import urlsplit

from websockets.sync.client import connect

from .paths import chatgpt_profile_dir
from .speech import find_browser

log = logging.getLogger("dictate.webdict")

MSG_LOGIN = "ChatGPT login needed — Settings › ChatGPT › Login"
MSG_NO_BUTTON = "ChatGPT dictation button not found — update dictate"
MSG_NO_BROWSER = "Chrome / Edge not found — install Chrome for ChatGPT dictation"
MSG_OFFLINE = "ChatGPT window not reachable — try again"

_OFFSCREEN = (-32000, -32000, 520, 720)
_ONSCREEN = (120, 100, 520, 720)

# ---------------------------------------------------------------- page probes
# One expression returns everything the session loop needs, so a poll is a
# single Runtime.evaluate round trip (~1 ms over localhost CDP).
_JS_STATE = r"""
(() => {
  const q = (s) => document.querySelector(s);
  const composer = q('#prompt-textarea')
      || q('div[contenteditable="true"][role="textbox"]')
      || q('div.ProseMirror[contenteditable="true"]');
  const btn = q('button[data-testid="composer-speech-button"]')
      || q('button[aria-label*="dictat" i]')
      || q('button[aria-label*="voice" i]');
  const label = btn ? String(btn.getAttribute('aria-label') || btn.textContent || '').trim() : '';
  const low = label.toLowerCase();
  const active = !!btn && (btn.getAttribute('aria-pressed') === 'true'
      || btn.hasAttribute('data-active')
      || low.indexOf('stop') >= 0
      || low.indexOf('listening') >= 0);
  let buttons = [];
  if (!btn) {
    buttons = Array.from(document.querySelectorAll('button'))
      .map(b => String(b.getAttribute('aria-label') || b.textContent || '').trim())
      .filter(Boolean).slice(0, 24);
  }
  return {
    composer: !!composer,
    text: composer ? String(composer.innerText || '') : '',
    button: !!btn,
    label: label,
    active: active,
    url: String(location.href),
    buttons: buttons
  };
})()
"""

_JS_CLICK = r"""
(() => {
  const btn = document.querySelector('button[data-testid="composer-speech-button"]')
      || document.querySelector('button[aria-label*="dictat" i]')
      || document.querySelector('button[aria-label*="voice" i]');
  if (!btn) return false;
  const composer = document.querySelector('#prompt-textarea')
      || document.querySelector('div[contenteditable="true"][role="textbox"]')
      || document.querySelector('div.ProseMirror[contenteditable="true"]');
  if (composer && composer.focus) { try { composer.focus(); } catch (e) {} }
  btn.click();
  return true;
})()
"""

_JS_CLEAR = r"""
(() => {
  const composer = document.querySelector('#prompt-textarea')
      || document.querySelector('div[contenteditable="true"][role="textbox"]')
      || document.querySelector('div.ProseMirror[contenteditable="true"]');
  if (!composer) return false;
  try { composer.focus(); } catch (e) {}
  try {
    const sel = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(composer);
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand('delete');
  } catch (e) {}
  return true;
})()
"""


class WebDictError(Exception):
    """A short, operator-readable dictation failure."""


def _norm(text: str) -> str:
    """Composer innerText normalized: CRLF -> LF, trailing newlines dropped
    (an empty contenteditable reports '\\n' after its <br> placeholder)."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def _delta(prev: str, cur: str) -> tuple[str, str]:
    """Appended text between two polls + the new baseline."""
    if cur.startswith(prev):
        return cur[len(prev):], cur
    if prev.startswith(cur):
        return "", cur
    n = 0
    m = min(len(prev), len(cur))
    while n < m and prev[n] == cur[n]:
        n += 1
    return cur[n:], cur


# ---------------------------------------------------------------------- cdp
class _Cdp:
    """Minimal Chrome DevTools Protocol client over a sync websocket."""

    def __init__(self, ws_url: str, timeout: float = 5.0):
        # legacy=True keeps a long-lived sync connection without the context
        # manager wrapper the 17.x client prefers for one-shot sessions.
        self._ws = connect(ws_url, max_size=None, open_timeout=timeout, legacy=True)
        self._id = 0
        self._lock = threading.Lock()

    def call(self, method: str, params: dict | None = None, timeout: float = 5.0) -> dict:
        with self._lock:
            self._id += 1
            mid = self._id
            try:
                self._ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
                end = time.monotonic() + timeout
                while True:
                    left = end - time.monotonic()
                    if left <= 0:
                        raise TimeoutError(method)
                    msg = json.loads(self._ws.recv(timeout=left))
                    if msg.get("id") == mid:
                        break
            except TimeoutError:
                raise
            except Exception as e:
                raise WebDictError(f"ChatGPT window connection lost ({e.__class__.__name__})") from e
            if "error" in msg:
                err = msg["error"]
                detail = err.get("message") if isinstance(err, dict) else str(err)
                raise WebDictError(str(detail)[:180])
            return msg.get("result") or {}

    def evaluate(self, expression: str, timeout: float = 5.0):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            timeout=timeout,
        )
        if res.get("exceptionDetails"):
            d = res["exceptionDetails"]
            text = (d.get("exception") or {}).get("description") or d.get("text") or "script error"
            raise WebDictError(str(text)[:180])
        return (res.get("result") or {}).get("value")

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass


# ------------------------------------------------------------------ driver
class ChatGPTWeb:
    """Drives chatgpt.com dictation in a hidden, persistent Chrome profile.

    Callbacks fire on worker threads:
      on_text(chunk)     appended text delta
      on_error(message)  short operator-readable failure
      on_done()          session finished (always fires after stop/error)
      on_listening(bool) website mic clicked on / session ended
    """

    DEFAULT_URL = "https://chatgpt.com/"
    DEFAULT_PORT = 9223

    def __init__(self, browser: str | None = None, url: str | None = None,
                 port: int = 0, profile_dir=None,
                 on_text=None, on_error=None, on_done=None, on_listening=None):
        self.browser = browser or find_browser()
        self.url = url or self.DEFAULT_URL
        self.port = int(port or 0) or self.DEFAULT_PORT
        self.profile_dir = str(profile_dir or chatgpt_profile_dir())
        self.on_text = on_text or (lambda *a: None)
        self.on_error = on_error or (lambda *a: None)
        self.on_done = on_done or (lambda *a: None)
        self.on_listening = on_listening or (lambda *a: None)

        self._proc: subprocess.Popen | None = None
        self._launch_lock = threading.Lock()
        self._stop = threading.Event()
        self._login_stop = threading.Event()
        self._shutdown = False
        self._thread: threading.Thread | None = None
        self._login_thread: threading.Thread | None = None

    # ----------------------------------------------------------- http (cdp port)
    def _get_json(self, path: str, timeout: float = 1.5):
        # http.client talks straight to 127.0.0.1 — urllib would route the
        # localhost call through a system proxy on machines that set one.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            data = resp.read()
            if resp.status != 200:
                raise WebDictError(f"CDP HTTP {resp.status}")
            return json.loads(data.decode("utf-8"))
        finally:
            conn.close()

    def _port_alive(self, timeout: float = 0.5) -> bool:
        try:
            self._get_json("/json/version", timeout=timeout)
            return True
        except Exception:
            return False

    def _pick_page(self, targets: list) -> dict | None:
        pages = [t for t in targets if t.get("type") == "page"]
        host = urlsplit(self.url).netloc
        if host:
            for t in pages:
                if host in (t.get("url") or ""):
                    return t
        # dedicated profile: the only real page is the app window, even after
        # the site navigates (auth -> chat, or a file:// mock in the tests)
        for t in pages:
            if (t.get("url") or "").startswith(("http://", "https://", "file://")):
                return t
        return pages[0] if pages else None

    # --------------------------------------------------------------- browser
    def _ensure_browser(self, timeout: float = 15.0) -> None:
        if self._port_alive(timeout=0.5):
            return
        if not self.browser:
            raise WebDictError(MSG_NO_BROWSER)
        with self._launch_lock:
            if self._port_alive(timeout=0.5):
                return
            os.makedirs(self.profile_dir, exist_ok=True)
            args = [
                self.browser,
                # stop Chrome from relaunching de-elevated (breaks the CDP port
                # when dictate or a test runner is elevated), then the CDP port
                # itself — Chrome 136+ only honours it on a custom --user-data-dir
                "--do-not-de-elevate",
                f"--remote-debugging-port={self.port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={self.profile_dir}",
                f"--app={self.url}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-default-apps",
                "--disable-sync",
                "--disable-translate",
                "--disable-features=Translate,MediaRouter",
                # offscreen windows get timer-throttled and renderer-backgrounded
                # by default — keep the page fully live while hidden
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                # auto-grant the mic permission prompt so dictation starts headless
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
                "--window-size=520,720",
                "--window-position=-32000,-32000",
            ]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                self._proc = subprocess.Popen(
                    args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=flags,
                )
            except Exception as e:
                log.exception("chatgpt chrome launch failed")
                raise WebDictError(MSG_NO_BROWSER) from e
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if self._port_alive(timeout=0.5):
                    return
                time.sleep(0.2)
            raise WebDictError(MSG_OFFLINE)

    def _page_cdp(self, timeout: float = 8.0, launch: bool = True) -> _Cdp:
        if launch:
            self._ensure_browser(timeout=max(timeout, 8.0))
        elif not self._port_alive(timeout=0.5):
            raise WebDictError(MSG_OFFLINE)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                targets = self._get_json("/json/list")
            except Exception:
                time.sleep(0.25)
                continue
            t = self._pick_page(targets)
            ws_url = t.get("webSocketDebuggerUrl") if t else None
            if ws_url:
                try:
                    return _Cdp(ws_url)
                except Exception as e:
                    log.debug("cdp connect failed: %s", e)
            time.sleep(0.25)
        raise WebDictError(MSG_OFFLINE)

    def _state(self, cdp: _Cdp) -> dict:
        val = cdp.evaluate(_JS_STATE)
        return val if isinstance(val, dict) else {}

    def _click(self, cdp: _Cdp) -> bool:
        return bool(cdp.evaluate(_JS_CLICK))

    def _clear(self, cdp: _Cdp) -> None:
        try:
            cdp.evaluate(_JS_CLEAR)
        except WebDictError:
            pass
        try:
            st = self._state(cdp)
        except WebDictError:
            return
        if not _norm(st.get("text") or ""):
            return
        # fallback when execCommand is blocked: real Ctrl+A then Backspace
        # delivered as trusted input events through CDP
        try:
            for typ in ("rawKeyDown", "keyUp"):
                cdp.call("Input.dispatchKeyEvent", {
                    "type": typ, "modifiers": 2, "key": "a", "code": "KeyA",
                    "windowsVirtualKeyCode": 65, "nativeVirtualKeyCode": 65,
                })
            for typ in ("rawKeyDown", "keyUp"):
                cdp.call("Input.dispatchKeyEvent", {
                    "type": typ, "key": "Backspace", "code": "Backspace",
                    "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8,
                })
        except Exception as e:
            log.debug("clear fallback failed: %s", e)

    def _move_window(self, cdp: _Cdp, rect: tuple | None) -> None:
        win = cdp.call("Browser.getWindowForTarget", {})
        wid = win["windowId"]
        # a minimized / maximized window rejects new bounds until set 'normal'
        cdp.call("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "normal"}})
        left, top, width, height = rect or _OFFSCREEN
        cdp.call("Browser.setWindowBounds", {
            "windowId": wid,
            "bounds": {"left": left, "top": top, "width": width, "height": height},
        })
        if rect is not None:
            try:
                cdp.call("Page.bringToFront", {})
            except WebDictError:
                pass

    # ---------------------------------------------------------------- public
    def status(self) -> str:
        """'ready' (logged in) | 'need_login' | 'no_browser' | 'offline'."""
        if not self.browser:
            return "no_browser"
        try:
            cdp = self._page_cdp(timeout=10.0)
        except WebDictError as e:
            return "no_browser" if str(e) == MSG_NO_BROWSER else "offline"
        try:
            st = self._state(cdp)
            return "ready" if st.get("composer") else "need_login"
        except WebDictError:
            return "offline"
        finally:
            cdp.close()

    def open_login(self, on_state=None) -> None:
        """Bring the hidden ChatGPT window on screen so the operator can sign in
        once; a poll thread moves it back offscreen the moment login lands."""
        cb = on_state or (lambda *_: None)
        if not self.browser:
            cb("no_browser")
            return
        try:
            cdp = self._page_cdp(timeout=10.0)
        except WebDictError as e:
            cb("no_browser" if str(e) == MSG_NO_BROWSER else "offline")
            return
        try:
            st = self._state(cdp)
            if st.get("composer"):
                try:
                    self._move_window(cdp, None)
                except Exception:
                    pass
                cb("ready")
                return
            try:
                self._move_window(cdp, _ONSCREEN)
            except Exception as e:
                log.warning("login window move failed: %s", e)
            cb("need_login")
        except WebDictError as e:
            log.warning("chatgpt login probe failed: %s", e)
            cb("offline")
            return
        finally:
            cdp.close()
        if self._login_thread is not None and self._login_thread.is_alive():
            return
        self._login_stop.clear()
        self._login_thread = threading.Thread(
            target=self._login_poll, args=(cb,), daemon=True, name="chatgpt-login",
        )
        self._login_thread.start()

    def _login_poll(self, cb) -> None:
        while not self._login_stop.wait(2.0) and not self._shutdown:
            try:
                # launch=False: if the operator closed the login window, report
                # need_login instead of silently relaunching it offscreen
                cdp = self._page_cdp(timeout=4.0, launch=False)
            except WebDictError:
                if not self._shutdown:
                    cb("need_login")
                return
            try:
                st = self._state(cdp)
                if st.get("composer"):
                    try:
                        self._move_window(cdp, None)
                    except Exception:
                        pass
                    cb("ready")
                    return
            except WebDictError:
                pass
            finally:
                cdp.close()
            if not self._shutdown:
                cb("need_login")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._session, daemon=True, name="chatgpt-session")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def shutdown(self) -> None:
        self._shutdown = True
        self._stop.set()
        self._login_stop.set()
        try:
            ver = self._get_json("/json/version", timeout=1.0)
        except Exception:
            ver = None
        if ver and ver.get("webSocketDebuggerUrl"):
            try:
                bws = _Cdp(ver["webSocketDebuggerUrl"])
                try:
                    bws.call("Browser.close", timeout=2.0)
                except Exception:
                    pass
                bws.close()
            except Exception:
                pass
        proc = self._proc
        self._proc = None
        if proc is not None:
            end = time.monotonic() + 3.0
            while time.monotonic() < end and proc.poll() is None:
                time.sleep(0.1)
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass

    # --------------------------------------------------------------- session
    def _emit(self, cb, *args) -> None:
        try:
            cb(*args)
        except Exception:
            log.exception("webdict callback failed")

    def _session(self) -> None:
        cdp: _Cdp | None = None
        try:
            cdp = self._page_cdp(timeout=10.0)
            st = self._state(cdp)
            if not st.get("composer"):
                raise WebDictError(MSG_LOGIN)
            if not st.get("button"):
                labels = [b for b in (st.get("buttons") or []) if b]
                extra = (" — buttons: " + " | ".join(labels[:8])) if labels else ""
                raise WebDictError(MSG_NO_BUTTON + extra)
            # clean slate: leftover draft text would pollute the delta baseline
            self._clear(cdp)
            st = self._state(cdp)
            if st.get("active"):
                self._click(cdp)
                time.sleep(0.35)
            if self._stop.is_set():
                return
            start_label = str(self._state(cdp).get("label") or "")
            if not self._click(cdp):
                raise WebDictError(MSG_NO_BUTTON)
            self._emit(self.on_listening, True)
            prev = _norm(str(self._state(cdp).get("text") or ""))

            while not self._stop.wait(0.25):
                st = self._state(cdp)
                if not st.get("composer"):
                    raise WebDictError(MSG_LOGIN)
                cur = _norm(str(st.get("text") or ""))
                delta, prev = _delta(prev, cur)
                if delta:
                    self._emit(self.on_text, delta)

            # stop pressed — let the site flush its last words, then turn the
            # website mic off if the button shows it is still running
            time.sleep(0.2)
            st = self._state(cdp)
            cur = _norm(str(st.get("text") or ""))
            delta, prev = _delta(prev, cur)
            if delta:
                self._emit(self.on_text, delta)
            if st.get("button") and (
                st.get("active") or str(st.get("label") or "") != start_label or prev
            ):
                self._click(cdp)
                time.sleep(0.45)
                st = self._state(cdp)
                cur = _norm(str(st.get("text") or ""))
                delta, prev = _delta(prev, cur)
                if delta:
                    self._emit(self.on_text, delta)
            self._clear(cdp)
        except WebDictError as e:
            self._emit(self.on_error, str(e))
        except Exception as e:
            log.exception("chatgpt session crashed")
            self._emit(self.on_error, f"ChatGPT dictation failed — {e.__class__.__name__}")
        finally:
            if cdp is not None:
                cdp.close()
            self._emit(self.on_listening, False)
            self._emit(self.on_done)
