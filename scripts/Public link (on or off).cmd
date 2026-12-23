@echo off
rem Turns Job Tracker's public link on or off. The link is a Tailscale Funnel address
rem (https://<this-pc>.<your-tailnet>.ts.net) that opens the app from anywhere, as long as this computer is on
rem and the app is running. Anyone can load the page, so you sign in as usual; through the link, sign-ups are
rem closed and the API docs are hidden.
rem Needs Tailscale (https://tailscale.com/download/windows), signed in. No administrator rights needed.
setlocal
set "TS=%ProgramFiles%\Tailscale\tailscale.exe"
if not exist "%TS%" set "TS=tailscale"
"%TS%" version >nul 2>&1
if errorlevel 1 (
    echo Tailscale isn't installed yet. Install it from https://tailscale.com/download/windows,
    echo sign in, then double-click this file again.
    echo.
    pause
    exit /b 1
)
"%TS%" funnel status 2>nul | findstr /i /c:"Funnel on" >nul
if not errorlevel 1 goto isOn

echo Turning on Job Tracker's public link...
echo ^(If the private link was on, this replaces it: anyone with the address now reaches the sign-in page.^)
echo The first time, Tailscale asks you to allow Funnel: open the link it shows
echo ^(Ctrl+click it, or copy it into your browser^), allow Funnel, and this carries on.
echo.
"%TS%" funnel --bg 8000
if errorlevel 1 (
    echo.
    echo That didn't work. Check that Tailscale is signed in ^(its icon by the clock^), then try again.
    echo If it says access is denied, right-click this file and choose Run as administrator.
    echo.
    pause
    exit /b 1
)
echo.
echo Done. Job Tracker is public at the https address below. It stays on after restarts.
echo.
"%TS%" funnel status
echo.
pause
exit /b 0

:isOn
echo Job Tracker's public link is on:
echo.
"%TS%" funnel status
echo.
choice /c YN /m "Turn it off"
if errorlevel 2 exit /b 0
"%TS%" funnel --https=443 off
echo.
"%TS%" funnel status 2>nul | findstr /i /c:"Funnel on" >nul
if errorlevel 1 (echo The public link is off.) else (echo That didn't work: the public link is STILL ON. Try again, or sign out of Tailscale.)
echo.
pause
