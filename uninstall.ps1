<#
.SYNOPSIS
  Vigyan Pro v6.1.0 — Clean Uninstaller & Sovereign Purge (Windows 10/11)
#>
param([switch]$Purge)
$ErrorActionPreference = "SilentlyContinue"
$InstallRoot = Join-Path $env:LOCALAPPDATA "VigyanPro"
$VigyanHome = Join-Path $env:USERPROFILE ".vigyan"
$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Vigyan Pro.lnk"

Get-Process -Name "llama-server","python","pythonw" | Where-Object { $_.Path -like "*Vigyan*" -or $_.CommandLine -like "*launch_desktop*" } | Stop-Process -Force
Remove-Item -Recurse -Force $InstallRoot
Remove-Item -Force $StartMenu

if ($Purge) {
  Remove-Item -Recurse -Force $VigyanHome
  Write-Host "  [OK] Vigyan Pro and all ~/.vigyan data purged." -ForegroundColor Green
} else {
  Write-Host "  [OK] Vigyan Pro removed (preserved $VigyanHome). Use -Purge to delete models/data." -ForegroundColor Green
}
