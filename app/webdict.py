"""Website dictation — drives a site's own mic button in a hidden Chrome.

Three key-free engines, one per website:
  chatgpt  chatgpt.com   CDP port 9223  profile chatgpt-profile
  gemini   gemini.google.com  CDP 9224  profile gemini-profile
  claude   claude.ai     CDP port 9225  profile claude-profile

No API key: each engine's hidden Chrome runs on its own persistent profile
(%LOCALAPPDATA%\\dictate\\{engine}-profile) that is signed in once from
Settings › <site> › Login.  A session thread clicks the composer's dictation
button, polls the composer text every 250 ms and emits only the newly appended
delta, so dictate types the same words the website heard.

DOM selectors live in SITES — heuristics verified against live chatgpt.com
(2026-12) and public fixtures for Gemini / Claude (2026-03 / 2026-11); every
engine's flow is verified against a local mock page with the same DOM shape.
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

from .paths import web_profile_dir
from .speech import find_browser

log = logging.getLogger("dictate.webdict")

# --------------------------------------------------------------- site table
# Each site: name (short, used in UI messages), url, cdp port, chrome profile
# folder, env prefix for test-bench overrides, and selector lists.
#
#   composer  first match is the editable input; its text is the transcript
#   mic       the dictation toggle button (skips labels in `skip`)
#   stop      explicit stop/cancel buttons shown only while dictating
#   submit    "Submit dictation" — proves dictation is active, NEVER clicked
#             (clicking it would send the prompt to the website)
#   skip      aria-label substrings rejected for mic/stop picks (Claude has
#             "Dictation options" + "Use voice mode"; ChatGPT has "Start Voice")
SITES: dict[str, dict] = {
    "chatgpt": {
        "name": "ChatGPT",
        "url": "https://chatgpt.com/",
        "port": 9223,
        "profile": "chatgpt-profile",
        "env": "DICTATE_CHATGPT",
        "composer": [
            "#prompt-textarea",
            'div.ProseMirror[contenteditable="true"][role="textbox"][aria-label="Ask ChatGPT"]',
            'form[data-chatgpt-composer] .ProseMirror[contenteditable="true"]',
            'div[contenteditable="true"][role="textbox"]',
            'div.ProseMirror[contenteditable="true"]',
        ],
        "mic": [
            'button[data-testid="composer-speech-button"]',
            'button[aria-label="Dictate"]',
            'button[aria-label="Start dictation"]',
            'button[aria-label="Dictate button"]',
            'button[aria-label*="dictat" i]',
        ],
        "stop": [
            'button[aria-label*="stop dictation" i]',
            'button[aria-label*="cancel dictation" i]',
            'button[aria-label*="stop listening" i]',
        ],
        "submit": ['button[aria-label*="submit dictation" i]'],
        "skip": ["submit", "options", "start voice", "voice mode"],
    },
    "gemini": {
        "name": "Gemini",
        "url": "https://gemini.google.com/app",
        "port": 9224,
        "profile": "gemini-profile",
        "env": "DICTATE_GEMINI",
        "composer": [
            '[aria-label="Enter a prompt for Gemini"]',
            'rich-textarea .ql-editor[contenteditable="true"]',
            'div.ql-editor[contenteditable="true"]',
            'div[contenteditable="true"][role="textbox"]',
            'div[contenteditable="true"]',
        ],
        "mic": [
            'button[data-node-type="speech_dictation_mic_button"]',
            'button[aria-label="Microphone"]',
            'button[aria-label*="microphone" i]',
            'button[aria-label*="dictat" i]',
        ],
        "stop": [
            'button[data-node-type="speech_dictation_mic_button"][aria-label*="stop" i]',
            'button[aria-label*="stop dictation" i]',
            'button[aria-label*="stop listening" i]',
            'button[aria-label*="cancel dictation" i]',
        ],
        "submit": ['button[aria-label*="submit dictation" i]'],
        "skip": ["submit", "options", "start voice", "voice mode"],
    },
    "claude": {
        "name": "Claude",
        "url": "https://claude.ai/new",
        "port": 9225,
        "profile": "claude-profile",
        "env": "DICTATE_CLAUDE",
        "composer": [
            'div.ProseMirror[contenteditable="true"][role="textbox"][aria-label="Write your prompt to Claude"]',
            'div.ProseMirror[contenteditable="true"][role="textbox"]',
            'div[contenteditable="true"][role="textbox"]',
            'div.ProseMirror[contenteditable="true"]',
        ],
        "mic": [
            'button[aria-label="Dictation"]',
            'button[aria-label="Start dictation"]',
            'button[aria-label*="dictat" i]',
        ],
        "stop": [
            'button[aria-label*="stop dictation" i]',
            'button[aria-label*="stop listening" i]',
            'button[aria-label*="cancel dictation" i]',
        ],
        "submit": ['button[aria-label*="submit dictation" i]'],
        "skip": ["submit", "options", "start voice", "voice mode"],
    },
}

# chatgpt messages kept as module constants for the v1.4 test bench
MSG_LOGIN = "ChatGPT login needed — Settings › ChatGPT › Login"
MSG_NO_BUTTON = "ChatGPT dictation button not found — update dictate"
MSG_NO_BROWSER = "Chrome / Edge not found — install Chrome for ChatGPT dictation"
MSG_OFFLINE = "ChatGPT window not reachable — try again"

_OFFSCREEN = (-32000, -32000, 520, 720)
_ONSCREEN = (120, 100, 520, 720)

# ---------------------------------------------------------------- page probes
# One expression returns everything the session loop needs, so a poll is a
# single Runtime.evaluate round trip (~1 ms over localhost CDP).  The selector
# lists are baked in per site by _build_js().
_PICKER_JS = r"""
  const findEl = (sels, skip) => {
    for (const s of sels) {
      let nodes = [];
      try { nodes = document.querySelectorAll(s); } catch (e) { continue; }
      for (const el of nodes) {
        const txt = String(el.getAttribute('aria-label') || el.textContent || '').trim();
        const low = txt.toLowerCase();
        if (skip && skip.some(w => low.indexOf(w) >= 0)) continue;
        return el;
      }
    }
    return null;
  };
