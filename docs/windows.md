# Windows installation and device acceptance

Use a standard Windows 11 x64 account. Install Git, a supported Python 3.11–3.13 x64 with the Python launcher and App Installer. The tested CI configuration uses Python 3.12 for Windows. Keep Studio's `studio\.venv` separate.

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
nvidia-smi
```

The [WinGet 9.1 manifest](https://github.com/microsoft/winget-pkgs/blob/master/manifests/g/Gyan/FFmpeg/9.1/Gyan.FFmpeg.installer.yaml) identifies the x64 Gyan build and its SHA-256. The Windows CI job checks that hash before unpacking the same archive. Use [FFmpeg 9.1](https://ffmpeg.org/download.html) or 8.1+ as a fallback. The Linux CI job exercises the distribution build as an additional compatibility check.

Check the CUDA version advertised by the **driver** in `nvidia-smi`. The strict RTX check requires at least 13.2, a PyTorch CUDA build reporting 13.2, device capability (12, 0), and a correct synchronized GPU matrix product. [NVIDIA's CUDA 13.2 notes](https://docs.nvidia.com/cuda/archive/13.2.0/cuda-toolkit-release-notes/index.html) describe 580 as the 13.x minor-compatibility floor. A branch number alone is insufficient for this check. Update the signed NVIDIA driver if the advertised API is older. The installer leaves system drivers alone.

## Provision the engine

From the repository root, use the installer. It defaults to Python 3.12, accepts `-PythonVersion 3.11` or `-PythonVersion 3.13` and reuses an existing engine environment.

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
& $py -m pip install -e ".[cuda,capture-win,dev,inspect,openvino]"
& $py -m pip check
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm doctor --require-target
```

The [torch index](https://download.pytorch.org/whl/cu132/torch/) and [torchvision index](https://download.pytorch.org/whl/cu132/torchvision/) list these official Windows builds. [TorchVision 0.29](https://github.com/pytorch/vision/releases/tag/v0.29.0) introduced a stable ABI for Torch 2.14 and later. The extra pins PyTorch 2.15.0+cu132 below 2.16 and [open_clip_torch](https://pypi.org/project/open-clip-torch/4.2.1/) to 4.2.1–4.x. Review new wheel versions deliberately.

## Model provisioning

The first command below explicitly allows a Hugging Face download. Run it once while connected, then test a scan offline with an existing local recording. The default cache belongs to your user account. Choose `HF_HOME` before provisioning if you need a different disk. Keep the same setting for later sessions.

```powershell
& $gcm prepare-model --model openclip
& $gcm scan-file .\recording.mp4 --vision openclip --sample-fps 4 --audio
& $gcm prepare-model --model mobileclip2
& $gcm scan-file .\recording.mp4 --vision mobileclip2 --device cpu
```

If a cached model is missing, provision it explicitly. Standard engine model loading sets Hugging Face offline mode before importing OpenCLIP. Provisioning failures are surfaced. Check model licenses separately.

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

1. **Driver and kernel.** Run `doctor --require-target`. Check the RTX 5080 name, `sm_120`, CUDA API, a passing matmul and FFmpeg versions. This gate covers the core CUDA and media prerequisites. It does not certify every optional backend.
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
