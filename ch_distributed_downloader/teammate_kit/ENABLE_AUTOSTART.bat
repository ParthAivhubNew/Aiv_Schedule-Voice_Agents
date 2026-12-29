@echo off
setlocal
cd /d "%~dp0"

set "TASK_NAME=AIVHub_CH_Worker"
set "RUNNER=%~dp0START.bat"

echo This will add a Windows Task Scheduler job so the downloader starts automatically
echo when you sign in to Windows (it runs at low CPU priority and resumes where it left off).
echo.
echo Note: For silent autostart without typing your API key every reboot, set the
echo CH_API_KEY user environment variable first (see STEPS_FOR_TEAMMATES.md).
echo.

schtasks /Create /F /SC ONLOGON /TN "%TASK_NAME%" /TR "\"%RUNNER%\" --auto" /RL LIMITED
if errorlevel 1 (
    echo ERROR: Could not create autostart task.
) else (
    echo.
    echo Autostart ENABLED! Task name: %TASK_NAME%
    echo To remove it anytime, double-click DISABLE_AUTOSTART.bat.
)
pause
