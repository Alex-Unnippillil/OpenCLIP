@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-gcm\Scripts\python.exe" (
    if exist "wheels.json" (
        echo Run tools\Install-Offline.ps1 in PowerShell first.
    ) else (
        echo Run tools\Install-GCM.ps1 in PowerShell first.
    )
    pause
    exit /b 1
)
".venv-gcm\Scripts\python.exe" -m game_clip_master desktop
if errorlevel 1 pause
