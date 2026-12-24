# OpenCLIP Gaming Studio

Independent Windows desktop application for local gaming/media workflows. No Lenovo code, artwork, model weights, signed binaries or private APIs are included. No account, hosted backend, telemetry upload or cloud inference is required by the application. Third-party model software/custom nodes must be reviewed independently; the app is not an outbound network sandbox.

**Looking for Game Clip Master?** Use the [Windows editing guide](../docs/getting-started.md). Studio is a separate application. The film helper files in a Game Clip Master kit do not include the full Studio desktop.

## Install and start (Windows 11)

1. Install Python 3.12 (including Tcl/Tk), Git and FFmpeg with ffprobe on PATH.
2. From the repository root in a complete [source checkout](../docs/getting-started.md#source-checkout-with-the-fixes), open PowerShell. Close any active Game Clip Master virtual environment. Use a machine that permits the setup script.
3. Run the commands below. Studio creates its own `studio\.venv`. The first install needs internet unless you have a local wheelhouse.

```powershell
Set-Location .\studio
.\launch.ps1
```

4. For later offline starts, double-click `start.cmd` in the Studio folder. For tests, run `.\.venv\Scripts\python.exe -m unittest -v` there.
5. Import a completed recording, open **Clip master**, select a valid interval and export. Studio uses `%LOCALAPPDATA%\OpenCLIP-Gaming-Studio` for media, settings and exports. The source stays in place. When a trim contains an empty track, move its start earlier or extend its end.

If Studio reports unreadable settings, changes to the game list are temporary. Close Studio and back up `settings.json` in the data folder. Restore a known good copy or rename the damaged file before relaunching. Check folder permissions if saving still fails.

## Implemented features
- Local game library and explicit EXE launch.
- CPU, RAM, disk and NVIDIA GPU telemetry; active Windows power plan display; wallpaper setter.
- User-initiated Windows desktop recording via FFmpeg gdigrab, CPU or NVENC encoding, optional named DirectShow audio input. Use the OBS capture tab for configured OBS recording, system audio and replay buffering.
- Local media library, import and preview in the default OS player.
- Post-recording highlight candidates with OpenCV frame difference; optional semantic scoring using a trusted local OpenCLIP checkpoint; non-overlapping intervals and JSON metadata export.
- Optional automatic analysis and montage export when a recording stops.
- OBS WebSocket v5 recording start/stop, status, replay buffer start/save/stop and replay import.
- Manual trimming, montage in the displayed clip order, conventional style filters and 9:16 export.
- ComfyUI local workflow submission for true video-to-video anime generation, status check.
- Local Ollama text assistant.

## Optional OpenCLIP analysis
Install a CUDA-enabled PyTorch + torchvision build appropriate for your GPU from https://pytorch.org/get-started/locally/ inside the .venv, then run .\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt. Obtain a trusted matching .safetensors OpenCLIP checkpoint separately, select it in Clip master, and enter its matching architecture (ViT-B-32, ViT-B-16, ViT-L-14, or ViT-B-32-quickgelu). Use the exact architecture from the model card; mismatched weights fail. With no checkpoint, the app clearly uses a frame-change heuristic instead of AI. Scores are ranking heuristics, not event probabilities. The sampling implementation seeks into recorded media; it is not a real-time game-specific classifier.

## Anime video generation
Install and run ComfyUI locally at 127.0.0.1:8188. Use a compatible local Wan VACE video-to-video workflow, such as the 1.3B model for an initial 16 GB GPU experiment. Model files, dependencies and control preprocessors are not bundled. Load an API-format graph in ComfyUI, verify it runs locally with a short clip, export it using Save (API Format), then replace the video loader filename value with the exact string __VIDEO__ and the positive prompt text with __PROMPT__. Choose a loader that reads from ComfyUI's input directory. Ensure the workflow has a video output/save node. The Studio copies the selected local source to that directory, substitutes the two placeholders, submits the graph and reads job history. Use ComfyUI to configure size, duration, seed, conditioning, output and model. Review custom nodes and do not use partner or remote API nodes. The app rejects obvious API/partner node names, but cannot guarantee arbitrary custom code is offline. Outputs are saved by the graph to ComfyUI's output location; import them into the Studio afterward.

Suggested initial workflow: select a short 3–5 second clip, condition on source frames/depth/lineart as supported by your graph, generate a short anime shot, then import the result for assembly. Character consistency and audio alignment are not guaranteed. The Anime-inspired editing filter is explicitly NOT generative AI.

## OBS integration
Install OBS Studio, configure game capture and audio, enable Tools > WebSocket Server Settings with password authentication on port 4455, and configure the replay buffer in OBS output settings. In Studio's OBS capture tab enter the password (kept in memory, never saved). Start/stop recordings, or start/save/stop the replay buffer. Saved recordings are copied into the local library. The optional automatic montage toggle in Clip master applies when a recording is stopped through Studio. This is post-recording automation, not live detection. Do not expose OBS WebSocket to untrusted networks. When using OBS directly, stop its recording/replay before running expensive AI jobs.

## Local companion
Install Ollama, download a local text model, and run its local server on port 11434. Enter the installed model name. No gameplay screen or microphone is automatically sent to it. It is a text assistant, not live coaching.

## Limitations / parity
Studio uses OBS for replay buffering. Live detection relies on the chosen source, profile, thresholds and model. Training a small event head requires your own labelled dataset. There is no bundled checkpoint or measured gameplay accuracy. Basic timeline operations and per-shot generation cannot guarantee continuity across a film. Firmware and driver management are outside Studio's scope.

The Windows workflow runs automated tests, including real FFmpeg media checks, and builds a base portable app. It tests a synthetic OpenVINO graph on CPU in a separate job. Use a source install for optional ML dependencies. Verify capture, GPU or NPU execution, OBS scene alignment and ComfyUI on the target machine. Exclusive fullscreen, HDR and protected content can limit capture.

## References
- https://github.com/mlfoundations/open_clip
- https://ffmpeg.org/ffmpeg-devices.html
- https://github.com/Comfy-Org/ComfyUI
- https://docs.comfy.org/development/comfyui-server/comms_routes
- https://github.com/Wan-Video/Wan2.1
- https://github.com/obsproject/obs-studio
- https://github.com/ollama/ollama
- https://github.com/opencv/opencv

Review the respective dependency and model licenses before redistribution. No Lenovo affiliation.

## Live recognition and automatic anime films (v0.2)

Configure OBS Game Capture and enable its replay buffer (e.g. 20–40 seconds). Start the buffer in OBS or Studio. In Clip master select a matching local CLIP checkpoint and architecture. In Live AI select your game, OBS source (blank = program scene), CPU or CUDA, 1 sample/sec to begin, threshold and post-roll. Start live recognition explicitly. One worker samples JPEGs, caches text embeddings, confirms two consecutive matching candidate labels, waits post-roll and saves a replay through OBS. The cooldown limits duplicate saves. A JSON sidecar records the candidate event and game. Stop live recognition before video generation. Profiles are zero-shot prompts, NOT validated kill detectors; threshold tuning and labeled-game validation are required. A replay contains OBS's configured buffer, not an exactly trimmed event interval. No game process injection.

Anime film has a built-in core-node VACE video-to-video graph: source clips -> ranked short shots -> 49-frame 832x480 control video -> Canny -> WanVaceToVideo -> diffusion -> video output -> normalized 720p/24fps montage. Install ComfyUI and the matching model files (defaults: wan2.1_vace_1.3B_fp16.safetensors, umt5_xxl_fp8_e4m3fn_scaled.safetensors, wan_2.1_vae.safetensors) into their documented model folders, launch on loopback, choose actual input/output directories. See https://docs.comfy.org/tutorials/video/wan/vace and https://github.com/Comfy-Org/workflow_templates/blob/main/templates/video_wan_vace_14B_v2v.json for model and node compatibility. Select recording or replay in Clip master, analyze optionally, choose profile and style, then Generate film. If no highlights exist, motion-based analysis proposes them. Existing live replay sidecars supply game identity. Source audio is trimmed and padded to the generated shot duration; exact audio alignment, character consistency and quality are not guaranteed. The same seed and style are reused across shots, but do not guarantee identity preservation. Local model setup and actual diffusion have not been verified on a physical GPU.

Each job snapshots the source and stores a manifest under %LOCALAPPDATA%\\OpenCLIP-Gaming-Studio\\cinematics. Resume job.json continues completed/submitted shots; a submission whose outcome is unknown is not blindly retried. A crashed process can leave run.lock: only remove it after confirming no process is using the job. Check the manifest and ComfyUI history to resolve errors. ComfyUI input copies and job snapshots are retained; clean them manually when no longer needed. Only run trusted local ComfyUI nodes. Stop OBS recording/replay manually before generation; Studio cannot guarantee third-party GPU workload isolation.

### Replay queue and visual companion
Live AI saves video and JSON sidecar locally. After ending gameplay and stopping OBS, open Anime film and choose Process live replay queue. Up to ten unprocessed replay clips are converted sequentially without manually selecting each file or writing each prompt. Each replay uses its captured game and event candidate, with a deterministic job key and persistent manifest; successful jobs are skipped on subsequent runs. Timing is approximate (post-roll and encoder delays affect event position). A failed or ambiguous job stops the batch for inspection. The local visual companion can analyze a chosen frame from the editor using an installed Ollama vision model; this is on-demand, not continuous coaching. No third-party model weights are included. Keep Ollama and ComfyUI local, disable cloud features in their own configuration and verify network isolation if required.

## OpenVINO and multimodal recognition (v0.3)
Install optional `python -m pip install -r requirements-ov.txt` in the Studio venv. To export an existing local CLIP checkpoint install requirements-ai.txt and matching PyTorch first. Example from studio: `python ov_backend.py C:\models\clip.safetensors C:\models\lol-ov --architecture ViT-B-32 --game "League of Legends"`. The exporter verifies preprocessing parity, converts a static vision encoder, compares CPU embeddings against PyTorch and saves IR plus cached text embeddings. In Clip master select the bundle's manifest.json; in Live AI set device to ov:NPU (or ov:CPU / ov:GPU). The selected profile must match the bundle. No silent fallback. NPU driver and operator support are hardware-dependent; export and compilation must be validated on the target PC. See https://docs.openvino.ai/2026/openvino-workflow/running-inference/inference-devices-and-modes/npu-device.html.

HUD calibration: crop a recognizable event banner from a local OBS screenshot at the intended resolution/HUD scale, save it alongside a JSON file, and specify a normalized region [x,y,width,height]. Example: `{"game":"League of Legends","templates":[{"label":"victory banner","region":[0.3,0.1,0.4,0.15],"image":"victory.png","threshold":0.9}]}`. Regions are examples, not measured game coordinates. Use real local reference images; not included. Select HUD JSON in Live AI. Matching evidence can supersede the CLIP candidate, with the same temporal gate. Template matching is not OCR or a trained classifier; calibrate thresholds and test negative samples. Offline analysis optionally adds audio loudness novelty (15% weight; one-hour decode cap). This is not audio event classification and does not process live audio.

## Cinematic controls and timeline
The Anime film page accepts a shared optional reference image, compatible local model-only LoRA (name as shown in ComfyUI; strength 0–1.5), Canny or raw source-video control, and optional local Ollama vision director. The reference is snapshotted into the job, then reused for each shot using VACE's reference_image input. The director describes a midpoint frame and supplements the game-specific prompt; it does not execute tools or guarantee identity. The model graph checks required node types and available model filenames when advertised by the server, adapting older SaveVideo/CreateVideo schemas. Reference and LoRA compatibility must be tested on installed models. Existing job manifests remain readable. The Clip master list supports adding/updating/removing intervals and moving clips up/down before montage export (not a full nonlinear timeline).

## Train your own game event head
Create a UTF-8 CSV with header `video,seconds,session,label,split`; video paths are relative to the CSV (absolute paths also accepted). Label event frames and negative examples as `background`. Use distinct gameplay sessions AND video files for train and test, with every class represented in both. Example: train-game.mp4,12.5,match-1,victory,train. Collect many varied real examples, not adjacent-frame copies. Then run from the configured Studio venv: `python event_head.py dataset.csv C:\models\clip.safetensors C:\models\lol-events.npz --game "League of Legends" --device cpu`. Use the same checkpoint, architecture and profile during inference; select the resulting NPZ in Live AI. OpenVINO bundles can also be trained against with --device ov:CPU and the bundle manifest path. The classifier uses frozen normalized visual embeddings and a class-balanced learned linear head. The report includes held-out accuracy, per-class precision/recall/F1, macro-F1 and support. No dataset is bundled and no real gameplay accuracy is claimed. Scores are uncalibrated softmax values. Avoid threshold selection on your final test set; reserve a separate validation session. Live replay JSON preserves the learned event candidate.

## Benchmark your actual hardware
After preparing a compatible OpenVINO bundle or local PyTorch checkpoint, run `python benchmark_inference.py C:\models\lol-ov\manifest.json C:\captures\frame.png --game "League of Legends" --device ov:NPU --iterations 50 --json npu-benchmark.json`. Repeat with ov:CPU and (with the original checkpoint) cuda. Reports include warmup, initialization, p50/p95/p99 and mean end-to-end encoder latency. These timings include image preprocessing and scoring but not OBS screenshot latency or game frame-time impact. NPU does not silently fall back. The Windows CI adds a synthetic OpenVINO CPU IR test to verify the runtime path; this is not a real CLIP or NPU benchmark.

## Automatic game profiles and adaptive capture (v0.4)
Copy `examples/game-registry.json` to a local file and edit the game executable basenames, OBS **game-capture source names** and paths to your already installed models. The example paths/source names are placeholders; verify the process name in Task Manager and set up the corresponding OBS capture sources. Do not use a display-capture source if privacy matters. In Live AI, enable Automatic mode and choose this registry. The monitor reads the foreground process name through Win32 and psutil, requires two consecutive matching observations, pauses on unknown/focus loss, drops pending events during switching, and loads the matching encoder, classifier and HUD settings. It does not inject or read game memory. It never auto-launches games, switches OBS scenes or installs models. OBS's actual replay buffer records its configured program scene, so keep the program scene aligned with the selected game source; a foreground match does not prove the scene is correct. A replay can contain earlier footage (e.g. another game or private content) if the buffer was not reset. Reset OBS's buffer between games when needed. Registry entries now require program_scene and have settle_seconds (default 30); choose a settling period at least as long as the OBS replay duration. Studio pauses when the expected program scene is not active, then waits for settling. This reduces stale footage risk but is not proof of buffer contents; configure game capture and avoid sensitive content. Automatic mode is for live recognition; offline editing still uses manually selected settings or replay sidecar metadata. Alias conflicts and missing local files are rejected. OpenVINO bundles must match the game profile.

Adaptive sampling (enabled by default) uses OBS GetStats render/output skipped-frame deltas, OBS render-time pressure, host CPU use and observed inference cycle latency. It backs off to 0.2 samples/sec and recovers gradually toward the configured maximum after healthy observations. It does not measure the game's FPS, change the GPU clocks or migrate inference devices automatically. Device choice remains explicit. Loss of OBS stats causes conservative backoff. This is a protective heuristic; benchmark actual gaming frame times separately.

### Live audio evidence
Set the optional OBS audio input name (prefer a dedicated game-audio source; not microphone or mixed desktop audio). In automatic mode configure audio_input per registry entry instead. Studio subscribes to the documented OBS InputVolumeMeters event on loopback and retains only a bounded rolling history of the selected input's magnitude values. No PCM audio samples, transcription or new recording are acquired. Novelty provides at most a +0.05 boost to a near-threshold visual candidate, and stale/missing audio never triggers on its own. This is loudness fusion, not sound classification. The input name, actual OBS connection and latency need target-device validation.
