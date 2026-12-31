@echo off
rem Runs Job Tracker with no window (the app at http://localhost:8000), so Gmail keeps syncing (every 15 minutes)
rem and job checks run (every 12 hours) without a window open. Started by "Start in background.vbs".
rem Stop it with "Stop Job Tracker.cmd". Log: backend\data\logs\api.log
cd /d "%~dp0"
curl.exe -sf -o nul -m 3 http://127.0.0.1:8000/api/health && exit /b 0
if not exist data\logs mkdir data\logs
set PYTHONUTF8=1
echo [%date% %time%] Starting in the background >> data\logs\api.log
.venv\Scripts\python.exe -m app.deps --if-stale >> data\logs\api.log 2>&1
.venv\Scripts\python.exe -m app.webui --if-stale >> data\logs\api.log 2>&1
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --no-access-log --log-config log.json >> data\logs\api.log 2>&1
