# dictate

**Voice typing for Windows that types into whatever field has focus — no API key, no login, no subscription.**

dictate runs Chrome's Web Speech API in a hidden off-screen browser and streams
the recognized text into the focused window with `SendInput`. The speech engine
is the same one claude.ai's mic button uses, so it is fast, handles Hinglish
code-switching, and never stops when you pause.

> Hinglish: mic dabao, bolo — text seedha aapke focused field me type hota hai.
> Koi API key nahi, koi login nahi, pause pe band nahi hota.

## Features

- **3 ranked dictation engines.** Pick the one you want in Settings › Dictation
  engine. Each card shows its rank badge:
  1. **OpenAI · GPT-4o transcribe** — `Recommended` (needs an OpenAI API key)
  2. **Google · Gemini 2.5 Flash** — `2nd` (needs a Google AI Studio API key)
  3. **Chrome Web Speech** — `3rd` (no key; the default, so the app works out of
     the box)
  Cloud engines cut speech into 2.5–8 s chunks at pauses and type each chunk a
  few seconds behind; Chrome types word-by-word live.
- **No API key needed for the default engine.** Chrome Web Speech does the
  recognition. Nothing to sign up for.
- **Auto detect (Hindi / English) — default.** Two recognizers (Hindi + English)
  listen together and the app picks, phrase by phrase, whichever language you
  actually spoke: English speech types in English, Hindi speech types in
  Devanagari — including a mix of both in one sentence. *Hinglish (Roman
  English)*, *हिन्दी (Hindi)* and 100+ more languages stay in the picker.
- **Live typing.** Words land while you speak; interim results are retracted and
  refined, final text stays.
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
- **Tray icon** — open window, settings, toggle, quit. Closing the window (✕ or
  Alt+F4) hides it to the tray instead of quitting.
- **Language picker** — on the home screen. *Auto detect (Hindi / English)* is the
  default (English → English, Hindi → Devanagari, picked per phrase). *Hinglish
  (Roman English)* always types Roman letters; *हिन्दी (Hindi)* always writes
  Devanagari; every Chrome Web Speech language is listed.
- **Dictation engine** — Settings › Dictation engine. Three ranked cards; click
  one to use it. The two cloud cards have a password field for the provider key
  and show `saved` / `missing`; the key is stored in `config.json` on your
  machine and goes only to the provider you picked. Cloud engines detect
  Hindi / English themselves, so the language picker is locked for them. Start
  is blocked with a notice until the selected cloud engine has a key.
- **Settings** — shortcut recorder (toggle or hold-to-talk), voice-activated
  mic toggle, mic device picker, toggles. Everything saves instantly and
  survives restarts.
- **Flags** — `--minimized` (pill/tray only), `--settings`, `--quit`.

Data lives in `%LOCALAPPDATA%\dictate\` (`config.json`, `dictate.log`,
`browser-profile\` — a throwaway Chrome profile used only for the speech page).

## How it works

```
app (PySide6)  ──http 8765──►  host/speech.html   (hidden Chrome, off-screen)
               ◄─ws 8766────   result / state / error events (Web Speech API)
               ──http 8767──►  local control api  (/state /toggle /start /stop
                                                   /show /quit)
```

- Chrome is launched once with `--app=... --window-position=-32000,-32000` and a
  dedicated profile. It is closed on quit; other Chrome windows are never touched.
- The page runs `webkitSpeechRecognition` with `continuous` and `interimResults`,
  and restarts the recognizer on `onend`, so silence never ends a session.
- In *Auto detect* mode the page runs two recognizers (hi-IN + en-IN) on the same
  audio and scores each finalized phrase against small English/Hindi word lists
  to pick the script; the other modes use a single recognizer.
- With *Mic only while I speak* on, the raw mic feeds a local RMS voice detector
  that opens/closes a gain gate in front of the recognizer's audio track, so the
  recognizer only hears speech.
- For the cloud engines the same page records 16 kHz mono PCM in a
  `ScriptProcessor`, downsamples it, energy-gates silence, and cuts a chunk after
  a 0.45 s pause (minimum 2.5 s, hard cut at 8 s). Each chunk goes over the same
  WebSocket as `{type:"audio", pcm:<base64 int16>, rate:16000, seq}`; the app
  wraps it in a WAV header and posts chunks one at a time, in order, to the
  selected provider (OpenAI `/v1/audio/transcriptions` multipart with
  `gpt-4o-transcribe` and an automatic `whisper-1` fallback on a model error, or
  Gemini `generateContent` with `inline_data` audio/wav). Stop sends the page's
  last partial chunk first, then waits (up to 8 s) for in-flight transcripts so
  the tail of the sentence is not lost.
- Recognized text is typed with `SendInput` (unicode) through a reconciler that
  backspaces interim text when the recognizer refines it.
- If the dictate window itself is focused, text renders only into the in-app
  transcript box — the app never types into its own widgets.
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

## Privacy

- Audio is captured by Chrome and sent to Google's speech service (the Web
  Speech API is cloud-based). That is the trade for having no API key.
- If you pick a cloud engine, the recorded audio chunks go from your machine to
  the provider you chose (OpenAI or Google) with the API key you pasted. No
  audio is sent anywhere else.
- dictate itself talks only to `127.0.0.1`. No telemetry, no analytics, no
  accounts, no network calls of its own.
- The transcript is held in memory and in the in-app text box; it is not written
  to disk.

## License

MIT — see [LICENSE](LICENSE).
