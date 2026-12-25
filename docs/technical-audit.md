# OpenCLIP technical audit

**Review date** 24 December 2026

**Baseline** [0a80176](https://github.com/Alex-Unnippillil/OpenCLIP/tree/0a801764764e0c7cf703eb631e4a2bb93f5c2fa5) on `main`, 212 tracked paths including 155 Python files

**Changes and current checks** [Pull request #2](https://github.com/Alex-Unnippillil/OpenCLIP/pull/2) · [Files changed](https://github.com/Alex-Unnippillil/OpenCLIP/pull/2/files) · [Windows walkthrough](getting-started.md)

## Decision

Start validation with the model-free desktop and a short recording you can safely discard. The priority fixes protect edits, prevent misleading setup success and correct video selection at trim boundaries. [Windows 0.13.0](https://github.com/Alex-Unnippillil/OpenCLIP/releases/tag/windows-1312ca6f0bab) shipped from [1312ca6](https://github.com/Alex-Unnippillil/OpenCLIP/commit/1312ca6f0babe2f76fa7eb0dfc11e6648d987566) after the [desktop and installer checks](https://github.com/Alex-Unnippillil/OpenCLIP/actions/runs/51696283074) and [Studio checks](https://github.com/Alex-Unnippillil/OpenCLIP/actions/runs/51696282866) passed. The physical checks listed below remain outstanding. A hosted Windows job cannot establish the quality of game detection, audio routing or accelerated capture on a particular PC.

The review covered the repository layout, entry points, dependency declarations, install scripts and CI, CLI, media handling, project and history storage, Qt and Tk workflows, capture and replay interfaces, optional model boundaries, tests and user documentation. It concentrated on paths that could lose work, produce misleading output or block a first-time user. The changes preserve the local application model, explicit capture choice, existing edit format and separate Studio environment. See [NOTICE](../NOTICE) for scope. This is a functional review with targeted regression testing. It cannot establish the absence of all defects or certify accessibility.

## Follow-up review for 0.13.1a1

These changes follow the 0.13.0 release. Follow the [preview walkthrough](editor.md#combine-recordings-in-the-preview-build) to exercise them.

| Impact | Reproduction | Correction and evidence |
| --- | --- | --- |
| High | A saved microphone number can identify a different input after a device change. | The Qt desktop saves the device name and host interface with the index and rechecks them and the requested format before opening a stream. Old number-only selections start off. [Pipeline tests](../tests/test_pipeline.py) simulate a replacement before manual and replay capture. Identically named endpoints still require a listening check. |
| High | A hardware encoder passes a short trial but fails on a later cut. | [Rendering](../src/game_clip_master/editor/render.py) discards the failed attempt and can rebuild the entire edit in software on Auto. [Regression tests](../tests/test_export_profiles.py) simulate the second-cut failure, validate a real CPU export and cover cancellation, disk errors and explicit device selection. |
| Medium | A library history error can make a completed MP4 appear lost. Failed renders leave internal edit snapshots. | The UI and CLI report a separate history warning. The editor keeps the open and reveal actions for a finished file, proposes unused names and removes the failed attempt's snapshot. [Desktop tests](../tests/test_workspace.py) preserve an existing file and inject database and cancellation failures. |
| Medium | Combining files required repeatedly opening the picker and checking each file separately. | The [import dialog](../src/game_clip_master/ui/imports.py) accepts local video selections, supports keyboard ordering and checks each distinct file before publishing the group. Tests cover damaged input, a final cancellation, mixed URL drops, undo and draft recovery. |
| Medium | Enabling the live statistics bar during a preview or export raised a missing recording counter error in the first preview revision. | [Diagnostics](../src/game_clip_master/ui/diagnostics.py) now distinguish encoding from capture. Tests exercise the live bar with partial metrics and check that a CPU retry exposes only known encoder names. |

## Findings addressed in 0.13.0

High means a credible risk of losing work, an unusable installation or incorrect media. Medium means a recoverable error, access barrier, unexpected disclosure or repeated cost in a common workflow. Each row links to the implementation or regression evidence.

| Impact | Reproduction or observation | Change and verification |
| --- | --- | --- |
| High | Make a cut, make the draft destination unwritable, then switch projects or close. A failed timer save could leave the most recent change behind. | [Editor](../src/game_clip_master/ui/library.py) keeps failure state, retries and blocks a failed switch. [Close](../src/game_clip_master/ui/main.py) defaults to keeping the window open. **Save a copy** provides a recovery path. [Tests](../tests/test_workspace.py) inject a failed replace, check the previous JSON and verify the rescued edit. |
| High | In a three-second, 10 fps source, exporting 2.92–3.00 s at 30 fps could fail with “Source has no video stream”. A cut inside a frame could show the following picture. | [Renderer](../src/game_clip_master/editor/render.py) keeps pre-roll, trims by timestamp before frame-rate conversion and aligns audio. [Paused preview](../src/game_clip_master/editor/timeline.py) uses the same video clock. [Tests](../tests/test_export_profiles.py) check red/blue frame identity, both export paths and accumulated frame counts. |
| High | A transport stream starting five seconds away from zero could yield no picture after seeking. In a Matroska sample the container length included the positive timestamp offset. | [Probe](../src/game_clip_master/media.py) accounts for the Matroska offset when stream duration is unavailable. TS input uses a bounded ten-second lead-in. Probe and FFmpeg mapping avoid selecting attached cover art as gameplay. [Offset regressions](../tests/test_export_profiles.py) cover TS and MKV. |
| High | A successful package install or inventory could leave the user unable to make an MP4. Model readiness did not answer whether the desktop could encode and decode. | [Doctor](../src/game_clip_master/doctor.py) exercises a temporary H.264/AAC file. [Source](../tools/Install-GCM.ps1), [offline](../tools/Install-Offline.ps1) and [managed](../tools/launch_windows.py) checks require functioning tools. [Tests](../tests/test_media_check.py) include missing tools, timeout, cleanup and independent CUDA policy. |
| High | Studio could clamp an interval beginning just beyond EOF to an inverted range. A valid but very late trim on a 10 fps test source produced a 261-byte file with no video. An interrupted job could expose a partial result. | [Studio core](../studio/core.py) rejects invalid intervals, checks for empty streams and publishes from a temporary directory without replacing an existing file. [Tests](../studio/test_reliability.py) cover header-only output, a simulated encoder interruption and an occupied destination. |
| Medium | Broken or wrongly shaped Studio settings prevented normal startup. Game-list initialization also saved settings unnecessarily. | [Studio app](../studio/app.py) starts with a warning, avoids startup writes and keeps game-list changes temporary until repair. [Settings](../studio/core.py) support UTF-8 BOM and uniquely staged writes. [Recovery instructions](../studio/README.md#install-and-start-windows-11) preserve the damaged original. |
| Medium | Space activated playback instead of the focused button. Twenty visible inputs lacked explicit names in the six-page Qt check. Reordering and a custom timeline favoured mouse use. | [Keyboard and field names](../src/game_clip_master/ui/library.py), [timeline keys](../src/game_clip_master/ui/sequence.py), focus styling and selectable status now support keyboard operation. [Regression tests](../tests/test_workspace.py) exercise activation, naming, reordering, seeking, navigation and the media check. [Shortcut reference](editor.md#review-and-trim) |
| Medium | Malformed edit times, extreme durations, excessive JSON nesting and stale preview jobs could disrupt an open edit or exceed the range of Qt millisecond controls. | [Edit validation](../src/game_clip_master/editor/__init__.py) checks numeric limits and errors. The desktop checks duration before replacing an edit, cancels stale results and resets project caches. Test with a 3,000,000-second interval and check the old timeline is still active. |
| Medium | A replay sidecar with invalid score, post-roll or game identity could interfere with Studio's queue. | [Queue](../studio/cinematic.py) checks local file type, size, game and finite numeric ranges. [Malformed-sidecar test](../studio/test_reliability.py) keeps valid neighbours available and verifies media comes from the paired file. |
| Medium | Copying or exporting media could carry source titles, stream labels and chapters into a shared video. | Export paths explicitly drop inherited metadata, including [direct and assembled exports](../src/game_clip_master/editor/render.py), [draft paths](../src/game_clip_master/editor/drafts.py) and [Studio clips](../studio/core.py). Inspect visible pixels, spoken audio, optional captions and explicit titles separately. Remux can retain all audio tracks. |
| Medium | Completed offline marks used individual commits and attachment updates. Repeat sources were probed more than once. A stop at the last progress callback could be missed. | [Import](../src/game_clip_master/moments.py) reuses probe results and checks cancellation before publishing. [Storage](../src/game_clip_master/storage/__init__.py) batches complete rows in a transaction. Live marks keep their immediate commits. [Tests](../tests/test_moments.py) count transactions and exercise rollback and cancellation. |
| Medium | Repainting scanned every caption. Paging or resizing rebuilt all searchable filenames. Studio probed the same recording for each montage segment, sometimes encoding earlier clips before finding an invalid later one. | [Timeline](../src/game_clip_master/ui/sequence.py) seeks to the visible cues by binary search. Library loading avoids one intermediate row list and only builds case-folded search keys when needed. [Search test](../tests/test_workspace.py) checks Unicode, paging and refresh. [Studio](../studio/test_reliability.py) probes once and validates the full queue before encoding. |
| Medium | The README repeated three starts and sent new users to an old feature branch. Setup mixed a required media check with an optional hardware target. Studio documentation contradicted implemented model and test paths. | [README](../README.md) now leads to one [walkthrough](getting-started.md). It distinguishes installer, review kit and source, names expected results and documents keyboard use, storage, backup and recovery. [Studio architecture](../studio/ARCHITECTURE.md) describes current interfaces. |

## Release candidate 0.13.0

| Impact | What failed | Correction and verification |
| --- | --- | --- |
| High | Typing In or Out then changing cuts, saving or exporting without Apply could lose the trim or render the previous interval. | [Desktop tests](../tests/test_workspace.py) cover row changes, invalid points, Esc, undo, Ctrl+S and direct MP4 export. Unchanged bounds keep their original precision. Mouse and numeric trims share duration validation. The [installed desktop exercise](../tools/windows_check.py) enters the bounds directly. |
| High | Changing libraries could keep autosave aimed at the old folder. A missing recording could replace a usable open project. Broken drafts could crowd out valid entries. | [Editor](../src/game_clip_master/ui/library.py) saves pending edits before switching, moves future drafts to the chosen library and checks referenced files before replacing a timeline. Resume skips invalid drafts. Tests include eleven malformed entries and a missing source. |
| Medium | An installed FFmpeg executable could lack the required codecs. The installer would skip the private copy and fail later. | [Setup](../tools/setup_windows.py) checks for exact libx264 and AAC entries and a responding ffprobe before reusing either. [Tests](../tests/test_setup.py) exercise real tools, a timeout, a misleading encoder name and an incorrect download checksum. The managed launch still runs an end-to-end media check. |
| Medium | Repeated encoder negotiation could retry software for every failed hardware probe or reuse stale results. A listed inference device might not work. | [PC checks](../src/game_clip_master/doctor.py) try each available encoder once, reset cached selections and distinguish actual passes from fallback. [Plugin checks](../src/game_clip_master/vision/openvino.py) compile and validate a small graph in an isolated worker on each named device. [Tests](../tests/test_media_check.py) cover software failure, optional device failure and a real CPU plugin. |

The local PC check passed H.264/AAC, libx264 at 1080p30 and OpenVINO on CPU. No physical NVIDIA or Intel NPU result was available. Repeated the guide with the Apply step omitted and Ctrl+S for saving. The ten-second export still had 300 frames and audio and decoded without errors. The six-page offscreen layout check ran at Qt scale factors 1, 1.5 and 2. Physical display and screen-reader checks remain separate.

## Measurements and test design

- **Baseline on Linux.** In isolated Python 3.12 environments, 220 Game Clip Master tests passed, one classic Tk test required a display, and 27 Studio tests passed. The baseline passed despite the edge cases above. The main local test environment used FFmpeg/ffprobe 7.1.6. Windows CI uses the project's specified FFmpeg build.
- **Offline database work.** Seven alternating runs per method inserted 500 complete events into fresh SQLite WAL databases. Event rows were counted after each run. The old loop used `event`, `attach` and a final commit. The batch used `import_clips`. SQLite tracing counted **501 versus 1 commits** including that final commit. Median times for this loop were **9.01 versus 1.54 ms**. The measurement excludes decoding, application startup, EDL writing and session setup. Disk, journal and synchronization costs vary. The regression test checks the transaction count rather than elapsed time.
- **Desktop.** Exercised the actual Qt window offscreen at 984 × 630 and 1230 × 776 with a loaded edit. All six main pages had zero horizontal scroll range under the tested settings. Some pages require vertical scrolling. The smaller-window check found no remaining unnamed visible buttons, lists, line edits, choices or numeric inputs in those pages. Inspected focus behaviour separately. Accessible names and simulated keys cannot establish spoken output, high-DPI behaviour or full dialog coverage.
- **Guide rehearsal.** Automated the Qt media check, creation of Skyline, first-cut trim to 1–3 s, H.264/CPU selection, preview, JSON save and reopen, then MP4 export. File picker paths were supplied by the harness. The ten-second result was 1280 × 720 with 300 frames and audio. The CLI exercise produced a four-second 720 × 1280 file with 120 frames. Both decoded with FFmpeg `-xerror` and source SHA-256 stayed unchanged.
- **Timestamp checks.** Three synthetic sources with nonzero timestamps included TS, MKV and a Unicode-named MP4. Each one-second export had 30 H.264 frames, an AAC stream and zero-based output timestamps. The original file digests were unchanged. These fixtures do not establish every variable-frame-rate, HDR, damaged or discontinuous-stream case.
- **Additional compatibility checks.** Repeated the 37 editor, export-profile and media-health tests plus six Studio reliability tests with FFmpeg 9.0.2 and system ffprobe. A separate file with a 96 × 64 moving stream and 32 × 32 attached picture exported 25 video frames over one second. The source digest stayed unchanged and the test title and track label were absent from the result.
- **Cross-platform regression.** The [first PR run](https://github.com/Alex-Unnippillil/OpenCLIP/actions/runs/51682260662) passed on Windows but all three Ubuntu jobs reached the 15-minute deadline with FFmpeg running. Bounding silence and padding alone was insufficient. A 45-second limit on individual synthetic encodes [isolated the two failing commands](https://github.com/Alex-Unnippillil/OpenCLIP/actions/runs/51684582770) on FFmpeg 8.0.1. Both were reading video and audio from one input during a fractional trim or a transport-stream export. On 8.0 builds the renderer now opens independent audio and video readers in the same FFmpeg process. Other builds still use the single reader. A regression checks non-silent audio and subtitle timing for a direct export. Production retains the one-hour per-encode limit.
- **CI scope.** [Game Clip Master CI](../.github/workflows/ci.yml) runs Ubuntu Python 3.11–3.13, Windows 3.12, a native-control subset, installation checks and a fresh offline wheel installation with scan and render. [Studio CI](../.github/workflows/studio-ci.yml) runs a separate Windows suite, PyInstaller and synthetic OpenVINO CPU check. See the [PR checks](https://github.com/Alex-Unnippillil/OpenCLIP/pull/2/checks) for the exact revision and logs. On a PR, the kit includes `Setup.exe` and neighbouring files. Building the self-contained installer and publishing a release are gated separately.

### Repeat the automated checks

From a fresh [Windows source checkout](getting-started.md#source-checkout) with FFmpeg and ffprobe on PATH, use separate environments. Stop on a nonzero exit. Keep the dry-run media and logs in local temporary folders.

```powershell
.\tools\Install-GCM.ps1 -Dev -OpenVINO
.\.venv-gcm\Scripts\python.exe -m pip check
.\.venv-gcm\Scripts\ruff.exe check .
.\.venv-gcm\Scripts\ruff.exe format --check .
.\.venv-gcm\Scripts\gcm.exe doctor --require-media
.\.venv-gcm\Scripts\python.exe -m pytest -q -rs
.\tests\windows-smoke.ps1
```

The top-level Ruff rules exclude Studio. Run its tests separately, from the checkout root.

```powershell
Push-Location .\studio
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ov.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest -v
Pop-Location
```

## Remaining risks and release checks

| Priority | Boundary | Acceptance check |
| --- | --- | --- |
| Before release | Physical Windows 11 installation and recovery | Test a clean user account, non-ASCII path, existing and missing tools, denied network, low disk, safe mode, restore and uninstall. Verify the unpublished standalone installer separately. Check that earlier projects reopen. |
| Before release | Accessibility | With Narrator and NVDA, traverse setup, capture confirmation, import, timeline, MP4 settings, failure recovery and completion using the keyboard. Check focus return, labels, disabled controls and error announcements at 100%, 150% and 200% scale and with contrast themes. Verify both applications separately. |
| Before recommending live capture | Device and game integrations | With permission and a nonprivate scene, test each monitor, audio off and selected input, game focus changes, mark hotkey collision, tray stop, OBS reconnect and the contents of a saved replay. Compare A/V drift and missed frames over a full session. Confirm saved content matches the intended scene. |
| Before performance or accuracy claims | Hardware and models | Compare CPU and actual NVENC/QSV/AMF output. Test long GOPs beyond ten seconds, VFR, HDR, delayed audio and multi-track recordings. Use trusted local weights for CUDA, NPU, speech and model-service acceptance. Measure each detector on labelled sessions. Synthetic graphs and stubs cannot establish game accuracy. |
| Maintenance | Scale and concurrency | Search still scans the in-memory collection and Studio analysis still seeks repeatedly. Profile long sessions and large libraries before adding database pagination or changing temporal sampling. The UI controllers still mix presentation and orchestration. Extract worker and state boundaries incrementally with cancellation tests. |
| Maintenance | Distribution and dependency drift | The kit's manifest detects damaged wheels. Current unsigned distribution, version ranges, external package installation and Studio's floating CI action tags leave provenance and reproducibility work. Rebuild on a clean runner, review version changes, record a dependency inventory and evaluate signing before broad distribution. |

Only synthetic local material was used for these checks. No personal recordings, credentials, models, private game files or generated media are part of the changes.
