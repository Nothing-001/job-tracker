@echo off
rem Rehearses a restore: opens a copy of the newest daily backup with the app, as a restore would, and checks
rem that every page loads and your data is all there. It never touches your database or the backups themselves,
rem and it works while Job Tracker is running. The app also does this by itself once a week (Settings, Backups).
cd /d "%~dp0backend"
set PYTHONUTF8=1
echo Checking that the newest backup restores...
echo.
.venv\Scripts\python.exe -m app.check_restore
echo.
pause
