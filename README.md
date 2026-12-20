# Game Clip Master and OpenCLIP Gaming Studio

**[Download OpenCLIP-Setup-x64.exe for Windows](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe)** · [SHA-256](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe.sha256) · [Releases](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest)

Open the installer and launch **Game Clip Master** from Start. Python and the desktop are included. Setup needs internet if FFmpeg or ffprobe is missing. The build is unsigned. [Setup and recovery](docs/windows.md#windows-setup).

Independent, local-first Windows gaming and AI video workstation. Not affiliated with Lenovo or OpenCLIP maintainers. No proprietary Lenovo files, models or assets are redistributed.

![Game Clip Master 0.12 with auto capture, instant replay and manual recording](docs/screens/capture.png)

### Capture your first League highlight

1. On **Capture**, choose **Enable League scores** for player-specific kills, assists and deaths. This optional step downloads Riot’s public certificate once. No sign-in is required.
2. Leave **Game first**, **Suggest action clips** and **Minimize on start** checked. Click **Enable auto capture**, confirm and enter a match. The tray icon waits through the lobby and turns red when recording.
3. Play normally. **Score** labels come from local counter changes. **Suggested** labels identify bursts of activity that may be worth reviewing. **Ctrl+Alt+F8** keeps a play manually. Audio starts off.
4. Right-click the tray icon and choose **Stop capture**. Click the icon to review the saved timeline. Find earlier sessions in **Clip library**.

[Background recording and troubleshooting](docs/windows.md#record-in-the-background) · [Event sources, privacy and limits](docs/compatibility.md#optional-league-player-scores)

**Use OBS for League.** [Auto-save League](docs/obs.md#save-league-plays-automatically) uses local score changes to request a replay from an active OBS buffer. OBS handles the scene, encoding and sound. This avoids running a second video recorder.

**Keep the last play.** Open [Capture → OBS Replay](docs/obs.md) and use your OBS save hotkey. Pick the replays you want and choose **Edit selected**. Use [AI reel](docs/editor.md#build-a-highlight-reel) to pick moments across those clips and set a 15, 30 or 60-second limit. [AI finish](docs/editor.md#finish-highlights) helps choose a thumbnail, write the title and description and set transitions.

**Start with an automatic cut.** Choose [Import video → Auto highlights](docs/editor.md#automatically-select-moments), select saved OBS replays, or leave **Select highlights when I stop** on during a manual recording. Drag the ends of each cut to trim it, then drag the middle to change playback order. Automatic suggestions use local motion and audio. **AI reel** can refine your selection with a local model. Review the result before export.

**Try it without recording.** Choose **Capture → Try demo**, press **Space** and jump to a marked event. Split with **S**, undo with **Ctrl+Z**, then use **Ctrl+P** to review the finished sequence before **Export MP4**. [The editor guide](docs/editor.md) covers multi-source edits, draft recovery, ranked highlights, Legion metadata and local film generation.

## Start on Windows 11

1. Run the [Windows installer](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe) with your regular account. You can use the editor without installing models.
2. Try **Capture → Try demo**, trim a clip and choose **Export MP4**. To check a monitor before recording, choose **Settings → Recording devices → Test screen capture**. Switch between DXCam and Windows Capture if one fails.
3. Use [Cut tools](docs/cut-tools.md) to pick moments from the timeline by microphone level, motion, captions or game events. Review the matches and undo with **Ctrl+Z**. [Desktop updates](docs/windows.md#desktop-updates) are opt-in.

### Portable and developer installs

For a portable folder or source checkout, install **Python 3.12 x64** with Tcl/Tk, the Python launcher, and **FFmpeg** with ffprobe on PATH. Choose a fresh local folder with write access.

| Installation | PowerShell command from the project folder |
| --- | --- |
| Extracted Game-Clip-Master-Windows-x64-Python312 kit from [GitHub Actions](https://github.com/Alex-Unnippillil/OpenCLIP/actions) | `.\tools\Install-Offline.ps1` |
| [Source checkout](docs/windows.md) | `.\tools\Install-GCM.ps1` |
| Source with CUDA and OpenVINO for [optional AI models](docs/windows.md#model-provisioning) | `.\tools\Install-GCM.ps1 -Cuda -OpenVINO` |

The offline kit includes Qt playback, capture, OpenVINO, diagnostic wheels and the separate Studio modules used by the film worker. Python, FFmpeg, the full Studio application, PyTorch and pretrained weights are separate. On the first launch of an extracted kit, the launcher offers to install from its local wheels. The source installer uses the package index.

Double-click **Game-Clip-Master.cmd** or run `.\.venv-gcm\Scripts\gcm.exe desktop`.

### Choose an editing workflow

![Editing the built-in Skyline flight sequence](docs/screens/editor.png)

| Goal | Where to start |
| --- | --- |
| Adjust layout, colors, timeline visibility and preview frame rate | [Customize](docs/editor.md#customize-your-workspace) |
| Diagnose stutter or missed highlights | [System → Diagnostics](docs/performance.md#inspect-a-recording) or **Ctrl+Shift+D** |
| Measure exporter performance on your hardware | [System → Test export speed](docs/performance.md) |
| Keep just the last play using OBS hardware encoding | [Capture → OBS Replay](docs/obs.md) |
| Save moments with motion or a local scene prompt | [Capture → Instant replay](#instant-replay-in-the-desktop) |
| Cut several replays into one short video | [Editor → AI reel](docs/editor.md#build-a-highlight-reel) |
| Export the MP4, cover and optional text and subtitles in one folder | [AI finish → Apply + export package](docs/editor.md#finish-highlights) |
| Choose a thumbnail and edit transitions | [Editor → AI finish](docs/editor.md#finish-highlights) |
| Draft a title and description | [Editor → Titles](docs/editor.md#titles-and-descriptions) |
| Make a montage without downloads | **Import video → Find highlights → Motion + audio** |
| Find moments by description | **Settings → Search models**, then **Editor → Find highlights** |
| Make a reel from a spoken phrase | [Install English Whisper once](docs/editor.md#transcribe-and-cut-to-matches), then **Captions → Transcribe → Cut to matches** |
| Use timestamps from a recording | **Import video** accepts [Legion-style JSON](docs/editor.md#bring-in-legion-events) |
| Direct an anime sequence | **Editor → AI director** offers editable shots, optional local Ollama suggestions and [Wan VACE generation](docs/editor.md#local-generation-setup) |
| Recover an edit | **Editor → Drafts** |
| Shorten, punctuate or translate captions locally | [Captions → AI review](docs/editor.md#ai-caption-review) |
| Edit timed text and save SRT, ASS or selectable MP4 subtitles | [Editor → Captions](docs/editor.md#captions) |
| Export H.264, HEVC or AV1 with NVIDIA, Intel, AMD or CPU encoding | [MP4 settings](docs/editor.md#export-settings) next to **Export MP4** |
| Mix game, mic, music and narration | [Editor → Audio](docs/editor.md#audio-mixer) |
| Follow a moving subject in 9:16 | [Editor → Track](docs/editor.md#track-a-subject) |
| Keep the entire HUD in a vertical clip | **MP4 settings → 9:16 → Full frame with blurred background** |

### Make your first clip

1. Choose **Import video → Edit full recording**. In **Editor**, enter in and out points in seconds, press **Apply**, pick a style and export a new MP4. The original stays in place. Select **Save a copy** for an editable timeline.
2. Open **Game events** and choose your game and events. **Customize** lets you match a specific executable, change text cues or opt into League's local player scores. See [all ten game profiles and their limits](docs/compatibility.md). These presets need live gameplay validation.
3. Choose **Capture → Enable auto capture** and switch to a checked game. Automatic highlights use the focused game window. **Ctrl+Alt+F8** marks a moment. Switching away finalizes that session. Press **Stop** to disarm. All the plays from this run open together. If the game lost focus and resumed, a combined edit is also available in **Drafts**. Individual sessions stay in **Clip library**.
4. For a continuous recording, press **Record** at the top of **Capture**. This records the entire selected monitor until stopped or the time limit is reached. Audio starts off. Confirm the optional input under **Settings** before recording.

The native Qt desktop works without a model download. Its default detector reads visible announcements with local Windows OCR. For the classic Tk controls use **System → Advanced tools** or `gcm.exe desktop --classic`.

| Goal | Guide or command |
| --- | --- |
| Check the hardware | [Windows checklist](docs/windows.md#hardware-checklist) and `gcm.exe doctor --probe-encoders` |
| List sessions and inspect event times | `gcm.exe history` and `gcm.exe history --session ID` |
| Check local AI weights | `gcm.exe models --verify` |
| Inspect an existing Legion installation | [Read-only diagnostics](docs/diagnostics.md) |
| Tune prompts, HUD detection, audio and thresholds | [Scoring and timelines](docs/architecture.md) |
| Use OBS, local assistants or cinematic generation | [Gaming Studio](studio/README.md) in the source checkout |

The full Studio application and Game Clip Master use separate Python environments. An isolated helper runs the Studio film modules for the editor. The optional PowerShell bridge also exchanges media and JSON between the two applications. No game hook, memory access, Lenovo service or cloud account is needed.

### What Lenovo has disclosed

[Lenovo support](https://pcsupport.lenovo.com/ca/en/solutions/ht517560-legion-space) describes automatic highlight and victory capture, style choices, adjustable duration, a library and manual recording. [US11007445B2](https://patents.google.com/patent/US11007445B2/en) describes techniques for curating game clips, including signals that can inform what to save or surface. The patent supplies context. Neither source establishes which model, runtime, device or algorithm a particular Legion Space release uses.

This is an original reference implementation. Its prompts, scoring equation, FFmpeg design and OpenVINO routing are independent engineering choices. No Lenovo binaries, checkpoints, private interfaces, gameplay or account credentials are distributed. There is no claim of OEM parity. Model and source licenses still apply.

### Open-source license

The original Game Clip Master code, tests, tools and documentation are under the [Apache License 2.0](LICENSE), including its Section 3 patent grant. See [NOTICE](NOTICE) for scope. The existing Gaming Studio and its workflow are excluded. Third-party dependencies, game assets and model weights retain their own terms.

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

This installs the native desktop, model-free path, Windows capture, ONNX inspection and test tools. For the RTX 5080 and Intel AI Boost path, run `.\tools\Install-GCM.ps1 -Cuda -OpenVINO -Dev` in the same checkout. The installer provisions PyTorch from the official cu132 index **before** OpenCLIP. [Full installation and driver checks](docs/windows.md) explain what to do if a prerequisite fails.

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

### Instant replay in the desktop

Choose **Capture → Instant replay** to buffer the entire selected monitor. Review the monitor and audio setting first. This mode keeps running when you switch applications. Choose **Start buffering**, then **Ctrl+Alt+F8** or **Save moment** to keep the last 10 to 120 seconds. Press **Stop** to clear the temporary buffer and open the saved clips together. No marks means no saved video. Use **Enable auto capture** for a focused game window.

Motion detection and the optional prepared MobileCLIP2 and OpenCLIP models can also mark moments. Enter a scene to match or use the default combat, victory and objective prompts. These modes keep 70% before and 30% after a mark. Automatic saves in Instant replay are spaced at least three clip lengths apart. Manual marks always work independently.

Both native desktop replay paths use a rolling set of local one-second segments and a single background writer. The writer copies compressed video starting at the preceding keyframe, so a clip can contain less than one extra second of lead-in. Overlapping pending marks share a file up to twice the clip length plus a second. The database keeps every trigger. Already completed files are independent. The CLI retains exact trims.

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

The CPU tests generate media at runtime, use mock embeddings and exercise a tiny local OpenVINO graph when that extra is installed. Windows and Ubuntu CI exercise the native Qt and classic Tk desktops, synthetic game events, manual capture, local OCR where available, all eight export styles and reversible archiving. Windows runs the PowerShell collectors against a synthetic folder and tests the offline kit in a separate environment. The Tk test skips on Linux without a display. Tests require no Lenovo installation, graphics card, account login or model download. See [synthetic model tests](docs/windows.md#optional-real-model-smoke-test) for a separate CPU integration check.
