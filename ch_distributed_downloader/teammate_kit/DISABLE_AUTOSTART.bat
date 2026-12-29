@echo off
setlocal
set "LAUNCHER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\AIVHub_CH_Worker.cmd"
if exist "%LAUNCHER%" (
    del "%LAUNCHER%"
    echo Autostart disabled: removed %LAUNCHER%
) else (
    echo Autostart was not enabled.
)
pause
