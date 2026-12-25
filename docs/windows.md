# Windows installation and device acceptance

**New to the editor?** [Choose one installation and make your first MP4](getting-started.md). [Build from source](getting-started.md#source-checkout) or [use the Windows kit](getting-started.md#windows-kit) if needed.

## Windows setup

1. Download [OpenCLIP-Setup-x64.exe](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe) from [this repository's latest release](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest). Use Windows 11 x64. The installer is unsigned. Follow your device's policy for unsigned programs. To check the download, compare the output of `Get-FileHash .\OpenCLIP-Setup-x64.exe -Algorithm SHA256` in PowerShell with the [published hash](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe.sha256) from the same release.
2. Double-click the EXE. Setup includes private Python 3.12, Tk, the Qt desktop and its dependencies. It installs for your account under `%LOCALAPPDATA%\Programs\GameClipMaster\windows-<build>`. If either media tool is missing, the encoder list lacks libx264 or AAC, or ffprobe fails its version check, Setup downloads the Gyan 9.1 archive over HTTPS, verifies the pinned SHA-256 and extracts only those two tools. Allow time for that download. Setup leaves your PATH and drivers alone.
3. Open **Game Clip Master** from Start or the desktop. Choose **Check this PC** and wait for the MP4 result. Select **Capture → Try demo**, trim and **Export MP4** before recording a match. Pretrained models and the separate Studio application are optional.
4. Close private windows. Under **Settings → Recording devices**, select a monitor (starting at zero) and click **Test screen capture**. Confirm to capture for two seconds without audio. The result shows the encoder, resolution and repeated frames. The temporary clip is deleted. Test on a moving picture. In the preview, [check for a nearly black or unchanged picture](editor.md#check-a-screen-before-recording) and verify the actual encoder. If capture fails or a recording is black, switch between **DXCam** and **Windows Capture**, check the monitor index again and try 720p at 30 fps. For rolling hardware capture see [OBS Replay](obs.md).

## Check hardware on this PC

Use **System → Check this PC** when idle. Allow time for driver checks. Scroll below **Export performance** to review each result. Copy the text locally if needed. Remove private paths before sharing technical details.

| Result | How to interpret it |
| --- | --- |
| MP4 passed and CPU (libx264) | The editor can create a basic movie without GPU drivers or model downloads. Use H.264 and CPU first. |
| NVENC, QSV or AMF passed | That exact encoder produced test frames at 1080p30. Test your intended settings under **Test export speed** and check the encoder named on a real export. A fallback to libx264 is CPU encoding. |
| OpenVINO CPU, GPU or NPU test passed | That named device compiled a small fixed-shape graph and returned the expected values. Check the actual model's device and fallback report separately. A listed device alone is insufficient. |
| CUDA unverified | The optional CUDA target check did not pass. This is independent of NVENC and the MP4 path. The default installer omits PyTorch and model weights. |

For the same device tests from a source checkout with the OpenVINO extra, run this in PowerShell.

```powershell
.\.venv-gcm\Scripts\gcm.exe doctor --require-media --probe-encoders --probe-devices
```

A zero exit code confirms the required media check. Inspect the per-device results separately. Before relying on live recording, [test the intended screen and audio input](getting-started.md#5-use-your-own-footage) and [verify OBS separately](obs.md). These actions require a local user and permission to record. For accessibility acceptance, use **Tab**, **Shift+Tab**, **F6** and the [editor shortcuts](editor.md#review-and-trim) with your screen reader at your usual Windows scale. Check that you can hear and recover from an invalid trim.

## Record in the background

Close any earlier build before installing. Launch **Game Clip Master** from Start. Check the version in the lower left of the default sidebar. In version 0.13.0, **Check this PC** and **Resume draft** appear at the top of Capture while idle.

- **Game first** defaults to a maximum width of 1280 pixels at 30 fps for automatic game capture. It lowers the priority of the continuous Windows encoder, limits software H.264 encoding to two threads and reduces visual recognition work. Hardware encoding stays available. Turn this off to use the selected replay quality for game capture too. Full recordings have separate quality settings.
- **Suggest action clips** looks for sustained movement or a sound burst when audio is enabled. Leave it on if your game has small or short-lived announcements. Turn it off for only the selected game events and manual marks. Adjust sensitivity in **Settings**.
- **Enable League scores** downloads a verified public certificate once, then checks local score changes during capture. Hover over the tray icon to see the active detector and most recent mark. If certificate setup fails, visual and action detection remain available. [League setup details](compatibility.md#optional-league-player-scores).
- If capture falls over two seconds behind, OpenCLIP finishes pending clips, pauses for 15 seconds, then checks for a focused game again. The gap is not recorded. If this repeats, check **Game first** and set the encoder to **Auto**.

- **Enable auto capture** watches enabled games after you confirm. League of Legends is enabled by default. With the default profile, the Riot launcher and client lobby are skipped. Wait for the actual match window. Switching away finishes that session and arms the watcher again. For a recognition check, try **Game events → Test game window**. See [game profiles and detection limits](compatibility.md).
- **Instant replay** buffers the entire selected monitor, even when you switch applications. **Record** saves a continuous video of that monitor. Close private windows first. Audio starts off. Choose **Devices** to check the monitor, encoder and input.
- **Minimize on start** sends capture to the Windows notification area after confirmation. Look under the hidden icons arrow if needed. Without a system tray the app minimizes to the taskbar. Clear the checkbox to keep the controls visible. **Run in background** hides them again while recording.
- Hover over the tray icon to check status. Right-click for **Stop capture** or to mark a moment in instant replay or manual highlight mode. During a match use **Ctrl+Alt+F8** so the game stays focused. When another application owns the shortcut, automatic detection keeps running. Check the tooltip or **System → Diagnostics** for warnings. Clear **Notify when clips are ready** to suppress saved-clip notifications.
- Click the tray icon to return. A completed background recording waits for you to reopen the editor. If capture stops unexpectedly, reopen the window for details. Use **Test capture** for a two-second monitor test without audio. A monitor test only checks that monitor and encoder. It cannot validate a game's window capture permissions.

### If the desktop fails to open

- Search Start for **Game Clip Master - Safe mode**. This starts the bundled app using software graphics, CPU encoding, reduced preview settings and a separate recovery library. Import an existing clip to check editing. Your normal library stays in place.
- After a problem with an app update, choose **Game Clip Master - Restore original** in Start. It disables automatic updates and returns to the installed version.
- Open `%LOCALAPPDATA%\Programs\GameClipMaster` in Explorer. In the matching build folder, check `setup.log` for installation failures and `startup.log` for launch errors. Redact private paths before sharing excerpts. If media tools failed to download, check connectivity and free space, then run the installer again.
- For slow recording or export, open **System → Diagnostics** with **Ctrl+Shift+D** and run **Test export speed**. See [performance checks](performance.md).

Close the desktop and use **Windows Settings → Apps → Installed apps** to remove a standalone build. Remove older builds before reinstalling to refresh shared shortcuts. Keep the separate `%LOCALAPPDATA%\GameClipMaster` data folder and custom recording folders. Optional model packages may need reinstalling in a new build.

### Alternative installation from CI

For development, the **Game-Clip-Master-Windows-x64-Python312** [Actions artifact](https://github.com/Alex-Unnippillil/OpenCLIP/actions/workflows/ci.yml?query=branch%3Amain) also contains a smaller **Setup.exe**. Extract the complete kit to a writable local folder first. This alternative installer needs its neighboring files and uses installed 64-bit Python 3.12 with Tcl/Tk or tries WinGet. For manual installation see [the offline kit](#install-the-offline-kit). Keep Studio's `studio\.venv` separate.

## Desktop updates

For installations managed by either installer, open **Settings → Desktop updates**. **Check and update** checks once. **Update automatically at launch** checks when enabled and in the background on subsequent launches. The default is off. Open the app again from Start to activate an update. Choose **Game Clip Master - Restore original** in Start to return to the bundled code and turn off automatic updates. Standalone folders and source checkouts keep their existing manual install process.

Enabling updates trusts code on this repository's public main branch. The updater checks the exact repository and both successful push workflows, verifies that the commit descends from the selected build, downloads the pinned source ZIP and matches each allowed source file to its Git blob ID over HTTPS. This is repository verification, not publisher code signing. An isolated subprocess checks the desktop imports, Studio bridge and media tools before activation. A changed main commit, interrupted download or check failure leaves the selected build in place.

No GitHub login or personal token is used. GitHub receives public commit IDs and ordinary connection metadata. The updater sends no recordings, project paths, prompts or models. Rate limits or an offline connection can delay the next check. If runtime dependencies change, download the new installer. The updater stages app code and Studio bridge modules only. It leaves Python, drivers, FFmpeg, model weights, setup tools and the original install intact.

## Install the offline kit

For the model-free desktop or an already exported OpenVINO bundle, use the **Game-Clip-Master-Windows-x64-Python312** artifact from a successful Game Clip Master CI run on this repository. Download while connected. Extract it into a new writable local directory. Install x64 Python 3.12 with Tcl/Tk and FFmpeg separately. From PowerShell in the extracted folder run the following.

```powershell
.\tools\Install-Offline.ps1
.\Game-Clip-Master.cmd
```

Choose **Capture → Try demo** or **Import video** to try the editor immediately. The [editor guide](editor.md) covers shortcuts, recovery, AI search and generation. Use the [game setup guide](compatibility.md) to test automatic highlights. The kit includes the native Qt desktop and Windows OCR bindings. An installed Windows OCR language is required for text detection.

The installer checks each wheel against the included SHA-256 manifest and installs with `--no-index`. The manifest detects damage. Verify the artifact source before use. If PowerShell blocks downloaded scripts, follow the machine's script policy. A Git checkout is another installation route. The kit contains no gameplay, models or GPU drivers. Install optional [PyTorch search](editor.md#set-up-text-search-on-windows) or [English speech recognition](editor.md#transcribe-and-cut-to-matches) with the desktop closed. These setup steps require network access. The kit includes the Studio film worker modules. The full Studio application remains a separate installation.

To build your own kit on Windows x64 with Python 3.12 on PATH, Visual Studio x64 C++ build tools and a Windows SDK, run `.\tools\Build-OfflineKit.ps1 -Destination C:\Temp\GCM-offline` from a source checkout with package index access. The destination must be new.

## Verify the media tools

```powershell
winget show --id Gyan.FFmpeg -e
winget install -e --id Gyan.FFmpeg
```

Reopen PowerShell. Confirm PATH points at the expected installation.

```powershell
Get-Command ffmpeg,ffprobe
ffmpeg -version
ffprobe -version
```

The [WinGet 9.1 manifest](https://github.com/microsoft/winget-pkgs/blob/master/manifests/g/Gyan/FFmpeg/9.1/Gyan.FFmpeg.installer.yaml) identifies the x64 Gyan build and its SHA-256. The Windows CI job checks that hash before unpacking the same archive. Use [FFmpeg 9.1](https://ffmpeg.org/download.html) or 8.1+ as a fallback. The Linux CI job exercises the distribution build as an additional compatibility check.

**Optional NVIDIA target.** Check the CUDA version advertised by the **driver** in `nvidia-smi`. The strict RTX check requires at least 13.2, a PyTorch CUDA build reporting 13.2, device capability (12, 0), and a correct synchronized GPU matrix product. [NVIDIA's CUDA 13.2 notes](https://docs.nvidia.com/cuda/archive/13.2.0/cuda-toolkit-release-notes/index.html) describe 580 as the 13.x minor-compatibility floor. A branch number alone is insufficient for this check. Update the signed NVIDIA driver if the advertised API is older. The installer leaves system drivers alone.

## Provision the engine

From the repository root, use the installer. It defaults to Python 3.12, accepts `-PythonVersion 3.11` or `-PythonVersion 3.13` and reuses an existing engine environment. First verify both media tools above. Install Python with Tcl/Tk and the `py` launcher. The basic desktop requires no ML models or CUDA installation.

```powershell
.\tools\Install-GCM.ps1
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm doctor --require-media
```

Expect `media_check.passed` to be true and a zero exit code. This check creates, inspects and decodes a temporary silent H.264/AAC MP4. Plain `doctor` prints an inventory. A false `target_ready` concerns the optional accelerator target only. For a managed desktop use **System → Test MP4 export**. A failed media check after the wheels install can be retried with the same doctor command once the tools are available. Reopen PowerShell after a PATH change. Use `.\Game-Clip-Master.cmd` to launch.

For tests add `-Dev`. For the specific RTX 5080 and Intel OpenVINO development setup below, verify driver readiness first. `-Cuda` includes a strict target test and a large download.

```powershell
.\tools\Install-GCM.ps1 -Cuda -OpenVINO -Dev
$py = ".\.venv-gcm\Scripts\python.exe"
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $py tools\doctor.py --require-target
```

For manual installation into a new environment, the equivalent sequence is below. Keep the two pip install steps in this order. If the first one fails, stop and inspect the Python architecture and index. Never substitute a different CUDA family.

```powershell
py -3.12 -m venv .venv-gcm
$py = ".\.venv-gcm\Scripts\python.exe"
& $py -m pip install --index-url https://download.pytorch.org/whl/cu132 "torch==2.15.0+cu132" "torchvision==0.29.2+cu132"
if ($LASTEXITCODE -ne 0) { throw "CUDA wheel install failed" }
& $py -m pip install -e ".[cuda,capture-win,desktop,dev,inspect,openvino]"
& $py -m pip check
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm doctor --require-target
```

The [torch index](https://download.pytorch.org/whl/cu132/torch/) and [torchvision index](https://download.pytorch.org/whl/cu132/torchvision/) list these official Windows builds. [TorchVision 0.29](https://github.com/pytorch/vision/releases/tag/v0.29.0) introduced a stable ABI for Torch 2.14 and later. The extra pins PyTorch 2.15.0+cu132 below 2.16 and [open_clip_torch](https://pypi.org/project/open-clip-torch/4.2.1/) to 4.2.1–4.x. Review new wheel versions deliberately.

## Model provisioning

Use the source installation with the CUDA extra for PyTorch features. Run **prepare-model** once per model while connected. This explicit step can contact Hugging Face and, for CLAP, the tokenizer vocabulary host. Check the model licenses and download permissions first. Use a stable HF_HOME if you choose a custom cache disk.

```powershell
& $gcm prepare-model --model openclip
& $gcm prepare-model --model mobileclip2
& $gcm prepare-model --model clap
& $gcm models --verify
```

Each successful preparation runs a CPU inference check and saves a model name, pretrained configuration, local file path, size and SHA-256 under the engine's `models` folder. The CLAP record includes prompt token IDs. The files must remain available. Re-run preparation if upgrading from the earlier cache-only implementation or moving a model. Use the same `--home` for preparation, verification, conversion and inference.

For a trusted local OpenAI ViT-B-32 or MobileCLIP2-S0 checkpoint, use `--checkpoint` and optionally supply a trusted digest with `--sha256`. The checkpoint must match the selected configuration. Local vision registration uses a .safetensors file and makes no model download.

```powershell
& $gcm prepare-model --model openclip --checkpoint C:\Models\vit-b-32.safetensors
```

Disconnect and try these examples with your own recording. The engine checks the local file digest before inference. Use `--device cpu` for PyTorch inference without CUDA. CLAP replaces RMS scoring and requires audio. The HUD coordinates specify a rectangle as fractions from the top left.

```powershell
& $gcm scan-file .\recording.mp4 --vision openclip --sample-fps 4 --audio
& $gcm scan-file .\recording.mp4 --vision mobileclip2 --device cpu
& $gcm scan-file .\recording.mp4 --vision openclip --clap --hud-region 0.25 0.05 0.75 0.2
& $gcm history --limit 5
```

## Optional OpenVINO

```powershell
$bundle = Join-Path $env:LOCALAPPDATA "GameClipMaster\models\vit-b-32"
& $gcm export-openvino $bundle
& $gcm scan-file .\recording.mp4 --vision openvino --bundle $bundle
```

Export requires the existing OpenAI cache plus both the CUDA and OpenVINO extras. It uses the CPU for conversion. Supply a new folder. Run the resulting XML, BIN and text-vector JSON together. The exported runtime needs the [OpenVINO extra](https://pypi.org/project/openvino/2026.5.1/) and the bundle. The engine checks the Windows Intel AI Boost driver via CIM and attempts actual compilation and inference. If unavailable, update the [Intel NPU driver](https://docs.openvino.ai/2026/get-started/install-openvino/configurations/configurations-intel-npu.html) via approved OEM channels. The OpenVINO GPU path uses a compatible Intel graphics plugin. The NVIDIA path uses PyTorch. Do not infer actual NPU execution from a listed device alone. Verify `device` and `fallbacks` in the scan result.

## Optional ONNX Runtime

The inspector uses `onnx` directly. Normal capture, replay, OpenCLIP and native OpenVINO need no ORT package. Use **one** distribution per environment. The installer accepts a single `-Runtime cpu`, `-Runtime gpu` or `-Runtime openvino` and checks installed distributions before changing anything.

| Extra | Distribution | Use |
| --- | --- | --- |
| `ort-cpu` | `onnxruntime` 1.32.x | CPU |
| `ort-gpu` | `onnxruntime-gpu` 1.32.0 | CUDA 13 |
| `ort-openvino` | `onnxruntime-openvino` | OpenVINO execution provider |

[Microsoft's dependency table](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements) documents CUDA 13 as the PyPI default since 1.27. The [Windows CPython 3.12 wheel](https://pypi.org/project/onnxruntime-gpu/1.32.0/#files) checked for this project has SHA-256 `d8bc5d7668872889d605c1e7253581e021db7dea41a142ad2ab78d6d96f3f289`. The provider's PE imports include `cublas64_13.dll` and `cublasLt64_13.dll`. Its CUDA extra declares runtime 13.x and its cuDNN extra declares cuDNN 9 for CUDA 13. A provider listing checks registration only.

The project declares pairwise conflicts for uv. Plain pip extras are additive and cannot enforce this on their own. Use the installer with pip. The CLI rejects mixed environments before importing ORT. If they were combined by hand, create a fresh venv because these distributions share module files.

## Hardware checklist

1. **Driver and kernel.** Run `doctor --require-target --probe-encoders`. Check the RTX 5080 name, `sm_120`, CUDA API, a passing matmul and FFmpeg versions. Both FFmpeg and ffprobe must meet the version floor. The optional encoder trials report a separate result for each two-frame 1080p30 test and show any libx264 fallback. This gate covers the core CUDA and media prerequisites. It does not certify every optional backend.
2. **Capture and NVENC.** Test both adapters and all three codecs using the loop below. Verify `encoder` matches the request. A working CPU fallback is reported as `libx264`. Inspect each eight-second clip for the marked instant and five seconds of pre-roll. Start with SDR borderless gameplay. Protected content, HDR tone mapping and exclusive fullscreen may behave differently.
3. **NPU and offline models.** Compare the same recording with OpenCLIP and the exported bundle while disconnected. Confirm which device was selected. Check CPU fallback on a machine without an Intel accelerator. Compare event timestamps and false positives before tuning.
4. **Sound and editing.** List inputs via `& $py -m sounddevice`. Use `--audio-device 2` only if 2 is the intended input and supports mono 48 kHz. Check synchronization using a visible and audible cue. Verify landscape and portrait exports. Audio input is opt-in. Use a suitable Windows recording endpoint for game sound or import a recording from OBS.
5. **Performance.** Compare a no-capture baseline and 1080p30, 1080p60 and 3840-wide runs in the same game scene. Log 1% lows, VRAM, frame times, repeated frames, skipped samples and disk usage. The 240 Hz display refresh rate is independent of encoder FPS. Reduce width or FPS when the recorder falls behind.

```powershell
foreach ($backend in @("dxcam","windows-capture")) {
    foreach ($codec in @("h264_nvenc","hevc_nvenc","av1_nvenc")) {
        & $gcm run-live --backend $backend --encoder $codec --duration 20 --fps 30 --width 1920 --mark-at 10 --pre 5 --post 3
        if ($LASTEXITCODE -ne 0) { throw "Failed $backend / $codec" }
    }
}
```

## Optional real model smoke test

In an environment with the project's PyTorch, TorchVision, OpenCLIP and OpenVINO versions, run `python tests/model_smoke.py` from the checkout. The test builds real networks on CPU using random weights, local safetensors and synthetic image, token and audio inputs. It checks model registration, image and audio inference and numerical agreement after OpenVINO conversion. Allow several GB of RAM and temporary space. No pretrained weights are downloaded. This checks software interoperability. Accuracy, frame-time impact and hardware acceleration require separate measurements on the target PC.
