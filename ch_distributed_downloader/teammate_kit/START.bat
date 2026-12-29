@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   AIVHub Companies House Downloader (Low CPU)
echo ==================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3 is not installed or not in PATH.
    echo Download Python 3.9+ from https://www.python.org/downloads/
    echo (Check "Add Python to PATH" during installation.)
    pause
    exit /b 1
)

if exist "CANCEL" (
    echo CANCEL file is present. Delete CANCEL (or run RESUME.bat) before starting again.
    pause
    exit /b 0
)

if exist "PAUSE" (
    echo Worker is currently PAUSED. Run RESUME.bat to continue.
    pause
    exit /b 0
)

set "SHARD_FILE="
set "WORKER_NAME="
if exist "worker_config.txt" (
    for /f "usebackq tokens=1,* delims==" %%A in ("worker_config.txt") do (
        if /i "%%A"=="SHARD_FILE" set "SHARD_FILE=%%B"
        if /i "%%A"=="WORKER_NAME" set "WORKER_NAME=%%B"
    )
)

if "%SHARD_FILE%"=="" (
    set /p SHARD_FILE=Enter your shard CSV file name (e.g. shard_2.csv): 
    if "%SHARD_FILE%"=="" (
        echo No shard file entered.
        pause
        exit /b 1
    )
    set /p WORKER_NAME=Enter your short name (e.g. member1): 
    (
        echo SHARD_FILE=%SHARD_FILE%
        echo WORKER_NAME=%WORKER_NAME%
    ) > "worker_config.txt"
)

if exist "manifest.json" (
    python ch_worker.py --shard "%SHARD_FILE%" --manifest "manifest.json" --worker-name "%WORKER_NAME%" --share 75 --workers 2
) else (
    python ch_worker.py --shard "%SHARD_FILE%" --worker-name "%WORKER_NAME%" --share 75 --workers 2
)

echo.
echo Finished or paused. Your progress is safely saved in the local .sqlite file.
if /i not "%1"=="--auto" pause
