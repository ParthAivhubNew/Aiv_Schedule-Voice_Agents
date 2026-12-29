@echo off
cd /d "%~dp0"
echo cancelled> "CANCEL"
echo CANCEL signal sent. The worker will stop cleanly and KEEP all already-downloaded data.
echo You can run EXPORT_FOR_SERVER.bat to save what has been downloaded so far.
pause
