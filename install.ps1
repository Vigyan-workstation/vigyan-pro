<#
.SYNOPSIS
  Vigyan Pro v6.1.0 — Universal Hardware-Aware Installer (Windows 10/11)
#>
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallRoot = Join-Path $env:LOCALAPPDATA "VigyanPro"
$VigyanHome = Join-Path $env:USERPROFILE ".vigyan"

$RamGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$Gpu = (Get-CimInstance Win32_VideoController | Select-Object -First 1).Name

Write-Host ""
Write-Host "  Vigyan Pro v6.1.0 · Proof Gate Windows Installer" -ForegroundColor Yellow
Write-Host "  RAM: $RamGB GB | GPU: $Gpu"
Write-Host ""

New-Item -ItemType Directory -Force -Path "$InstallRoot\src", "$InstallRoot\assets", "$InstallRoot\bin", "$VigyanHome\models", "$VigyanHome\logs" | Out-Null
Copy-Item -Recurse -Force "$ScriptDir\src\*" "$InstallRoot\src\"
Copy-Item -Recurse -Force "$ScriptDir\assets\*" "$InstallRoot\assets\"
if (Test-Path "$ScriptDir\bin") {
  Copy-Item -Recurse -Force "$ScriptDir\bin\*" "$InstallRoot\bin\"
}

$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Vigyan Pro.lnk"
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($StartMenu)
$Shortcut.TargetPath = "pythonw.exe"
$Shortcut.Arguments = "`"$InstallRoot\src\launch_desktop_win.py`""
$Shortcut.IconLocation = "$InstallRoot\assets\icons\vigyan-pro.ico"
$Shortcut.Save()

Write-Host "  [OK] Vigyan Pro installed to $InstallRoot" -ForegroundColor Green
Write-Host "  Remove anytime with: .\uninstall.ps1 [-Purge]"
