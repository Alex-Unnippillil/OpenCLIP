# Game Clip Master and OpenCLIP Gaming Studio

Independent, local-first Windows gaming and AI video workstation. Not affiliated with Lenovo or OpenCLIP maintainers. No proprietary Lenovo files, models or assets are redistributed.

## Start on Windows 11

Install **Python 3.12 x64** with Tcl/Tk, the Python launcher, and **FFmpeg** with ffprobe on PATH. Choose a fresh local folder with write access.

| Installation | PowerShell command from the project folder |
| --- | --- |
| Extracted Game-Clip-Master-Windows-x64-Python312 kit from [GitHub Actions](https://github.com/Alex-Unnippillil/OpenCLIP/actions) | `.\tools\Install-Offline.ps1` |
| [Source checkout](docs/windows.md) | `.\tools\Install-GCM.ps1` |
| Source with CUDA and OpenVINO for [optional AI models](docs/windows.md#model-provisioning) | `.\tools\Install-GCM.ps1 -Cuda -OpenVINO` |

The offline kit includes the engine, desktop, Windows capture, OpenVINO and diagnostic wheels. Python, FFmpeg, Studio, PyTorch and pretrained weights are separate. Installation from source uses the package index. Normal launches do no provisioning.

Double-click **Game-Clip-Master.cmd** or run `.\.venv-gcm\Scripts\gcm.exe desktop`.

1. Choose **Capture** and browse to a local recording. Enter a mark inside it in seconds. Use **Scan recording**. The default motion heuristic needs no model or account.
2. In **Review & export**, pick a clip, preview its first frame, adjust the in and out points in seconds and click **Apply trim**. Reorder or remove clips, choose 16:9 or 9:16 and export a new MP4. **Save a copy** saves an editable JSON timeline.
3. **Sessions** reopens the original scan. Each export also saves the edited list in the local `edits` folder. **System** shows the last scan result, session details, device checks, model verification or input device IDs.

For live use, select the monitor (numbered from zero), then **Start replay**, **Mark now** and **Stop**. Enable Ctrl+Alt+F8 before starting to mark a moment without switching windows. Capture includes the entire monitor. Leave the live audio ID empty for silent capture. A selected input can be a microphone. The audio scoring switch controls detection. Existing file audio is preserved during export regardless of that switch.

| Goal | Guide or command |
| --- | --- |
| Check the hardware | [Windows checklist](docs/windows.md#hardware-checklist) and `gcm.exe doctor --probe-encoders` |
| List sessions and inspect event times | `gcm.exe history` and `gcm.exe history --session ID` |
| Check local AI weights | `gcm.exe models --verify` |
| Inspect an existing Legion installation | [Read-only diagnostics](docs/diagnostics.md) |
| Tune prompts, HUD detection, audio and thresholds | [Scoring and timelines](docs/architecture.md) |
| Use OBS, local assistants or cinematic generation | [Gaming Studio](studio/README.md) in the source checkout |

Studio and Game Clip Master use separate Python environments. The optional PowerShell bridge exchanges media and JSON between them. No game hook, memory access, Lenovo service or cloud account is needed.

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

Add `--hotkey` for Ctrl+Alt+F8. The command captures a whole monitor. Close private windows first. Recording audio requires an explicit input device. The default detector measures motion. Provision cached semantic weights before selecting `--vision openclip`. On a normal stop the recorder trims the saved windows and returns an EDL path. When no event fires, the JSON reports zero events and a null EDL. A session never invents a highlight.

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

The CPU tests generate media at runtime, use mock embeddings and exercise a tiny local OpenVINO graph when that extra is installed. Windows and Ubuntu CI also exercise Tk through scan, preview, trim, export and reopen. Windows runs the PowerShell collectors against a synthetic folder and tests the offline kit in a separate environment. The Tk test skips on Linux without a display. Tests require no Lenovo installation, graphics card, account login or model download. See [synthetic model tests](docs/windows.md#optional-real-model-smoke-test) for a separate CPU integration check.
