@echo off
rem Stops Job Tracker: the background one. Gmail sync and job checks pause until it's started again.
set found=
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:"127\.0\.0\.1:8000 .*LISTENING"') do (
  taskkill /PID %%p /T /F >nul 2>&1 && set found=1
)
if defined found (echo Job Tracker stopped.) else (echo Job Tracker wasn't running.)
timeout /t 3 >nul
