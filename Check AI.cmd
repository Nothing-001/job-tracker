@echo off
rem Tests Job Tracker's AI: the main provider (Claude Code) and each free backup that has a key in backend\.env.
rem Each gets one small request.
cd /d "%~dp0backend"
set PYTHONUTF8=1
echo Testing Job Tracker's AI providers, one small request each...
echo.
.venv\Scripts\python.exe -m app.check_ai
echo.
pause