"""

_STATE_TMPL = r"""
(() => {
  const COMPOSER = __COMPOSER__;
  const MIC = __MIC__;
  const STOP = __STOP__;
  const SUBMIT = __SUBMIT__;
  const SKIP = __SKIP__;
__PICKER__
  const composer = findEl(COMPOSER, null);
  const stopBtn = findEl(STOP, SKIP);
  const micBtn = findEl(MIC, SKIP);
  const submitBtn = findEl(SUBMIT, null);
  let label = '';
  let active = false;
  if (stopBtn) {
    label = String(stopBtn.getAttribute('aria-label') || stopBtn.textContent || '').trim();
    active = true;
  } else if (micBtn) {
    label = String(micBtn.getAttribute('aria-label') || micBtn.textContent || '').trim();
    const low = label.toLowerCase();
    active = micBtn.getAttribute('aria-pressed') === 'true'
        || micBtn.hasAttribute('data-active')
        || low.indexOf('stop') >= 0
        || low.indexOf('cancel') >= 0
        || low.indexOf('listening') >= 0;
  }
  if (submitBtn) active = true;
  const hasButton = !!(stopBtn || micBtn || submitBtn);
  let buttons = [];
  if (!hasButton) {
    buttons = Array.from(document.querySelectorAll('button'))
      .map(b => String(b.getAttribute('aria-label') || b.textContent || '').trim())
      .filter(Boolean).slice(0, 24);
  }
  let login = !!document.querySelector(
    'input[type="password"], input[type="email"], ' +
    'input[autocomplete="username"], input[name="username"]'
  );
  if (!login) {
    try {
      login = Array.from(document.querySelectorAll('button, a')).some(el => {
        const t = String(el.getAttribute('aria-label') || el.textContent || '')
          .trim().toLowerCase();
        return t === 'log in' || t === 'login' || t === 'sign in' || t === 'sign up';
      });
    } catch (e) {}
  }
  return {
    composer: !!composer,
    text: composer ? String(composer.innerText || '') : '',
    button: hasButton,
    label: label,
    active: active,
    url: String(location.href),
    buttons: buttons,
    login: login
  };
})()
"""

_CLICK_TMPL = r"""
(() => {
  const COMPOSER = __COMPOSER__;
  const MIC = __MIC__;
  const SKIP = __SKIP__;
__PICKER__
  const btn = findEl(MIC, SKIP);
  if (!btn) return false;
  const composer = findEl(COMPOSER, null);
  if (composer && composer.focus) { try { composer.focus(); } catch (e) {} }
  btn.click();
  return true;
})()
"""

# stop only: explicit stop/cancel button, else the mic toggle.  "Submit
# dictation" is excluded by SKIP and never matched here, so this can never
# send the dictated text as a chat message.
_STOP_TMPL = r"""
(() => {
  const MIC = __MIC__;
  const STOP = __STOP__;
  const SKIP = __SKIP__;
__PICKER__
  const stop = findEl(STOP, SKIP);
  if (stop) { stop.click(); return true; }
  const mic = findEl(MIC, SKIP);
  if (mic) { mic.click(); return true; }
  return false;
})()
"""

_CLEAR_TMPL = r"""
(() => {
  const COMPOSER = __COMPOSER__;
__PICKER__
  const composer = findEl(COMPOSER, null);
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


def _build_js(cfg: dict) -> dict[str, str]:
    def sub(tmpl: str) -> str:
        out = tmpl.replace("__PICKER__", _PICKER_JS)
        out = out.replace("__COMPOSER__", json.dumps(cfg["composer"]))
        out = out.replace("__MIC__", json.dumps(cfg["mic"]))
        out = out.replace("__STOP__", json.dumps(cfg["stop"]))
        out = out.replace("__SUBMIT__", json.dumps(cfg["submit"]))
        out = out.replace("__SKIP__", json.dumps(cfg["skip"]))
        return out

    return {
        "state": sub(_STATE_TMPL),
        "click": sub(_CLICK_TMPL),
        "stop": sub(_STOP_TMPL),
        "clear": sub(_CLEAR_TMPL),
    }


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

    def __init__(self, ws_url: str, timeout: float = 5.0, label: str = "ChatGPT"):
        # legacy=True keeps a long-lived sync connection without the context
        # manager wrapper the 17.x client prefers for one-shot sessions.
        self._ws = connect(ws_url, max_size=None, open_timeout=timeout, legacy=True)
        self._id = 0
        self._lock = threading.Lock()
        self._label = label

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
                raise WebDictError(
                    f"{self._label} window connection lost ({e.__class__.__name__})"
                ) from e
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
class SiteWeb:
    """Drives one website's dictation in a hidden, persistent Chrome profile.

    Callbacks fire on worker threads:
      on_text(chunk)     appended text delta
      on_error(message)  short operator-readable failure
      on_done()          session finished (always fires after stop/error)
      on_listening(bool) website mic clicked on / session ended
    """

    def __init__(self, site: str = "chatgpt", *, browser: str | None = None,
                 url: str | None = None, port: int = 0, profile_dir=None,
                 on_text=None, on_error=None, on_done=None, on_listening=None):
        if site not in SITES:
            site = "chatgpt"
        self.site = site
        self._site_cfg = SITES[site]
        self.name = self._site_cfg["name"]
        self.browser = browser or find_browser()
        self.url = url or self._site_cfg["url"]
        self.port = int(port or 0) or self._site_cfg["port"]
        self.profile_dir = str(profile_dir or web_profile_dir(site))
        self.on_text = on_text or (lambda *a: None)
        self.on_error = on_error or (lambda *a: None)
        self.on_done = on_done or (lambda *a: None)
        self.on_listening = on_listening or (lambda *a: None)

        self.msg_login = f"{self.name} login needed — Settings › {self.name} › Login"
        self.msg_no_button = f"{self.name} dictation button not found — update dictate"
        self.msg_no_browser = f"Chrome / Edge not found — install Chrome for {self.name} dictation"
        self.msg_offline = f"{self.name} window not reachable — try again"
        self._js = _build_js(self._site_cfg)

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
            raise WebDictError(self.msg_no_browser)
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
                try:
                    from .winutil import hide_chrome_windows_async
                    hide_chrome_windows_async(self._proc.pid)
                except Exception:
                    log.debug("taskbar hide watcher failed", exc_info=True)
            except Exception as e:
                log.exception("%s chrome launch failed", self.site)
                raise WebDictError(self.msg_no_browser) from e
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if self._port_alive(timeout=0.5):
                    return
                time.sleep(0.2)
            raise WebDictError(self.msg_offline)

    def _page_cdp(self, timeout: float = 8.0, launch: bool = True) -> _Cdp:
        if launch:
            self._ensure_browser(timeout=max(timeout, 8.0))
        elif not self._port_alive(timeout=0.5):
            raise WebDictError(self.msg_offline)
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
                    return _Cdp(ws_url, label=self.name)
                except Exception as e:
                    log.debug("cdp connect failed: %s", e)
            time.sleep(0.25)
        raise WebDictError(self.msg_offline)

    def _state(self, cdp: _Cdp) -> dict:
        val = cdp.evaluate(self._js["state"])
        return val if isinstance(val, dict) else {}

    def _await_state(self, cdp: _Cdp, timeout: float = 10.0,
                     settle: float = 4.0) -> dict:
        """Read page state, waiting out the fresh-launch load race.

        A just-launched Chrome answers CDP before the --app navigation commits
        (about:blank, no composer) and the SPA mounts its composer ~2 s after
        the URL changes.  Poll until the composer or a login form appears; once
        a real page has been sitting with neither for `settle` seconds, accept
        it as logged out.  chrome-error pages return as-is (offline).
        """
        end = time.monotonic() + timeout
        real_since: float | None = None
        st: dict = {}
        while True:
            st = self._state(cdp)
            url = str(st.get("url") or "")
            if st.get("composer") or st.get("login"):
                return st
            now = time.monotonic()
            if url and not url.startswith("about:"):
                if url.startswith("chrome-error:"):
                    return st
                if real_since is None:
                    real_since = now
                if now - real_since >= settle:
                    return st
            if now >= end:
                return st
            time.sleep(0.25)

    def _click(self, cdp: _Cdp) -> bool:
        return bool(cdp.evaluate(self._js["click"]))

    def _click_stop(self, cdp: _Cdp) -> bool:
        return bool(cdp.evaluate(self._js["stop"]))

    def _clear(self, cdp: _Cdp) -> None:
        try:
            cdp.evaluate(self._js["clear"])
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
            return "no_browser" if str(e) == self.msg_no_browser else "offline"
        try:
            st = self._await_state(cdp)
            if st.get("composer"):
                return "ready"
            url = str(st.get("url") or "")
            if url.startswith(("about:", "chrome-error:")):
                return "offline"
            return "need_login"
        except WebDictError:
            return "offline"
        finally:
            cdp.close()

    def open_login(self, on_state=None) -> None:
        """Bring the hidden site window on screen so the operator can sign in
        once; a poll thread moves it back offscreen the moment login lands."""
        cb = on_state or (lambda *_: None)
        if not self.browser:
            cb("no_browser")
            return
        try:
            cdp = self._page_cdp(timeout=10.0)
        except WebDictError as e:
            cb("no_browser" if str(e) == self.msg_no_browser else "offline")
            return
        try:
            st = self._await_state(cdp)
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
            log.warning("%s login probe failed: %s", self.site, e)
            cb("offline")
            return
        finally:
            cdp.close()
        if self._login_thread is not None and self._login_thread.is_alive():
            return
        self._login_stop.clear()
        self._login_thread = threading.Thread(
            target=self._login_poll, args=(cb,), daemon=True, name=f"{self.site}-login",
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
        self._thread = threading.Thread(
            target=self._session, daemon=True, name=f"{self.site}-session",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _close_chrome(self) -> None:
        try:
            ver = self._get_json("/json/version", timeout=1.0)
        except Exception:
            ver = None
        if ver and ver.get("webSocketDebuggerUrl"):
            try:
                bws = _Cdp(ver["webSocketDebuggerUrl"], label=self.name)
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

    def close_browser(self) -> None:
        """Close this engine's hidden Chrome but keep the driver reusable —
        used when the operator switches to another engine; the next session
        relaunches Chrome on the same profile (login survives)."""
        self._login_stop.set()
        self._close_chrome()

    def shutdown(self) -> None:
        self._shutdown = True
        self._stop.set()
        self._login_stop.set()
        self._close_chrome()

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
            st = self._await_state(cdp, timeout=12.0)
            if not st.get("composer"):
                url = str(st.get("url") or "")
                if url.startswith(("about:", "chrome-error:")):
                    raise WebDictError(self.msg_offline)
                raise WebDictError(self.msg_login)
            if not st.get("button"):
                labels = [b for b in (st.get("buttons") or []) if b]
                extra = (" — buttons: " + " | ".join(labels[:8])) if labels else ""
                raise WebDictError(self.msg_no_button + extra)
            # clean slate: leftover draft text would pollute the delta baseline
            self._clear(cdp)
            st = self._state(cdp)
            if st.get("active"):
                self._click_stop(cdp)
                time.sleep(0.35)
            if self._stop.is_set():
                return
            start_label = str(self._state(cdp).get("label") or "")
            if not self._click(cdp):
                raise WebDictError(self.msg_no_button)
            self._emit(self.on_listening, True)
            prev = _norm(str(self._state(cdp).get("text") or ""))

            while not self._stop.wait(0.25):
                st = self._state(cdp)
                if not st.get("composer"):
                    raise WebDictError(self.msg_login)
                cur = _norm(str(st.get("text") or ""))
                delta, prev = _delta(prev, cur)
                if delta:
                    self._emit(self.on_text, delta)

            # stop pressed — let the site flush its last words, then turn the
            # website mic off when it is still running (never restart a mic
            # that already auto-stopped on silence)
            time.sleep(0.2)
            st = self._state(cdp)
            cur = _norm(str(st.get("text") or ""))
            delta, prev = _delta(prev, cur)
            if delta:
                self._emit(self.on_text, delta)
            if st.get("button") and (
                st.get("active") or str(st.get("label") or "") != start_label
            ):
                self._click_stop(cdp)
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
            log.exception("%s session crashed", self.site)
            self._emit(self.on_error, f"{self.name} dictation failed — {e.__class__.__name__}")
        finally:
            if cdp is not None:
                cdp.close()
            self._emit(self.on_listening, False)
            self._emit(self.on_done)


# backward-compatible name for the v1.4 chatgpt driver
ChatGPTWeb = SiteWeb
