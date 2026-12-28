@echo off
rem Walks you through the sites that reach you only by job-alert email (LinkedIn, Naukri, Indeed and the other job
rem boards, and the careers sites the app can't read): it opens each one's page in your browser, one at a time, and
rem says what to switch on there. It never signs in or clicks for you. What you mark done is remembered.
rem Run it again with --all to go through every site again.
setlocal
cd /d "%~dp0..\backend"
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe -m app.alert_setup %*
echo.
pause
