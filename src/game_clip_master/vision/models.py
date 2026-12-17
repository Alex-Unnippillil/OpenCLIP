"""User-local model receipts. Only prepare() is allowed to fetch model assets."""

import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from packaging.specifiers import SpecifierSet

from ..media import local_path

VISION = {"openclip": ("ViT-B-32", "openai"), "mobileclip2": ("MobileCLIP2-S0", "dfndr2b")}
MODELS = {**VISION, "clap": ("naflexclap_xxs", "laion_audio_xl_s1b")}
SOUNDS = (
    "crowd cheering",
    "a victory fanfare in a game",
    "a loud explosion",
    "quiet background ambience",
    "ordinary conversation",
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dependencies(device, *, online=False):
    if not online:
        os.environ["HF_HUB_OFFLINE"] = "1"
    if version("open_clip_torch") not in SpecifierSet(">=4.2.1,<5"):
        raise RuntimeError("Use open_clip_torch 4.2.1 or newer in the 4.x series")
    if version("torch") not in SpecifierSet(">=2.15,<2.16"):
        raise RuntimeError("This build requires torch 2.15.x")
    import open_clip
    import torch

    if device == "cuda":
        from ..doctor import check_target

        check_target(torch)
    return open_clip, torch


def receipt(home, key):
    return local_path(home) / "models" / f"{key}.json"


def resolve(home, key, verify=True):
    record = receipt(home, key)
    if not record.is_file():
        raise ValueError(f"Model missing. Run prepare-model --model {key} with this --home first.")
    data = json.loads(record.read_text(encoding="utf-8"))
    name, weights = MODELS[key]
    if not isinstance(data, dict) or (data.get("name"), data.get("weights")) != (name, weights):
        raise ValueError(f"Unexpected model configuration for {key}")
    path = local_path(data.get("path") or "")
    if not path.is_absolute() or path.suffix.lower() not in (".safetensors", ".bin"):
        raise ValueError("Invalid local checkpoint path")
    local_path(path.resolve())
    if not isinstance(data.get("sha256"), str) or len(data["sha256"]) != 64:
        raise ValueError("Missing SHA-256 fingerprint")
    if path.stat().st_size != data.get("bytes") or verify and digest(path) != data.get("sha256"):
        raise ValueError(f"Checkpoint changed for {key}. Check the source before re-provisioning.")
    return data


def inventory(home, verify=False):
    result = {}
    for key in MODELS:
        try:
            data = resolve(home, key, verify)
            result[key] = {
                "status": "verified" if verify else "present",
                "bytes": data["bytes"],
                "sha256": data["sha256"],
            }
        except (OSError, ValueError, TypeError) as exc:
            result[key] = {"status": "unavailable", "reason": str(exc)}
    return result


def prepare(home, key, checkpoint=None, expected=None):
    if checkpoint and key == "clap":
        raise ValueError("Use online CLAP provisioning once to cache the prompt tokens")
    name, weights = MODELS[key]
    api, _ = dependencies("cpu", online=not checkpoint)
    if checkpoint:
        path = local_path(checkpoint).absolute()
        if path.suffix.lower() != ".safetensors":
            raise ValueError("Use a trusted .safetensors checkpoint")
    else:
        cfg = api.get_pretrained_cfg(name, weights)
        if not cfg or not cfg.get("hf_hub"):
            raise RuntimeError("OpenCLIP has no registered Hub checkpoint for this model")
        path = local_path(api.download_pretrained(cfg)).absolute()
    if path.suffix.lower() not in (".bin", ".safetensors"):
        raise ValueError("Unexpected checkpoint type")
    fingerprint = digest(path)
    if expected and fingerprint != expected.lower():
        raise ValueError("SHA-256 does not match")
    data = dict(
        name=name, weights=weights, path=str(path), bytes=path.stat().st_size, sha256=fingerprint
    )
    # Run the actual transforms and towers before registering this checkpoint.
    if key == "clap":
        from ..capture import Frame
        from .clap import from_record

        data["tokens"] = api.get_tokenizer(name)(list(SOUNDS)).tolist()
        data["prompts"] = SOUNDS
        scorer = from_record(data, "cpu")
        value = scorer(Frame(0, np.zeros((1, 1, 3), np.uint8), pcm=np.zeros(16000, np.float32)))
    else:
        from .openclip import OpenCLIP

        scorer = OpenCLIP("cpu", name, weights, checkpoint=path)
        value, _ = scorer.score(np.zeros((224, 224, 3), np.uint8))
    if value is None or not np.isfinite(value):
        raise RuntimeError("Model failed its local inference check")
    target = receipt(home, key)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(data, tmp, indent=2)
    Path(tmp.name).replace(target)
    return {"cached": name, "weights": weights, "sha256": fingerprint, "inference": "passed"}
