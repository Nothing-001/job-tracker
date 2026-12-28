@echo off
rem The first time on a computer: makes the app's own Python environment and settings file, installs what it needs, builds
rem the website, starts the app and opens it. What's there already stays as it is, and an app that's running is only opened.
setlocal
if not exist "%~dp0backend\requirements.txt" (
  echo The app's files aren't beside this one. Unpack the whole ZIP, then double-click this in the folder that it makes.
  pause
  exit /b 1
)
cd /d "%~dp0backend"
curl.exe -sf -o nul -m 2 http://127.0.0.1:8000/api/health && (
  echo Job Tracker is running already. After an update of its code, use Restart Job Tracker.cmd.
  goto open
)
where npm >nul 2>&1
if errorlevel 1 (
  echo Node.js is missing. Install the LTS version from https://nodejs.org, then double-click this again.
  pause
  exit /b 1
)
rem The app is tested with 3.14. Where that isn't there, another Python will do, from 3.12 up.
set will_do="import sys; sys.exit(sys.version_info < (3, 12))"
set python=
for %%p in ("py -3.14" "py" "python") do if not defined python (%%~p -c %will_do% >nul 2>&1 && set "python=%%~p")
if not defined python (
  echo Python 3.14 is missing. Install it from https://www.python.org/downloads/latest/python3.14, then double-click this again.
  pause
  exit /b 1
)
if not exist .venv %python% -m venv .venv
echo The first time takes a few minutes.
.venv\Scripts\python.exe -m app.deps && .venv\Scripts\python.exe -m app.rotate_secrets --first-time && .venv\Scripts\python.exe -m app.webui
if errorlevel 1 (
  echo.
  echo That didn't work. The lines above say why.
  pause
  exit /b 1
)
echo Starting Job Tracker...
start "" wscript.exe "%~dp0Start in background.vbs"
for /l %%i in (1,1,60) do (
  curl.exe -sf -o nul -m 2 http://127.0.0.1:8000/api/health && goto up
  timeout /t 1 /nobreak >nul
)
echo It didn't start. If Windows asks about a file, allow it. Otherwise its log, backend\data\logs\api.log, says why.
pause
exit /b 1
:up
echo Job Tracker is running at http://localhost:8000. You can close this window.
:open
start "" http://localhost:8000
timeout /t 8 >nul
