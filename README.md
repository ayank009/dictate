# dictate

**Voice typing for Windows that types into whatever field has focus — no API key, no subscription.**

dictate drives a dictation engine in a hidden off-screen Chrome and streams the
recognized text into the focused window with `SendInput`. Four free engines:

1. **ChatGPT website dictation** — uses the chatgpt.com website's own voice
   typing (signed in once, nothing else to configure).
2. **Gemini website dictation** — uses gemini.google.com's own dictation
   (signed in once, its own Chrome profile).
3. **Claude AI website dictation** — uses claude.ai's own dictation
   (signed in once, its own Chrome profile).
4. **Chrome Web Speech** — Chrome's built-in speech recognizer. No login,
   works out of the box.

> Hinglish: mic dabao, bolo — text seedha aapke focused field me type hota hai.
> Koi API key nahi, koi subscription nahi, pause pe band nahi hota.

## Features

- **4 ranked dictation engines, all key-free.** Pick the one you want in
  Settings › Dictation engine. Each engine has its own card with its own rank
  badge, Login button (website engines) and live login status:
  1. **ChatGPT website dictation** — `Recommended`. dictate opens chatgpt.com
     in a hidden Chrome window on its own profile, clicks the composer's
     dictation button and types whatever the website heard. Sign in once from
     Settings › ChatGPT › Login (the login stays in
     `%LOCALAPPDATA%\dictate\chatgpt-profile`). ChatGPT picks Hindi / English on
     its own.
  2. **Gemini website dictation** — `2nd`. Same flow on gemini.google.com in
     its own hidden Chrome window and its own profile
     (`gemini-profile`). Sign in once with its own Login button.
  3. **Claude AI website dictation** — `3rd`. Same flow on claude.ai in its own
     hidden Chrome window and its own profile (`claude-profile`). Sign in once
     with its own Login button.
  4. **Chrome Web Speech** — `4th`. Chrome's Web Speech recognizer, live
     word-by-word, no key, no login. The default engine, so the app works out
     of the box.
- **No API key anywhere.** v1.3's OpenAI / Gemini API-key engines are gone;
  old configs that pointed at them fall back to the Web Speech engine.
- **Switching engines closes the old website window.** Only the selected
  website engine's hidden Chrome stays open; its login profile survives, so
  switching back relaunches it already signed in.
- **Live typing.** Words land while you speak; interim results are retracted and
  refined, final text stays.
- **Auto detect (Hindi / English) — default.** Two recognizers (Hindi + English)
  listen together and the app picks, phrase by phrase, whichever language you
  actually spoke: English speech types in English, Hindi speech types in
  Devanagari — including a mix of both in one sentence. *Hinglish (Roman
  English)*, *हिन्दी (Hindi)* and 100+ more languages stay in the picker.
  (The language picker, mic picker and voice-activated mic belong to the Web
  Speech engine; the website engines use the system default mic and detect the
  language themselves.)
- **Never stops on a pause.** `continuous = true` + automatic recognizer restart.
- **Voice-activated mic (optional).** Turn on *Mic only while I speak* and the
  recognizer only receives audio while you are speaking — silence is gated out.
  Off by default; normal mode keeps the mic open.
- **Push-to-talk (optional).** Turn on *Hold shortcut to keep mic on* in Settings
  and your shortcut becomes hold-to-talk: mic is live only while the combo is
  held. Off by default — a tap still toggles.
- **Microphone picker.** Choose which input device to use; echo cancellation,
  noise suppression and auto gain are applied automatically.
- **Hide to tray.** The ✕ button (or Alt+F4) tucks the window into the tray while
  dictate keeps running. Quit from the tray / pill menu, `--quit`, or the control
  API.
- **Focus-safe pill.** A floating always-on-top mic pill that never steals focus,
  so text lands in the field you were already typing in.
- **Click-to-dictate button on any text box.** Click into any editable text box
  (browser input / textarea / contenteditable, Notepad, OpenCode, any Win32 or
  Electron field) and a small **dictate** bubble pops up next to your click.
  Click it to start listening, click it again to stop; speech is typed into the
  field that still has focus. It never takes focus itself, typing a key or
  clicking somewhere non-editable hides it, and it times out on its own after a
  few seconds. Toggle it in Settings › *Dictate button on clicked text boxes*.
- **No taskbar clutter.** The hidden speech-host Chrome, the website engines'
  hidden Chrome windows and dictate's own windows never show taskbar buttons
  while dictate is running.
- **No default shortcut.** Record your own combo in Settings; nothing is bound
  until you choose it.
- **Tray + settings.** Start with Windows (optional), start minimized, type-live
  toggle, pill toggle, transcript box with copy/clear.
- **OpenCode plugin included.** `/dictate` command and a `dictate` tool to toggle
  listening from inside OpenCode.

## Install

