# Phase 0 audit and frozen reference

**2026-12-19 · Alex-Unnippillil/OpenCLIP · Game Clip Master 0.10.0**

The clean local main branch matched public GitHub main at [059bce2](https://github.com/Alex-Unnippillil/OpenCLIP/commit/059bce2ca55867cd11300f394ac2783ff82da497), tree `1bbaa35eabeae4c7c4790d48edff02cd00465a9c`. Both workflows passed. The inventory covered all 184 tracked paths, including 135 Python files, the C++ installer, launchers, manifests, workflows, tests, docs and sample artwork. No tracked weights, training corpus, ONNX graphs, persistent vector index or repository AGENTS.md were present. The working tree was clean throughout measurement. The only repository addition for this checkpoint is this document.

## Runtime and boundaries

- [pyproject.toml](../pyproject.toml) defines Python 3.11–3.13, setuptools, `gcm` and `game-clip-master` pointing to `game_clip_master.cli:main`. Module and Windows launcher entry points are [__main__.py](../src/game_clip_master/__main__.py) and [Game-Clip-Master.cmd](../Game-Clip-Master.cmd). Qt for Python (PySide6) is the main desktop. Tk provides classic controls. Core requirements are NumPy, Pillow, packaging and jsonschema. There is no public HTTP retrieval server.
- [Game Clip Master CI](../.github/workflows/ci.yml) tests Linux Python 3.11–3.13 and Windows x64 Python 3.12. PowerShell builds wheels and the native C++ setup launcher. No application C++ inference engine or vcpkg project existed. Python ORT extras are optional alternatives. The principal search path uses OpenCLIP and PyTorch.
- [Studio](../studio/) is a separate Tk application with its own launchers, manifests, tests, OpenVINO path and [workflow](../.github/workflows/studio-ci.yml). Its optional AI requirements use OpenCLIP 3.x. Its scorer supports local ViT-B-32, ViT-B-16, ViT-L-14 and ViT-B-32-quickgelu. The optional event head learns weights and biases stored with metadata in NPZ. No trained head is supplied. Keep Studio separate under [NOTICE](../NOTICE).
- Optional generation includes local llama.cpp GGUF and Ollama for language, vision and editorial suggestions, a separate Whisper speech path and the Studio/ComfyUI film bridge. No LLM API key is needed for retrieval. Keep model servers, speech, video generation and ORT GenAI outside the encoder runtime.

## Exact vision contract

The [registry](../src/game_clip_master/vision/models.py), [scorer](../src/game_clip_master/vision/openclip.py), [provisioner](../tools/Enable-SearchAI.ps1) and instantiated open_clip_torch 4.3.0 models agree. The repository enforces torch 2.15.x and OpenCLIP >=4.2.1,<5. This takes precedence over the proposed 2.14 baseline. CUDA extras pin torch 2.15.0+cu132 with torchvision 0.29.2+cu132. The offline reference used matching CPU wheels. Both pinned Hugging Face safetensors were checked against their LFS SHA-256 before loading.

| Property | openclip | mobileclip2 |
| --- | --- | --- |
| Architecture, tag | ViT-B-32, openai, QuickGELU | MobileCLIP2-S0, dfndr2b |
| HF repository | [timm/vit_base_patch32_clip_224.openai](https://huggingface.co/timm/vit_base_patch32_clip_224.openai/tree/a6f597a30f7b82c51704746581f9a4e41421e878) | [timm/MobileCLIP2-S0-OpenCLIP](https://huggingface.co/timm/MobileCLIP2-S0-OpenCLIP/tree/095906d28bf54d7584dc411e8ffe448f34289e05) |
| open_clip_model.safetensors SHA-256 | `e6d1bd7789aa45192b3bf90570a789b478bae1b74ebcce7eddd908e83a2b7c31` | `ab91a1a0c4330d6b1913e24d5035dfdea15423316aaec649610c6b1c6ddd0e95` |
| RGB resize shortest side then center crop | 224 × 224 bicubic | 256 × 256 bilinear |
| Mean after scaling to [0,1] | 0.48145466, 0.4578275, 0.40821073 | 0, 0, 0 |
| Standard deviation | 0.26862954, 0.26130258, 0.27577711 | 1, 1, 1 |
| Text attention | causal | no causal mask |
| Output | 512 L2-normalized floats | 512 L2-normalized floats |

Both use the OpenCLIP SimpleTokenizer, lowercase cleaning, byte BPE, 49,408 entries, SOT 49406, EOT 49407, zero padding, context length 77 and int64 tokens. Both text towers have 12 layers, width 512 and eight heads. The compressed BPE file SHA-256 is `924691ac288e54409236115652ad4aa250f48203de50a9e4722a6ecd48d6804a`. Input layout is NCHW. The reference uses the registered evaluation transforms and fixed crops. Optional NaFlex and the separate CLAP audio tower are outside these reference pairs. Locally supplied weights are possible. None were available from a user or checked into this project.

## Ingestion and retrieval

[Find highlights](../src/game_clip_master/moments.py) samples local video via FFmpeg at 2 fps and width up to 480. Frames are individually converted from RGB to PIL, transformed, transferred, encoded, normalized and copied to NumPy. A scorer encodes its prompt batch once. A targeted query is followed by two negative prompts. The scoring function takes the positive versus negative cosine margin through a logistic transform with slope 12. Rankings for the audit use direct cosine similarity to expose dual-tower drift independently of that detection policy.

The UI defaults to CPU for model search. CUDA is selectable. The CLI also supports motion, OpenVINO and CUDA options. OpenVINO exports a fixed 1 × 3 × 224 × 224 ViT-B-32 image graph with precomputed text. The worker tests devices in isolation. Studio has a different backend and calibration.

The input stack includes local VODs, standard Windows Graphics Capture or DXCam, OBS replay saves through a local control connection, local audio input and streamed raw frames to FFmpeg. There is no general network-stream or image-folder indexing service in the main app. [Live capture](../src/game_clip_master/pipeline.py) keeps a bounded segment ring and one pending inference job. It can skip busy or stale samples. Motion, audio energy and peaks, optional CLAP, normalized HUD rectangles, templates, OCR, game profiles and an opt-in local League client are distinct signals. OpenCV resizes arrays and supports tracking. The manual recorder can sample 160 × 90 activity at 3 fps. Existing FFmpeg paths probe NVENC, QSV, AMF and x264, remux complete replays and render timed cuts. No injection, graphics hooks or process memory access are needed.

## What is cached

- [SQLite](../src/game_clip_master/storage/__init__.py) stores sessions keyed by text id, scores keyed by (session_id, time) with REAL vision, audio, HUD and fused values, events and exports by integer id, and archived session ids. Edit lists are JSON. None store per-frame embeddings.
- Text embeddings are normalized FP32 arrays in scorer memory, ordered by the prompt tuple. OpenVINO stores prompt strings and numeric arrays in text.json with the XML and BIN digests, reloaded as float32. Model receipts under models/&lt;key&gt;.json record name, weights, local path, byte size and SHA-256. The Qt thumbnail and still caches hold display images only.
- No SQLite vector table, FAISS index, NPY frame cache or reusable content key exists. A future vector store needs a new namespace, independent from receipts and existing project data. Measure the native inference and video paths separately before enabling them.

## Target matrix and runtime evidence

The requested primary platform is Windows 11 24H2+ x64. The repository targets Windows 11 desktop and portable CPU tooling. Earlier Windows builds, Windows 10, Linux desktop and macOS deployment requirements are unconfirmed. Preserve Linux testability. Treat the standalone ORT 1.32.0 track as a compatibility and measurement path. No commitment to macOS, Windows 10, or native ARM64/QNN support follows from an x64 build.

[Microsoft's version table](https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/onnx-versions) maps Windows ML 2.6.93 to ORT 1.30.1. The restored NuGet archive contains WinMLEpCatalog.h, WinMLAsync.h, winml/onnxruntime_cxx_api.h and CMake targets WindowsML::Api and WindowsML::OnnxRuntime. It exposes the raw C catalog API. Use self-contained deployment and the [catalog](https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/initialize-execution-providers) for targeted certified providers. The Windows Python package metadata specifies onnxruntime-windowsml 1.30.1.202610302006. Standalone PyPI lists 1.30.0 then 1.31.0. Do not substitute 1.30.0. The host and selected versions meet the Python requirements for both paths.

## Frozen CPU reference

The external pack contains freeze.py, instructions, original RGB arrays, per-model preprocessed inputs, query tokens, FP32 embeddings and baseline_metrics.json with timings and full rankings. No checkpoint, graph, golden vector or input array is tracked. Inputs are 64 original Game Clip Master Skyline frames across eight groups of eight. Three groups use the original flight scenes and five use generated game HUD states. This measures reproducible retrieval and timing on synthetic footage. Live game accuracy and hardware load remain open.

The fixed queries in order are “a plane at dawn over the mountains”, “flight towards a giant orange sun”, “a night flight under the moon”, “a video game victory screen”, “a defeat screen in a video game”, “a pause menu with a resume button”, “a game scoreboard with two teams” and “a critical low health warning in a game”.

| Measurement | ViT-B-32 | MobileCLIP2-S0 |
| --- | ---: | ---: |
| Cold / warm initialization, ms | 3874.15 / 1288.61 | 4050.72 / 1002.46 |
| Image encoder p50 / p95 / p99, ms | 68.56 / 91.34 / 93.85 | 50.67 / 80.29 / 99.13 |
| Image encoder throughput, frames/s | 14.19 | 17.30 |
| Preprocess + encode p50 / p95 / p99, ms | 75.67 / 97.89 / 100.96 | 55.35 / 85.91 / 117.30 |
| Preprocess + encode throughput, frames/s | 13.03 | 15.85 |
| Text encoder p50 / p95 / p99, ms | 40.02 / 58.61 / 68.08 | 37.53 / 59.12 / 66.44 |
| Peak process RSS, bytes | 1908768768 | 1248653312 |
| Peak VRAM | unavailable | unavailable |
| Text → image Recall@1 / @5 | 87.5% / 100% | 87.5% / 100% |
| Image → text Recall@1 / @5 | 84.375% / 100% | 73.4375% / 100% |

Debian 13, Python 3.12.16, torch 2.15.0+cpu, torchvision 0.29.2+cpu, open_clip_torch 4.3.0, timm 1.0.32, NumPy 2.3.5. Four CPU threads, batch one, one untimed warmup, 64 image and 32 text timings. Cold starts a new scorer in a fresh process after hashing, including ML imports. Warm recreates the scorer in process. Filesystem caches were not flushed. RSS samples include the corpus and Python allocator. No GPU was exposed. Recall is the fraction of queries with a matching class anywhere in the first K results. Ties use input order.

For reproduction, extract a working copy of the external pack and follow HOWTO.md from the audited checkout. Reuse frames.npy for exact pixels and obtain the two pinned Hugging Face checkpoints separately. Run `PYTHONPATH=src OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 python /path/to/copy/freeze.py`. The model ids, preprocessing, labels and ranking arrays are in the JSON. Timings vary.

| Frozen file | SHA-256 |
| --- | --- |
| baseline_metrics.json | `45972ec33ebebb2e8f3eaee21d242940da6c94815e4503f313dc6aacc819c4b9` |
| frames.npy | `bf50a684fd2858eb5e86adf19e84e927c153523588c06d1e05f06b73e3eebd21` |
| openclip.npz | `c1290185f1be6a01c0ed0769c15d43f3c43d29ebb1985d8b3eef105e3315e83d` |
| mobileclip2.npz | `3b83037e4a1dfe1da1527dff8b585f0c081ce545da1be04e8310f9c64b640690` |

**Decision.** The CPU reference is frozen. Proceed with isolated offline export tools. Leave the application and its current inference routes unchanged. The native milestone requires further parity, Windows hardware, cache and end-to-end evidence.
