@echo off
rem Stops Job Tracker: the window started by "Start Job Tracker", or the background one. Gmail sync and job
rem checks pause until it's started again. Also closes a website dev server (port 5173) left from older versions.
set found=
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:"127\.0\.0\.1:8000 .*LISTENING" /c:"127\.0\.0\.1:5173 .*LISTENING" /c:"\[::1\]:5173 .*LISTENING"') do (
  taskkill /PID %%p /T /F >nul 2>&1 && set found=1
)
if defined found (echo Job Tracker stopped.) else (echo Job Tracker wasn't running.)
timeout /t 3 >nul
