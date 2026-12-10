@echo off
rem Makes Job Tracker's public link work while Cloudflare WARP is on, or undoes that.
rem With WARP on, Tailscale reaches its public relays directly through WARP's tunnel, which drops the larger
rem packets, so pages stall. This tells Tailscale to always go through its own relay servers (DERP), which
rem works with WARP on or off: it sets TS_DEBUG_ALWAYS_USE_DERP=true in
rem %ProgramData%\Tailscale\tailscaled-env.txt and restarts the Tailscale service, so Windows asks for
rem administrator approval. Run it again to undo.
setlocal
net session >nul 2>&1
if not errorlevel 1 goto elevated
echo Windows will ask for administrator approval: this changes a Tailscale setting and restarts Tailscale.
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" || (echo Administrator approval was declined, so nothing changed.& pause)
exit /b 0

:elevated
set "ENVFILE=%ProgramData%\Tailscale\tailscaled-env.txt"
set "TMPFILE=%TEMP%\tailscaled-env-%RANDOM%.txt"
if not exist "%ProgramData%\Tailscale" (
    echo Tailscale isn't installed. Install it from https://tailscale.com/download/windows first.
    pause
    exit /b 1
)
set "ON="
if exist "%ENVFILE%" findstr /i /x /c:"TS_DEBUG_ALWAYS_USE_DERP=true" "%ENVFILE%" >nul && set "ON=1"
type nul > "%TMPFILE%"
if exist "%ENVFILE%" findstr /v /i /b /c:"TS_DEBUG_ALWAYS_USE_DERP=" "%ENVFILE%" >> "%TMPFILE%"
rem Copied, not moved, so the file keeps the Tailscale folder's permissions (only administrators can change it).
if defined ON goto turnOff
if exist "%ENVFILE%" >> "%TMPFILE%" echo(
echo TS_DEBUG_ALWAYS_USE_DERP=true>> "%TMPFILE%"
copy /y "%TMPFILE%" "%ENVFILE%" >nul
del "%TMPFILE%"
echo The WARP fix is on: Tailscale will always use its relay servers.
goto restart

:turnOff
choice /c YN /m "The WARP fix is on. Turn it off (Tailscale goes back to direct connections)"
if errorlevel 2 (
    del "%TMPFILE%"
    exit /b 0
)
copy /y "%TMPFILE%" "%ENVFILE%" >nul
del "%TMPFILE%"
echo The WARP fix is off.

:restart
echo Restarting Tailscale...
net stop Tailscale >nul 2>&1
net start Tailscale >nul 2>&1
if errorlevel 1 echo Tailscale didn't restart by itself; restart the computer to apply the change.
echo Waiting 30 seconds for Tailscale to reconnect, then checking the public link...
timeout /t 30 /nobreak >nul
echo.
cd /d "%~dp0backend"
set PYTHONUTF8=1
.venv\Scripts\python.exe -m app.check_public_link
echo.
pause
