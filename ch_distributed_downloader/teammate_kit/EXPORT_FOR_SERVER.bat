@echo off
setlocal
cd /d "%~dp0"

set "SHARD_FILE="
if exist "worker_config.txt" (
    for /f "usebackq tokens=1,* delims==" %%A in ("worker_config.txt") do (
        if /i "%%A"=="SHARD_FILE" set "SHARD_FILE=%%B"
    )
)
if "%SHARD_FILE%"=="" (
    set /p SHARD_FILE=Enter your shard CSV file name [e.g. shard_2.csv]: 
)
for %%F in ("%SHARD_FILE%") do set "STEM=%%~nF"
python ch_worker.py --db "worker_%STEM%.sqlite" --export-jsonl "%STEM%_export.jsonl.gz"
echo.
echo Send %STEM%_export.jsonl.gz back to the team lead!
pause
