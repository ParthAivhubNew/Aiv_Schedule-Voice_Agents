@echo off
cd /d "%~dp0"
if exist "PAUSE" del "PAUSE"
if exist "CANCEL" del "CANCEL"
echo Cleared PAUSE/CANCEL signals. Starting worker...
call "%~dp0START.bat"
