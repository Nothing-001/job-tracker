@echo off
rem Replaces Job Tracker's secrets: a new JWT_SECRET (everyone signs in again), a new TOKEN_ENCRYPTION_KEY (the
rem Gmail tokens are re-encrypted with it, so Gmail stays connected) and, if you paste one, a new Google client
rem secret. Nothing secret is shown. The database is copied to backend\data\backups first.
rem It stops Job Tracker, makes the change, and starts Job Tracker again in the background.
setlocal
cd /d "%~dp0..\backend"
echo Stopping Job Tracker...
call "%~dp0..\Stop Job Tracker.cmd"
echo.
.venv\Scripts\python.exe -m app.rotate_secrets
if errorlevel 1 (
    echo.
    echo Nothing was changed.
    pause
    exit /b 1
)
echo.
echo Starting Job Tracker again in the background...
start "" wscript.exe "%~dp0..\Start in background.vbs"
echo Done. Sign in again on each device.
echo.
pause
