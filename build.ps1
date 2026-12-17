# Rebuild dictate.exe — from E:\Opencode\Bypass\dictate
#   powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3 -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt --quiet

# icon (assets\dictate.ico + dictate.png) — drawn with Pillow
& $py scripts\make_icon.py

& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --noconsole `
    --name dictate `
    --icon "assets\dictate.ico" `
    --add-data "host;host" `
    --add-data "assets;assets" `
    --hidden-import pynput.keyboard._win32 `
    --hidden-import pynput.mouse._win32 `
    run.py

$exe = Get-Item "dist\dictate.exe"
"built {0}  ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB)
