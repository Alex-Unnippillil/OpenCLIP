# Offline split encoders

Developer conversion only. The desktop continues to use its original inference path. No checkpoint, ONNX graph, plugin, LLM, conversion dependency or SDK is installed by these scripts.

## Reproduce

Start in the repository root in a fresh Python 3.12 environment. Use the two exact local safetensors in the [audit](phase0_audit.md) and the extracted, unchanged golden directory. Keep all outputs outside the repository.

```sh
python -m pip install torch==2.15.0+cpu torchvision==0.29.2+cpu --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e . open_clip_torch==4.3.0 timm==1.0.32 numpy==2.3.5 onnx==1.22.0 onnxscript==0.7.2 onnxruntime==1.32.0
python tools/export_onnx.py --model openclip --checkpoint ../clip.safetensors --output ../vit
python tools/export_onnx.py --model mobileclip2 --checkpoint ../mobile.safetensors --output ../mobile
```

Record the digest printed by **each trusted conversion** separately. Never take a digest from the same untrusted download as a model. Run the following for each bundle with its own digest.

```sh
python tools/verify_onnx_parity.py --bundle ../vit --golden ../golden --manifest-sha256 "$VIT_DIGEST"
python tools/verify_onnx_parity.py --bundle ../mobile --golden ../golden --manifest-sha256 "$MOBILE_DIGEST"
```

The tool checks the manifest, exact filenames, metadata, file sizes and all four SHA-256 hashes before importing ORT. It rechecks the bytes passed to each CPU session. Weights are inline. Only use trusted converters and pinned runtimes. A digest establishes integrity relative to the chosen source. It cannot make an arbitrary graph safe.

The exporter uses Dynamo with dynamic batch 1–16 and static remaining dimensions, opset 20, int64 tokens and precision-specific RGB input. FP16 is the deployment candidate. Both towers normalize in FP32. No opset override, quantization or external data is needed. Reference and candidate graphs use distinct filenames. Generation fails if the destination already exists.

## Recorded CPU results

The Python verifier ran on Linux ORT 1.32.0. An independent offline C++ SDK check used Linux ORT 1.30.1 with telemetry and network disabled. Both ran all eight graphs, batches 1, 8 and 16. These checks do not establish Windows accelerator support. The table reports FP16 cosine similarity against PyTorch on 1.32.0, rounded to 7 decimals.

| Encoder | Vision mean | Vision minimum | Text mean | Text minimum |
| --- | ---: | ---: | ---: | ---: |
| ViT-B-32 | 0.9999992 | 0.9999983 | 0.9999999 | 0.9999998 |
| MobileCLIP2-S0 | 0.9999716 | 0.9999592 | 0.9999999 | 0.9999998 |

Both runtimes preserved every class-level Recall@1 and Recall@5 decision in both directions on all 64 synthetic frames and 8 prompts. FP32 minimum cosine exceeded 0.99999999. FP16 minimum exceeded 0.99995. The gate requires mean/minimum cosine of 0.99999/0.9999 for FP32 and 0.999/0.995 for FP16, unit finite outputs and unchanged per-query recall hits. Exact order is measured separately. FP32 reproduced every ordered top five. In Python FP16 one ViT image and two MobileCLIP images changed text order within the top five. One MobileCLIP query also selected a different first frame in the same class. Evaluate ties again with real gameplay before switching the application.

Recorded manifest fingerprints from this run (a different exporter environment may produce different bytes).

- ViT-B-32 `a1fd34d4ff67e8704de0a902f6d03f2ece034cf04fa7b48d6153bf0b4282ef4d`
- MobileCLIP2-S0 `19a0502c827f3fbc0130ff26602baaaa8de4c6605500ce24c436b020580c2516`
