@echo off
rem The first time on a computer: makes the app's own Python environment and settings file, installs what it needs, builds
rem the website, starts the app and opens it. Doing it again does no harm: what's there already stays as it is.
setlocal
cd /d "%~dp0backend"
where npm >nul 2>&1
if errorlevel 1 (
  echo Node.js is missing. Install the LTS version from https://nodejs.org, then double-click this again.
  pause
  exit /b 1
)
set new_enough="import sys; sys.exit(sys.version_info < (3, 12))"
set py=py
%py% -c %new_enough% >nul 2>&1 || set py=python
%py% -c %new_enough% >nul 2>&1
if errorlevel 1 (
  echo Python 3.14 is missing. Install it from https://www.python.org/downloads, then double-click this again.
  pause
  exit /b 1
)
if not exist .venv %py% -m venv .venv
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
  curl.exe -s -o nul -m 2 http://127.0.0.1:8000/api/health && goto up
  timeout /t 1 /nobreak >nul
)
echo It didn't start. Its log, backend\data\logs\api.log, says why.
pause
exit /b 1
:up
start "" http://localhost:8000
echo Job Tracker is running at http://localhost:8000. You can close this window.
timeout /t 8 >nul
