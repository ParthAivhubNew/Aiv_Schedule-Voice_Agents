@echo off
cd /d "%~dp0"
echo paused> "PAUSE"
echo PAUSE signal sent. The running worker will stop cleanly after its current request.
echo Run RESUME.bat whenever you want to continue.
pause
