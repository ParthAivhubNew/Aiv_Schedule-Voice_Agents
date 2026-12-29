@echo off
setlocal
set "TASK_NAME=AIVHub_CH_Worker"
schtasks /Delete /F /TN "%TASK_NAME%"
echo Autostart disabled (task "%TASK_NAME%" removed if it existed).
pause
