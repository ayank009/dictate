# Contributing

Thanks for looking. Small, focused pull requests are easiest to review.

## Dev setup

```powershell
git clone https://github.com/ayank009/dictate
cd dictate
py -3 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m app
```

`python -m app` runs from source; `--minimized`, `--settings` and `--quit` work
the same as in the packaged exe.

## Layout

| path | what |
| --- | --- |
| `app/` | PySide6 app: window, widgets, controller, speech host, config, SendInput typer |
| `host/speech.html` | the Web Speech page Chrome runs off-screen |
| `plugin/` | OpenCode 2 plugin (command + tool) |
| `scripts/` | icon / installer art generators |
| `installer/` | Inno Setup script |
| `build.ps1`, `build-installer.ps1` | reproducible builds |

## Rules of the road

- Keep the speech page dependency-free — plain HTML/JS, no build step.
- Never break the "no pause stop" behaviour: `continuous` + restart on `onend`.
- Never type into dictate's own windows: `_foreground_is_mine()` must stay ahead
  of every `SendInput` call.
- Settings must persist immediately; config writes are atomic (tmp + replace).
- One instance only — the named mutex is load-bearing, not decoration.

## Testing before a PR

```powershell
.\.venv\Scripts\python -m compileall -q app
.\.venv\Scripts\python -m app --quit   # after starting it once
```

Check: mic toggles, text types into Notepad, pause for 20 s and confirm it is
still listening, right-click the pill (menu readable), change a setting, restart,
confirm it stuck.

## License

By contributing you agree your work is released under the MIT license.
