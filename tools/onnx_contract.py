"""Offline model contract. Verify a separately trusted manifest digest before any ONNX parsing."""

import hashlib
import hmac
import json
import re
from pathlib import Path

OPSET = 20
BATCH_MAX = 16
BPE_SHA = "924691ac288e54409236115652ad4aa250f48203de50a9e4722a6ecd48d6804a"
MODELS = {
    "openclip": (
        "ViT-B-32",
        "openai",
        224,
        "bicubic",
        [0.48145466, 0.4578275, 0.40821073],
        [0.26862954, 0.26130258, 0.27577711],
        "e6d1bd7789aa45192b3bf90570a789b478bae1b74ebcce7eddd908e83a2b7c31",
    ),
    "mobileclip2": (
        "MobileCLIP2-S0",
        "dfndr2b",
        256,
        "bilinear",
        [0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0],
        "ab91a1a0c4330d6b1913e24d5035dfdea15423316aaec649610c6b1c6ddd0e95",
    ),
}
TOWERS = ("vision", "text")
PRECISIONS = ("fp32", "fp16")


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(path, expected):
    if (
        not isinstance(expected, str)
        or re.fullmatch("[0-9a-f]{64}", expected) is None
        or not hmac.compare_digest(sha(path), expected)
    ):
        raise ValueError(f"SHA-256 mismatch for {Path(path).name}")


def contract(key):
    name, tag, res, interpolation, mean, std, checkpoint = MODELS[key]
    return dict(
        schema_version=1,
        key=key,
        model_id=name,
        weights=tag,
        checkpoint_sha256=checkpoint,
        precision_tag="fp16",
        opset=OPSET,
        embed_dim=512,
        batch=[1, BATCH_MAX],
        preprocess_version=f"openclip-4.3.0-rgb-shortest-{interpolation}-center-{res}-v1",
        mean=mean,
        std=std,
        resize_mode="shortest",
        crop="center",
        interpolation=interpolation,
        tokenizer_sha256=BPE_SHA,
        tokenizer=dict(
            kind="SimpleTokenizer",
            clean="lower",
            context_length=77,
            vocab_size=49408,
            sot=49406,
            eot=49407,
            pad=0,
        ),
        input_shape={"vision": ["batch", 3, res, res], "text": ["batch", 77]},
    )


def graph_spec(base, tower, precision):
    vision = tower == "vision"
    return dict(
        tower=tower,
        precision_tag=precision,
        input_shape=base["input_shape"][tower],
        input_name="images" if vision else "tokens",
        input_dtype=precision if vision else "int64",
        output_name="embeddings",
        output_dtype="fp32",
        output_shape=["batch", base["embed_dim"]],
    )


def verified_manifest(directory, expected):
    manifest = directory / "model_manifest.json"
    if manifest.is_symlink() or manifest.stat().st_size > 65536:
        raise ValueError("Invalid manifest")
    raw = manifest.read_bytes()
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected):
        raise ValueError("Manifest SHA-256 mismatch")
    data = json.loads(raw)
    base = contract(data["key"])
    if any(data.get(k) != v for k, v in base.items()):
        raise ValueError("Model contract mismatch")
    required = {f"{t}_encoder_{p}.onnx": graph_spec(base, t, p) for p in PRECISIONS for t in TOWERS}
    if set(data["files"]) != set(required):
        raise ValueError("Expected two split encoder pairs")
    for filename, fields in required.items():
        spec = data["files"][filename]
        if any(spec.get(k) != v for k, v in fields.items()):
            raise ValueError("Graph contract mismatch")
        path = directory / filename
        if (
            path.is_symlink()
            or not path.is_file()
            or not 0 < path.stat().st_size == spec["bytes"] < 2**31
        ):
            raise ValueError(f"Invalid model file {filename}")
        verify(path, spec["sha256"])
    return data
