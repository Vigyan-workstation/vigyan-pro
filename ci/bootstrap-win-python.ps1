<#
.SYNOPSIS
    Bootstraps a fully self-contained, standalone Python 3.12 runtime for Vigyan Pro.
.DESCRIPTION
    Downloads the official Windows x64 Embeddable Python runtime into bin/python,
    configures site-packages, and installs required local CAS dependencies (SymPy, Pint, PlatformDirs).
    After running this script, Vigyan Pro runs on Windows with ZERO pre-installed Python.
#>

[CmdletBinding()]
param(
    [string]$TargetDir = "$PSScriptRoot\..\bin\python",
    [string]$PythonVersion = "3.12.8"
)

$ErrorActionPreference = "Stop"

Write-Host "===============================================================================" -ForegroundColor Cyan
Write-Host "  Vigyan Pro Workstation - Standalone Windows Runtime Bootstrapper" -ForegroundColor Cyan
Write-Host "  Target Python: $PythonVersion x64 Embeddable" -ForegroundColor Cyan
Write-Host "===============================================================================" -ForegroundColor Cyan

$TargetDir = [System.IO.Path]::GetFullPath($TargetDir)
if (-not (Test-Path $TargetDir)) {
    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
}

$ZipUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
$ZipFile = Join-Path $env:TEMP "python-$PythonVersion-embed-amd64.zip"

Write-Host "`n[1/4] Downloading official embeddable runtime from $ZipUrl..." -ForegroundColor Yellow
Invoke-WebRequest -Uri $ZipUrl -OutFile $ZipFile -UseBasicParsing

Write-Host "[2/4] Extracting runtime to $TargetDir..." -ForegroundColor Yellow
Expand-Archive -Path $ZipFile -DestinationPath $TargetDir -Force
Remove-Item $ZipFile -Force

Write-Host "[3/4] Enabling site-packages in PTH configuration..." -ForegroundColor Yellow
$PthFile = Get-ChildItem -Path $TargetDir -Filter "*._pth" | Select-Object -First 1
if ($PthFile) {
    $content = Get-Content $PthFile.FullName
    $newContent = $content -replace '#\s*import site', 'import site'
    Set-Content -Path $PthFile.FullName -Value $newContent
    Write-Host "  Configured: $($PthFile.Name) (import site enabled)" -ForegroundColor Green
}

Write-Host "[4/4] Installing pip and core CAS packages (SymPy, Pint, PlatformDirs)..." -ForegroundColor Yellow
$GetPipUrl = "https://bootstrap.pypa.io/get-pip.py"
$GetPipFile = Join-Path $env:TEMP "get-pip.py"
Invoke-WebRequest -Uri $GetPipUrl -OutFile $GetPipFile -UseBasicParsing

$PythonExe = Join-Path $TargetDir "python.exe"
& $PythonExe $GetPipFile --no-warn-script-location
Remove-Item $GetPipFile -Force

& $PythonExe -m pip install --no-warn-script-location sympy pint platformdirs

Write-Host "`n===============================================================================" -ForegroundColor Green
Write-Host "  [SUCCESS] Self-contained Python runtime configured at:" -ForegroundColor Green
Write-Host "  $PythonExe" -ForegroundColor White
Write-Host "  Vigyan Pro can now be launched via Vigyan-Pro.bat with zero external dependencies." -ForegroundColor Green
Write-Host "===============================================================================" -ForegroundColor Green
