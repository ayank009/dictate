# Waits for OpenCode Desktop to close, injects the patched OMNIVERSE extras
# (dictate mic) into app.asar, restarts the OMNIVERSE keeper so its module
# cache matches, then reopens OpenCode.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File apply_on_close.ps1
#   powershell ... -File apply_on_close.ps1 -NoRelaunch

param([switch]$NoRelaunch)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "E:\Opencode\Bypass\dictate\.venv\Scripts\python.exe"
$log = Join-Path $env:LOCALAPPDATA "dictate\omniverse-mic.log"
$desktopExe = Join-Path $env:LOCALAPPDATA "Programs\ai.opencode.desktop\OpenCode.exe"
$omniverse = "C:\Users\Ayan\Downloads\OMNIVERSE.exe"

function Log($m) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Add-Content -Path $log -Encoding UTF8
}

Log "waiting for OpenCode Desktop to close"
while (Get-Process OpenCode -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 2 }
Start-Sleep -Seconds 3
Log "OpenCode closed"

# Stop the keeper first: its cached copy of opencode_extras_js.py is the old
# one, and it would put the old mic back while OpenCode is closed.
$keepers = Get-CimInstance Win32_Process -Filter "Name = 'OMNIVERSE.exe'" |
    Where-Object { $_.CommandLine -like "*--worker keeper*" }
foreach ($k in $keepers) {
    Log "stopping keeper pid $($k.ProcessId)"
    Stop-Process -Id $k.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2

Log "patching app.asar"
& $python (Join-Path $here "apply_asar.py") *>> $log
if ($LASTEXITCODE -ne 0) { Log "asar patch failed (exit $LASTEXITCODE)" }

Start-Sleep -Seconds 1
Log "starting keeper with the patched script"
Start-Process -FilePath $omniverse -ArgumentList "--worker", "keeper" -WindowStyle Hidden
Start-Sleep -Seconds 2

if (-not $NoRelaunch) {
    Log "reopening OpenCode"
    Start-Process -FilePath $omniverse -ArgumentList "--lane", "--ouc-desktop" -WindowStyle Hidden
}
Log "done"
