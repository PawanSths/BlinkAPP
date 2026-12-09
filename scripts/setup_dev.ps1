# Creates .venv, installs dependencies and downloads the face model.
# Usage (from the project folder):  powershell -ExecutionPolicy Bypass -File scripts\setup_dev.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { $python = "py"; $pyArgs = @("-3.12") } else { $python = "python"; $pyArgs = @() }

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (.venv) ..."
    & $python @pyArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment. Is Python 3.12 installed?" }
}
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $venvPy scripts\download_model.py
if ($LASTEXITCODE -ne 0) { throw "Model download failed." }
Write-Host ""
Write-Host "Done. Run the app with:   .venv\Scripts\pythonw.exe src\main.py"
Write-Host "Run the tests with:       .venv\Scripts\python.exe -m pytest tests"
