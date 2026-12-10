@echo off
rem Checks Job Tracker's public link step by step (Tailscale, the app, the address, the internet) and says
rem which step fails. The report is also saved to backend\data\logs\public-link-check.txt.
cd /d "%~dp0backend"
set PYTHONUTF8=1
echo Checking Job Tracker's public link. This takes up to three minutes: if Cloudflare WARP is on,
echo it is switched off for about a minute to compare, then back on.
echo.
.venv\Scripts\python.exe -m app.check_public_link
echo.
pause
