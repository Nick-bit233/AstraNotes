@echo off
cd /d "%~dp0"
if exist ".local\desktop\AstraNotes.exe" (
  start "" ".local\desktop\AstraNotes.exe"
  exit /b 0
)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" app.py --open
) else (
  python app.py --open
)
if errorlevel 1 pause
