@echo off
rem Forgot your Job Tracker email or password? This shows your account's email and lets you choose a new
rem password. It works only on this computer. The app can keep running while you use it.
cd /d "%~dp0..\backend"
set PYTHONUTF8=1
.venv\Scripts\python.exe -m app.reset_password
echo.
pause
