@echo off
rem Restarts Job Tracker in the background: stops it, installs any new Python packages an update needs (only when
rem backend\requirements.txt changed), rebuilds the website if its files changed, upgrades the database if needed
rem (a copy is made first), and starts it again. Use it after an update.
setlocal
echo Stopping Job Tracker...
call "%~dp0Stop Job Tracker.cmd"
echo Starting it again in the background (the first start after an update can take a few minutes)...
start "" wscript.exe "%~dp0Start in background.vbs"
set tries=0
:wait
timeout /t 3 /nobreak >nul
curl.exe -sf -o nul -m 2 http://127.0.0.1:8000/api/health
if not errorlevel 1 goto up
set /a tries+=1
if %tries% lss 100 goto wait
echo Job Tracker didn't answer within 5 minutes. Its log is backend\data\logs\api.log.
pause
exit /b 1
:up
echo Job Tracker is running at http://localhost:8000
timeout /t 5 >nul
