@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting Screen Time Monitor...
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw "windows\app.py"
) else (
  start "" python "windows\app.py"
)
echo Started. Check the system tray icon, then open http://127.0.0.1:8765/
