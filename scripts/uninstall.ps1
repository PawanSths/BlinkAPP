# Removes Blink Monitor for the current user.
#   Stops the app, removes the start-up entry, shortcuts and program folder.
#   Add -RemoveData to also delete statistics, calibration, settings and logs.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1 [-RemoveData]
param([switch]$RemoveData)
$ErrorActionPreference = "Continue"

Get-Process BlinkMonitor -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "BlinkMonitor" -ErrorAction SilentlyContinue
Write-Host "Start-up entry removed (if present)."

foreach ($lnk in @(
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Blink Monitor.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Blink Monitor.lnk"))) {
    if (Test-Path $lnk) { Remove-Item -Force $lnk; Write-Host "Removed $lnk" }
}

$target = Join-Path $env:LOCALAPPDATA "Programs\BlinkMonitor"
if (Test-Path $target) { Remove-Item -Recurse -Force $target; Write-Host "Removed $target" }

$data = Join-Path $env:LOCALAPPDATA "BlinkMonitor"
if ($RemoveData) {
    if (Test-Path $data) { Remove-Item -Recurse -Force $data; Write-Host "Removed data folder $data" }
} else {
    Write-Host "Your statistics and calibration were kept in $data (use -RemoveData to delete them)."
}
