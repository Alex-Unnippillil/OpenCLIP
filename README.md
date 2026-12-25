# Game Clip Master and OpenCLIP Gaming Studio

**[Start here on Windows 11](docs/getting-started.md)** · [Editor and shortcuts](docs/editor.md#review-and-trim) · [Troubleshooting](docs/getting-started.md#if-something-goes-wrong) · [Technical audit](docs/technical-audit.md)

Turn a recording into a highlight reel on your PC. **Game Clip Master** is the main Qt desktop. It can trim an existing video, capture a session, select moments and export MP4 without a model download. **[Gaming Studio](studio/README.md)** is a separate Tk application for OBS, model experiments and cinematic workflows. This independent project has no affiliation with Lenovo or the OpenCLIP maintainers.

## Start on Windows 11

**[Download the Windows x64 installer](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe)** · [SHA-256](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe.sha256) · [Release details](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest)

1. [Verify the download](docs/getting-started.md#published-installer), close older builds and run **OpenCLIP-Setup-x64.exe**. The unsigned installer includes Python and the desktop. It can need internet for FFmpeg and ffprobe. Follow your device policy.
2. Open **Game Clip Master** from Start. Look for **0.13.0** or later. Click **Check this PC**. A passing MP4 test with CPU encoding is enough to get started. You can leave recording, models and updates off.
3. Choose **Capture → Try demo**. Set the first cut to **In 1** and **Out 3**. Choose **Apply**, preview with **Ctrl+P** and export a new MP4 with **Ctrl+E**. [Follow the ten-second example](docs/getting-started.md#3-make-your-first-edit) for exact settings.
4. Press **Ctrl+S** to save a named edit. To continue an autosaved edit later, use **Capture → Resume draft**. Keep the original recordings.

**Other installation options** · [Source checkout](docs/getting-started.md#source-checkout) · [Offline kit](docs/windows.md#install-the-offline-kit) · [Recovery and updates](docs/windows.md#if-the-desktop-fails-to-open)

**Testing the next build?** The [0.13.1a1 walkthrough](docs/editor.md#combine-recordings-in-the-preview-build) covers batch import, [recovering moved recordings](docs/editor.md#restore-an-edit-after-moving-videos), screen and audio checks, and export recovery. These features are in the review build. The [public 0.13.0 installer](https://github.com/Alex-Unnippillil/OpenCLIP/releases/tag/windows-1312ca6f0bab) follows the steps above.

![Capture page with manual recording, automatic game clips and instant replay](docs/screens/capture.png)

## Choose a recording method

- **Saved footage.** Choose **Import video → Edit full recording** or [Auto highlights](docs/editor.md#automatically-select-moments). Use **Add video** to append another source.
- **OBS.** [Use an existing OBS replay buffer](docs/obs.md) to keep your scene, sound and encoder settings. [Auto-save League](docs/obs.md#save-league-plays-automatically) can save a replay on local score changes.
- **A game window.** Choose the game and events in [Game events](docs/compatibility.md). Confirm **Enable auto capture**. Switching away ends that session. **Stop** disarms the watcher.
- **A whole monitor.** Close private windows. Verify the monitor with **Settings → Recording devices → Test screen capture**. Start **Record** for a continuous video or [Instant replay](#instant-replay-in-the-desktop) for a rolling buffer. Audio starts off.

### Capture your first League highlight

1. On **Capture**, choose **Enable League scores** for player-specific kills, assists and deaths. This optional step downloads Riot’s public certificate once. No sign-in is required.
2. Leave **Game first**, **Suggest action clips** and **Minimize on start** checked. Click **Enable auto capture**, confirm and enter a match. The tray icon waits through the lobby and turns red when recording.
3. Play normally. **Score** labels come from local counter changes. **Suggested** labels identify bursts of activity that may be worth reviewing. **Ctrl+Alt+F8** keeps a play manually. Audio starts off.
4. Right-click the tray icon and choose **Stop capture**. Click the icon to review the saved timeline. Find earlier sessions in **Clip library**.

[Background recording and troubleshooting](docs/windows.md#record-in-the-background) · [Event sources, privacy and limits](docs/compatibility.md#optional-league-player-scores)

## Choose an editing workflow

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

### Run a reproducible offline check

Follow the [synthetic scan and render](docs/getting-started.md#optional-command-line-check) for a four-second, 720 × 1280 test with no recording. In PowerShell use `gcm.exe` or its full path. PowerShell reserves `gcm` for `Get-Command`.

To send a recording to an existing Studio installation from a checkout, use `.\tools\Scan-StudioRecording.ps1 -Source "$demo\game.mp4" -MarkAt 3` after the example. Refresh the Studio library. The bridge reads local CLI output and exports a new MP4.

## Instant replay in the desktop

Choose **Capture → Instant replay** to buffer the entire selected monitor. Review the monitor and audio setting first. This mode keeps running when you switch applications. Choose **Start buffering**, then **Ctrl+Alt+F8** or **Save moment** to keep the last 10 to 120 seconds. Press **Stop** to clear the temporary buffer and open the saved clips together. No marks means no saved video. Use **Enable auto capture** for a focused game window.

Motion detection and the optional prepared MobileCLIP2 and OpenCLIP models can also mark moments. Enter a scene to match or use the default combat, victory and objective prompts. These modes keep 70% before and 30% after a mark. Automatic saves in Instant replay are spaced at least three clip lengths apart. Manual marks always work independently.

Both native desktop replay paths use a rolling set of local one-second segments and a single background writer. The writer copies compressed video starting at the preceding keyframe, so a clip can contain less than one extra second of lead-in. Overlapping pending marks share a file up to twice the clip length plus a second. The database keeps every trigger. Already completed files are independent. The CLI retains exact trims.

### Live replay

Use PowerShell from the source checkout. The command captures the whole selected monitor for 20 seconds. Close private windows first.

```powershell
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm run-live --backend dxcam --monitor 0 --fps 30 --width 1920 --sample-fps 4 --duration 20 --mark-at 10 --pre 5 --post 3
```

Add `--hotkey` for Ctrl+Alt+F8. Recording audio requires an explicit input device. The default detector measures motion. Provision cached semantic weights before selecting `--vision openclip`. On a normal stop the recorder trims the saved windows and returns an EDL path. When no event fires, the JSON reports zero events and a null EDL. A session never invents a highlight.

## Data flow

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

## Tests

Install the [developer environment](docs/windows.md#provision-the-engine) with `.\tools\Install-GCM.ps1 -Dev -OpenVINO`. Run from the checkout root.

```powershell
.\.venv-gcm\Scripts\ruff.exe check .
.\.venv-gcm\Scripts\ruff.exe format --check .
.\.venv-gcm\Scripts\python.exe -m pytest -q
.\tests\windows-smoke.ps1
```

The CPU tests generate media at runtime, use mock embeddings and exercise a tiny local OpenVINO graph when that extra is installed. Windows and Ubuntu CI exercise the native Qt and classic Tk desktops, synthetic game events, manual capture, local OCR where available, all eight export styles and reversible archiving. Windows runs the PowerShell collectors against a synthetic folder and tests the offline kit in a separate environment. The Tk test skips on Linux without a display. Tests require no Lenovo installation, graphics card, account login or model download. See [synthetic model tests](docs/windows.md#optional-real-model-smoke-test) for a separate CPU integration check.

## What Lenovo has disclosed

[Lenovo support](https://pcsupport.lenovo.com/ca/en/solutions/ht517560-legion-space) describes automatic highlight and victory capture, style choices, adjustable duration, a library and manual recording. [US11007445B2](https://patents.google.com/patent/US11007445B2/en) describes techniques for curating game clips, including signals that can inform what to save or surface. The patent supplies context. Neither source establishes which model, runtime, device or algorithm a particular Legion Space release uses.

This is an original reference implementation. Its prompts, scoring equation, FFmpeg design and OpenVINO routing are independent engineering choices. No Lenovo binaries, checkpoints, private interfaces, gameplay or account credentials are distributed. There is no claim of OEM parity. Model and source licenses still apply.

## Open-source license

The original Game Clip Master code, tests, tools and documentation are under the [Apache License 2.0](LICENSE), including its Section 3 patent grant. See [NOTICE](NOTICE) for scope. The existing Gaming Studio and its workflow are excluded. Third-party dependencies, game assets and model weights retain their own terms.
