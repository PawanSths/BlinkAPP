# Installs the built app for the current user (no administrator rights needed).
#   Copies dist\BlinkMonitor to %LOCALAPPDATA%\Programs\BlinkMonitor and creates a Start-menu shortcut.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\install.ps1 [-EnableStartup] [-DesktopShortcut] [-NoLaunch] [-Source <folder>]
param(
    [switch]$EnableStartup,
    [switch]$NoLaunch,
    [switch]$DesktopShortcut,
    [string]$Source = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $Source) { $Source = Join-Path $root "dist\BlinkMonitor" }
if (-not (Test-Path (Join-Path $Source "BlinkMonitor.exe"))) { throw "BlinkMonitor.exe not found in $Source. Run scripts\build.ps1 first." }

$target = Join-Path $env:LOCALAPPDATA "Programs\BlinkMonitor"
Get-Process BlinkMonitor -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
New-Item -ItemType Directory -Force $target | Out-Null
Copy-Item -Recurse -Force (Join-Path $Source "*") $target
$exe = Join-Path $target "BlinkMonitor.exe"

$shell = New-Object -ComObject WScript.Shell
$startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Blink Monitor.lnk"
$lnk = $shell.CreateShortcut($startMenu)
$lnk.TargetPath = $exe
$lnk.WorkingDirectory = $target
$lnk.Description = "Blink Monitor"
$lnk.Save()
if ($DesktopShortcut) {
    $desk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Blink Monitor.lnk"
    $lnk = $shell.CreateShortcut($desk); $lnk.TargetPath = $exe; $lnk.WorkingDirectory = $target; $lnk.Save()
}
if ($EnableStartup) {
    # Same per-user Run entry the in-app setting writes.
    New-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "BlinkMonitor" `
        -Value "`"$exe`" --startup" -PropertyType String -Force | Out-Null
    Write-Host "Start with Windows: enabled"
}
Write-Host "Installed to $target"
Write-Host "Start-menu shortcut: $startMenu"
if (-not $NoLaunch) { Start-Process $exe }
