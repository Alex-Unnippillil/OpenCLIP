# Game Clip Master and OpenCLIP Gaming Studio

Independent, local-first Windows gaming and AI video workstation. Not affiliated with Lenovo or OpenCLIP maintainers. No proprietary Lenovo files, models or assets are redistributed.

**Windows 11 quick launch** — Install Python 3.12 x64 with Tcl/Tk and FFmpeg with ffprobe. From a source checkout run `.\tools\Install-GCM.ps1` in PowerShell. From the extracted **Game-Clip-Master-Windows-x64-Python312** GitHub Actions artifact run `.\tools\Install-Offline.ps1` instead. Use a fresh, writable local folder. The artifact includes the engine, Windows capture, OpenVINO and diagnostic wheels. It needs no package index. It excludes Python, FFmpeg, Studio and pretrained weights.

Double-click **Game-Clip-Master.cmd**. Choose a local recording, enter a mark in seconds and click **Scan recording**. Preview the result, adjust the in and out points, and export an MP4. To try a live replay, use **Start replay**, **Mark now**, then **Stop**. Capture includes the entire selected monitor. An empty audio ID leaves live audio off. No model or account is required for motion detection.

For the optional OBS, local assistant and video generation tools, see [Gaming Studio](studio/README.md) in the source checkout. Each desktop app has a separate environment.

## Game Clip Master

The [existing Studio](studio/README.md) provides the Windows desktop interface and OBS controls. The separate **Game Clip Master** engine adds compressed replay capture, offline analysis, SQLite history, JSON editing and read-only diagnostics. It uses its own Python environment. Studio's OpenCLIP 3.x requirements remain independent of this engine's 4.x stack.

| Goal | Start here |
| --- | --- |
| Verify an installation | [Windows setup](docs/windows.md) and `gcm.exe doctor` |
| Reopen a previous scan | Desktop **Sessions** or `gcm.exe history` |
| Verify local AI checkpoints | Desktop **System** or `gcm.exe models --verify` |
| Try a local recording | `gcm scan-file` and `gcm render-edl` |
| Record an event | `gcm run-live` with a finite duration or Ctrl+C |
| Inventory an existing Legion installation | [Read-only diagnostics](docs/diagnostics.md) |
| Extend the detectors | [Signal timing, scoring and model hooks](docs/architecture.md) |
| Validate a physical PC | [Hardware checklist](docs/windows.md#hardware-checklist) |

### What Lenovo has disclosed

[Lenovo support](https://pcsupport.lenovo.com/ca/en/solutions/ht517560-legion-space) describes automatic highlight and victory capture, style choices, adjustable duration, a library and manual recording. [US11007445B2](https://patents.google.com/patent/US11007445B2/en) describes techniques for curating game clips, including signals that can inform what to save or surface. The patent supplies context. Neither source establishes which model, runtime, device or algorithm a particular Legion Space release uses.

This is an original reference implementation. Its prompts, scoring equation, FFmpeg design and OpenVINO routing are independent engineering choices. No Lenovo binaries, checkpoints, private interfaces, gameplay or account credentials are distributed. There is no claim of OEM parity. Model and source licenses still apply. This repository currently has no project license file.

In PowerShell use `gcm.exe` or `game-clip-master` when the engine environment is active. PowerShell reserves the short name `gcm` for `Get-Command`. The examples use the executable path directly.

### Windows 11 quick start

Use x64 Python 3.12 with the `py` launcher and Git. Python 3.11–3.13 are supported. From a fresh PowerShell window inspect the package details first.

```powershell
winget show --id Gyan.FFmpeg -e
winget install -e --id Gyan.FFmpeg
```

**Close and reopen PowerShell** so it sees the updated PATH. Target FFmpeg 9.1 with ffprobe, or use 8.1 or newer. For an existing checkout, switch to the feature branch after fetching it. For a fresh checkout run the following.

```powershell
git clone --branch feat/game-clip-master-mvp https://github.com/Alex-Unnippillil/OpenCLIP.git
Set-Location OpenCLIP
ffmpeg -version
ffprobe -version
.\tools\Install-GCM.ps1 -Dev
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm doctor
```

This installs the model-free path, Windows capture, ONNX inspection and test tools. For the RTX 5080 and Intel AI Boost path, run `.\tools\Install-GCM.ps1 -Cuda -OpenVINO -Dev` in the same checkout. The installer provisions PyTorch from the official cu132 index **before** OpenCLIP. [Full installation and driver checks](docs/windows.md) explain what to do if a prerequisite fails.

### Run a reproducible offline check

This exercise creates a six-second synthetic recording in a new temporary folder. Manual marks are independent of automatic scores. The scan reads the original and records its path in the EDL. The renderer refuses an existing output path.

```powershell
$demo = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory $demo | Out-Null
ffmpeg -v error -f lavfi -i "testsrc2=size=640x360:rate=30:duration=6" -c:v libx264 "$demo\game.mp4"
$scan = & $gcm scan-file "$demo\game.mp4" --mark-at 3 --pre 2 --post 2 --ratio 9:16 --home $demo | ConvertFrom-Json
& $gcm render-edl $scan.edl "$demo\vertical.mp4" --home $demo
ffprobe -v error -show_entries stream=width,height,avg_frame_rate "$demo\vertical.mp4"
```

Expect 1080 × 1920 at 30 FPS. For Studio integration, pass a finished recording to `.\tools\Scan-StudioRecording.ps1 -Source "$demo\game.mp4" -MarkAt 3`. The bridge invokes the isolated CLI, reads its JSON, and exports a new MP4 into Studio's local exports folder. Refresh the Studio library. Nothing is injected into the running GUI.

### Live replay

```powershell
& $gcm run-live --backend dxcam --monitor 0 --fps 30 --width 1920 --sample-fps 4 --duration 20 --mark-at 10 --pre 5 --post 3
```

The command captures a whole monitor. Close private windows first. Recording audio requires an explicit input device. The default detector measures motion. Provision cached semantic weights before selecting `--vision openclip`. On a normal stop the recorder trims the saved windows and returns an EDL path. When no event fires, the JSON reports zero events and a null EDL. A session never invents a highlight.

### Data flow

```mermaid
flowchart TD
    A[Windows capture] --> B[Frame clock]
    B --> C[FFmpeg segment ring]
    B --> D[Bounded sampler]
    E[Local video] --> D
    D --> F[Motion or image model]
    F --> G[Temporal scorer]
    H[Audio and HUD hooks] --> G
    G --> I[(SQLite history)]
    G --> J[Event windows]
    J --> C
    C --> K[JSON edit list]
    E --> K
    K --> L[FFmpeg render]
    L --> M[MP4 or Studio library]
```

Local session data defaults to `%LOCALAPPDATA%\GameClipMaster`. It contains `clips.sqlite3` and per-session edit lists and live clips. Choose `--home` for another location. Keep source media available for offline edits. Model provisioning, package installs and optional Windows signature validation can require network access. No model download is requested by ordinary scans or capture.

### Tests

```powershell
.\.venv-gcm\Scripts\ruff.exe check .
.\.venv-gcm\Scripts\ruff.exe format --check .
.\.venv-gcm\Scripts\python.exe -m pytest -q
.\tests\windows-smoke.ps1
```

The CPU tests generate media at runtime, use mock embeddings and exercise a tiny local OpenVINO graph when that extra is installed. The Windows job checks the real PowerShell collectors with a synthetic folder. No test needs a display, an installed Lenovo product, a video card, account login or model download.