Download `dictate-setup-x.y.z.exe` from
[Releases](https://github.com/ayank009/dictate/releases) and run it.

- Installs to `C:\Program Files\dictate` (changeable on the directory page).
- The installer checks prerequisites and, **if the internet is available**, offers
  to install them for you:
  - a Chromium browser (Chrome, or the Edge that ships with Windows) — required
    as the speech runtime;
  - Microsoft Visual C++ 2015–2022 x64 runtime — required by the Qt UI.
- If there is no internet, setup tells you what is missing and continues; install
  that piece manually and dictate will use it.
- Uninstall from *Apps & features*. It asks whether to remove your saved
  settings and logs.

Portable build: grab `dictate.exe` from the release and run it. No install, no
admin.

## Use

- **Mic** — click to start / stop listening.
- **Pill** — click to toggle, drag to move, right-click for menu.
- **Dictate bubble** — click any editable text box; a small **dictate** button
  appears next to the caret/click. Click it to start, click again to stop
  (right-click opens the dictate window). It hides when you type, click outside
  an editable field, or after a short idle timeout.
- **Tray icon** — open window, settings, toggle, quit. Closing the window (✕ or
  Alt+F4) hides it to the tray instead of quitting.
- **Language picker** — on the home screen. *Auto detect (Hindi / English)* is the
  default (English → English, Hindi → Devanagari, picked per phrase). *Hinglish
  (Roman English)* always types Roman letters; *हिन्दी (Hindi)* always writes
  Devanagari; every Chrome Web Speech language is listed.
- **Dictation engine** — Settings › Dictation engine. Four ranked cards, one per
  engine; click one to use it.
  - **ChatGPT / Gemini / Claude website dictation** each show their own
    `Login…` button and their own status line (`logged in to ChatGPT` /
    `logged in to Gemini` / `logged in to Claude`, or
    `not logged in — press Login`). Login brings that site's hidden window on
    screen; sign in; the window moves back offscreen by itself and the card
    flips to `logged in to …`. The language picker is locked while a website
    engine is selected (the sites detect the language themselves). If you
    start without logging in, dictate flashes
    `ChatGPT login needed — Settings › ChatGPT › Login` (or the same for
    Gemini / Claude).
  - **Chrome Web Speech** needs nothing — no key, no login.
- **Settings** — shortcut recorder (toggle or hold-to-talk), voice-activated
  mic toggle, mic device picker, toggles. Everything saves instantly and
  survives restarts.
- **Flags** — `--minimized` (pill/tray only), `--settings`, `--quit`.

Data lives in `%LOCALAPPDATA%\dictate\` (`config.json`, `dictate.log`,
`browser-profile\` — a throwaway Chrome profile used only for the speech page,
`chatgpt-profile\` / `gemini-profile\` / `claude-profile\` — the persistent
Chrome profiles that hold each website's one-time login).

## How it works

```
Web Speech engine (default)
app (PySide6)  ──http 8765──►  host/speech.html   (hidden Chrome, off-screen)
               ◄─ws 8766────   result / state / error events (Web Speech API)
Website dictation engines
  chatgpt  ──cdp 9223───►  chatgpt.com   in its own hidden Chrome window
  gemini   ──cdp 9224───►  gemini.google.com  in its own hidden Chrome window
  claude   ──cdp 9225───►  claude.ai    in its own hidden Chrome window
               ◄─poll 250 ms─  composer text diffs + dictation button state
control api (all)             ──http 8767──►  /state /toggle /start /stop
                                              /show /quit
                                              (actions need X-Dictate: 1;
                                              CORS open to oc://renderer)
```

- Each engine gets its own hidden Chrome window launched with
  `--app=... --window-position=-32000,-32000` and its own profile. Website
  engines are closed when you switch away or quit; other Chrome windows are
  never touched.
- **Web Speech engine:** the page runs `webkitSpeechRecognition` with
  `continuous` and `interimResults`, and restarts the recognizer on `onend`, so
  silence never ends a session.
- In *Auto detect* mode the page runs two recognizers (hi-IN + en-IN) on the same
  audio and scores each finalized phrase against small English/Hindi word lists
  to pick the script; the other modes use a single recognizer.
- With *Mic only while I speak* on, the raw mic feeds a local RMS voice detector
  that opens/closes a gain gate in front of the recognizer's audio track, so the
  recognizer only hears speech.
- **Website dictation engines:** each runs a hidden Chrome on its own
  `--remote-debugging-port` (9223 / 9224 / 9225) with
  `--use-fake-ui-for-media-stream` so the mic prompt never blocks. A session
  thread finds the composer and the site's dictation button through per-site
  selector lists, clears any leftover draft, clicks the button, and polls the
  composer text every 250 ms over CDP (`Runtime.evaluate`), emitting only the
  newly appended delta. On stop it lets the site flush its last words, clicks
  an explicit Stop/Cancel button (never "Submit dictation" — that would send
  the prompt), reads the final tail, clears the composer and finishes the
  session. Selectors: ChatGPT `div.ProseMirror` composer + `aria-label="Dictate"`
  mic (verified on live chatgpt.com 2026-12); Gemini `rich-textarea .ql-editor` +
  `button[data-node-type="speech_dictation_mic_button"]`; Claude
  `div.ProseMirror[aria-label="Write your prompt to Claude"]` +
  `button[aria-label="Dictation"]` (ignoring "Dictation options" and "Use voice
  mode"). The DOM selectors are heuristics — sites can change them; the errors
  say exactly what was missing (`ChatGPT login needed …`,
  `ChatGPT dictation button not found — update dictate`, and the same per site).
- Recognized text is typed with `SendInput` (unicode) through a reconciler that
  backspaces interim text when the recognizer refines it.
- If the dictate window itself is focused, text renders only into the in-app
  transcript box — the app never types into its own widgets.
- **Click-to-dictate detection** is pure Win32: a global low-level mouse hook
  (`pynput`) debounces each left click, a UI Automation worker queries the
  element under the click (`ElementFromPoint`) and accepts Edit / ComboBox with
  value pattern, contenteditable groups inside Chrome/Electron
  (`Chrome_WidgetWin*`), and Notepad's Document text element. The bubble is a
  `WS_EX_NOACTIVATE` tool window driven by the same global mouse listener, so
  clicking it never steals focus and always toggles listening. While a session
  runs, a focus guard puts the operator's field back in front if a hidden
  Chrome window briefly grabs foreground during launch, so `SendInput` always
  lands in the field where dictation started.
- **Taskbar hiding:** `ITaskbarList::DeleteTab` plus `WS_EX_TOOLWINDOW` on every
  window of the hidden Chrome processes (tracked by process tree) and on
  dictate's own main window. The hidden speech host stays live with
  `--do-not-de-elevate` and background-throttling disabled.
- A named mutex guarantees a single instance; the watchdog judges browser health
  by the page's WebSocket, not by the launcher process.

## Build from source

Requirements: Windows 10/11 x64, Python 3.11+, Chrome or Edge, and
[Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer.

```powershell
# app exe
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1

# installer (needs Inno Setup 6, ISCC.exe on PATH or at the default location)
powershell -NoProfile -ExecutionPolicy Bypass -File build-installer.ps1
```

Source run without building:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m app
```

## OpenCode plugin

`plugin/` is an OpenCode 2 plugin. Install it by copying the folder to
`~/.config/opencode/plugins/dictate` and adding `"./plugins/dictate"` to
`plugins` in `opencode.json`.

- `/dictate` — start/stop listening (boots the app if needed)
- `/dictate-window` — bring the window up
- `dictate` tool — `toggle | start | stop | state | show | quit`

The plugin finds the app via `DICTATE_ROOT`, `ctx.options.root`, a `root.txt`
next to `index.ts`, or the repo layout (`dist/dictate.exe`). It also checks the
installed `%ProgramFiles%\dictate\dictate.exe`.

## OpenCode composer mic (OMNIVERSE)

OMNIVERSE (the local OpenCode Desktop mod) injects the composer's microphone
button through `opencode_extras_js.py` in its `app.asar`. `integrations/omniverse/`
makes that button drive dictate instead of OMNIVERSE's whisper recorder: a click
starts/stops dictate with whichever engine is selected in dictate (ChatGPT /
Gemini / Claude website dictation or Chrome Web Speech), and dictate types the
text into the focused OpenCode composer through its normal SendInput path. The
button stays exactly where it was; right-click opens dictate's window. If dictate
is not running, the button falls back to OMNIVERSE's built-in transcriber.

1. `py -3 integrations/omniverse/patch_extras.py` — patches
   `%LOCALAPPDATA%\omniverse\scripts\opencode_extras_js.py` (idempotent, keeps a
   `.bak-dictate-*` backup; re-run after an OMNIVERSE update).
2. Close OpenCode Desktop, then run
   `powershell -NoProfile -ExecutionPolicy Bypass -File integrations/omniverse/apply_asar.py`
   to rewrite `app.asar` with the patched script. The keeper caches the script,
   so restart it: stop `OMNIVERSE.exe --worker keeper` and start
   `OMNIVERSE.exe --worker keeper` again.
3. Reopen OpenCode Desktop — the mic button now runs dictate.

`integrations/omniverse/apply_on_close.ps1` automates steps 2–3: start it, then
close OpenCode; it waits for the exit, stops the keeper, patches the asar,
restarts the keeper and reopens OpenCode.

## Privacy

- Web Speech engine: audio is captured by Chrome and sent to Google's speech
  service (the Web Speech API is cloud-based). That is the trade for having no
  key.
- ChatGPT / Gemini / Claude website dictation: the mic is captured by that
  website itself inside its signed-in Chrome profile and goes to that provider
  like any voice input there. dictate only reads the composer text back over
  localhost CDP.
- dictate itself talks only to `127.0.0.1`. No telemetry, no analytics, no
  accounts, no network calls of its own.
- The transcript is held in memory and in the in-app text box; it is not written
  to disk.

## License

MIT — see [LICENSE](LICENSE).
