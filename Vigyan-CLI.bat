@echo off
setlocal EnableDelayedExpansion
title Vigyan Pro CLI

:: Check if running from unextracted zip / %TEMP% directory
set "CURRENT_DIR=%~dp0"
echo !CURRENT_DIR! | findstr /i "\\AppData\\Local\\Temp\\" >nul 2>&1
if %ERRORLEVEL% equ 0 goto :UNEXTRACTED_ERROR

if not exist "%~dp0src\vigyan_cli.py" goto :UNEXTRACTED_ERROR

cd /d "%~dp0"

:: Auto-detect Python executable
set "PYTHON_CMD="
if exist "%~dp0bin\python\python.exe" (
    set "PYTHON_CMD=%~dp0bin\python\python.exe"
    goto :PYTHON_FOUND
)
if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON_CMD=%~dp0.venv\Scripts\python.exe"
    goto :PYTHON_FOUND
)
where py >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PYTHON_CMD=py"
    goto :PYTHON_FOUND
)
where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PYTHON_CMD=python"
    goto :PYTHON_FOUND
)

:PYTHON_NOT_FOUND
where winget >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo.
    echo ===============================================================================
    echo   [AUTO-SETUP] Python not found, but Windows Package Manager (winget) is ready.
    echo   Vigyan Pro can automatically install Python 3.12 for you right now.
    echo ===============================================================================
    echo.
    set /p "AUTO_INSTALL=Would you like to install Python 3.12 automatically? [Y/N, default=Y]: "
    if "!AUTO_INSTALL!"=="" set "AUTO_INSTALL=Y"
    if /i "!AUTO_INSTALL!"=="Y" (
        echo.
        echo  [*] Downloading and installing Python 3.12 via winget...
        winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
        if %ERRORLEVEL% equ 0 (
            echo  [+] Python 3.12 installed successfully! Launching Vigyan Pro CLI...
            if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
                set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
                goto :PYTHON_FOUND
            )
            set "PYTHON_CMD=py"
            goto :PYTHON_FOUND
        ) else (
            echo  [-] Automatic winget installation could not complete.
        )
    )
)

color 0C
echo ===============================================================================
echo  [ERROR] Python executable not found on your system!
echo ===============================================================================
echo.
echo  Python 3.10+ is required. Install via Windows Package Manager:
echo    winget install Python.Python.3.12
echo.
echo  Or download from https://www.python.org/downloads/
echo  (Ensure "Add python.exe to PATH" is checked during installation)
echo.
echo ===============================================================================
pause
exit /b 1

:PYTHON_FOUND
"%PYTHON_CMD%" "%~dp0src\vigyan_cli.py" %*
exit /b %ERRORLEVEL%

:UNEXTRACTED_ERROR
color 0C
echo ===============================================================================
echo  [ERROR] Vigyan Pro CLI is running directly from an unextracted ZIP archive!
echo ===============================================================================
echo.
echo  Windows opened this file from the virtual ZIP preview folder without extracting.
echo.
echo  To run Vigyan Pro CLI properly:
echo    1. Close this window.
echo    2. Right-click the downloaded .zip file and select 'Extract All...'.
echo    3. Open the extracted folder and double-click Vigyan-CLI.bat.
echo.
echo ===============================================================================
pause
exit /b 1
