@echo off
rem Starts Job Tracker and opens it in your browser at http://localhost:8000.
rem One window opens: keep it open while you use the app, close it to stop. If the app is already running
rem (in that window or in the background), this just opens it. After an update, the first start also
rem rebuilds the website, which takes about a minute.
cd /d "%~dp0backend"
curl.exe -s -o nul -m 3 http://127.0.0.1:8000/api/health
if not errorlevel 1 goto open
.venv\Scripts\python.exe -m app.deps --if-stale
.venv\Scripts\python.exe -m app.webui --if-stale
start "Job Tracker" /D "%~dp0backend" cmd /k .venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
echo Starting Job Tracker... it opens in your browser in a few seconds.
set tries=0
:wait
timeout /t 1 /nobreak >nul
curl.exe -s -o nul -m 2 http://127.0.0.1:8000/api/health
if not errorlevel 1 goto open
set /a tries+=1
if %tries% lss 45 goto wait
:open
start "" http://localhost:8000
