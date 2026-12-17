# Build dist\dictate-setup-<version>.exe (Inno Setup 6)
#   powershell -NoProfile -ExecutionPolicy Bypass -File build-installer.ps1
# Needs dist\dictate.exe first (run build.ps1 if missing or stale).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path "dist\dictate.exe")) {
    throw "dist\dictate.exe missing — run build.ps1 first"
}

$iscc = @(
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
}
if (-not $iscc) {
    throw "Inno Setup 6 not found. Install: winget install JRSoftware.InnoSetup"
}

& $iscc "installer\dictate.iss"
$setup = Get-ChildItem "dist\dictate-setup-*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
"built {0}  ({1:N1} MB)" -f $setup.FullName, ($setup.Length / 1MB)
