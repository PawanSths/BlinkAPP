# Runs the tests and builds dist\BlinkMonitor\BlinkMonitor.exe with PyInstaller.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\build.ps1 [-SkipTests]
param([switch]$SkipTests)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { throw "Run scripts\setup_dev.ps1 first." }

& $venvPy scripts\download_model.py
if ($LASTEXITCODE -ne 0) { throw "Model download failed." }

if (-not $SkipTests) {
    & $venvPy -m pytest tests -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed - not building." }
}

& $venvPy tools\make_icon.py
& $venvPy -m PyInstaller --noconfirm --clean blink_monitor.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
Write-Host ""
Write-Host "Built: $root\dist\BlinkMonitor\BlinkMonitor.exe"
Write-Host "Install it with: powershell -ExecutionPolicy Bypass -File scripts\install.ps1"
