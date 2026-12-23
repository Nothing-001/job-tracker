@echo off
rem Turns Job Tracker's private link on or off. The private link is the same address as the public one
rem (https://<this-pc>.<your-tailnet>.ts.net), but only devices signed in to your Tailscale account can open it:
rem nobody on the internet even reaches the sign-in page. Install Tailscale on your phone and sign in to use it.
rem Google Calendar's servers can't reach a private link, so a Google Calendar subscription to the calendar feed
rem only updates while the public link is on. Turning this on turns the public link off, and the other way round.
rem Needs Tailscale (https://tailscale.com/download/windows), signed in. No administrator rights needed.
setlocal
cd /d "%~dp0..\backend"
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
set "MODE=off"
for /f %%m in ('.venv\Scripts\python.exe -m app.public_link 2^>nul') do set "MODE=%%m"
if "%MODE%"=="private" goto isOn

if "%MODE%"=="public" (
    echo The public link is on: turning it off first...
    "%TS%" funnel --https=443 off >nul
)
echo Turning on Job Tracker's private link...
"%TS%" serve --bg 8000
if errorlevel 1 (
    echo.
    echo That didn't work. Check that Tailscale is signed in ^(its icon by the clock^), then try again.
    echo.
    pause
    exit /b 1
)
echo.
echo Done. Devices signed in to your Tailscale open Job Tracker at the https address above.
echo On your phone: install Tailscale, sign in with the same account, then open that address.
echo.
pause
exit /b 0

:isOn
echo Job Tracker's private link is on:
echo.
"%TS%" serve status
echo.
choice /c YN /m "Turn it off"
if errorlevel 2 exit /b 0
"%TS%" serve --https=443 off
echo.
for /f %%m in ('.venv\Scripts\python.exe -m app.public_link 2^>nul') do set "MODE=%%m"
if "%MODE%"=="off" (echo The private link is off.) else (echo That didn't work: the private link is STILL ON. Try again, or sign out of Tailscale.)
echo.
pause
