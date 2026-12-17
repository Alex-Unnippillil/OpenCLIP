@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run launch.ps1 to install dependencies first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
