@echo off
setlocal
cd /d "%~dp0"

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LAUNCHER=%STARTUP_DIR%\AIVHub_CH_Worker.cmd"
set "RUNNER=%~dp0START.bat"

echo This will add a small launcher to your Windows Startup folder so the
echo downloader starts automatically when you sign in to Windows
echo (no admin rights needed, low CPU priority, resumes where it left off).
echo.
echo Note: For silent autostart without typing your API key every reboot, set the
echo CH_API_KEY user environment variable first (see STEPS_FOR_TEAMMATES.md).
echo.

if not exist "%STARTUP_DIR%" mkdir "%STARTUP_DIR%"
(
    echo @echo off
    echo start "AIVHub CH Worker" /MIN "%RUNNER%" --auto
) > "%LAUNCHER%"

if errorlevel 1 (
    echo ERROR: Could not create startup launcher.
) else (
    echo Autostart ENABLED!
    echo Launcher created at: %LAUNCHER%
    echo To remove it anytime, double-click DISABLE_AUTOSTART.bat.
)
pause
