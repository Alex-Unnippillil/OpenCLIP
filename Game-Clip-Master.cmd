@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-gcm\Scripts\python.exe" (
    if not exist "wheels.json" (
        echo Run .\tools\Install-GCM.ps1 in PowerShell first.
        goto failure
    )
    echo Game Clip Master - first launch
    echo Setup needs the Python 3.12 x64 launcher with Tcl/Tk.
    echo It installs local wheels into .venv-gcm inside this folder.
    choice /C YN /M "Install the offline kit now"
    if errorlevel 2 exit /b 0
    if not errorlevel 1 goto failure
    powershell.exe -NoProfile -File ".\tools\Install-Offline.ps1"
    if errorlevel 1 goto failure
)
where.exe /Q ffmpeg.exe
if errorlevel 1 goto media
where.exe /Q ffprobe.exe
if errorlevel 1 goto media
goto launch

:media
echo FFmpeg or ffprobe is missing from PATH. Install both for preview and export.
echo See docs\windows.md. You can still open Settings and System.
:launch
".venv-gcm\Scripts\python.exe" -m game_clip_master desktop
if errorlevel 1 goto failure
exit /b 0

:failure
echo See docs\windows.md for installation and troubleshooting.
pause
exit /b 1
