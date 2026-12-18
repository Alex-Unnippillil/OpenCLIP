"""Optional CPU integration test with real model code and synthetic weights.

Run with Python in a separate AI-enabled environment. No pretrained weights,
network access, audio inputs or desktop capture are required.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"


def smoke(home):
    import numpy as np
    import open_clip
    import torch
    from safetensors.torch import save_model

    from game_clip_master.capture import Frame
    from game_clip_master.vision.clap import from_record
    from game_clip_master.vision.models import MODELS, SOUNDS, inventory, prepare
    from game_clip_master.vision.openclip import OpenCLIP
    from game_clip_master.vision.openvino import OpenVINO, export_bundle

    torch.manual_seed(72)
    torch.set_num_threads(2)
    image = np.random.default_rng(43).integers(0, 256, size=(256, 384, 3), dtype=np.uint8)
    for key, (name, weights) in MODELS.items():
        path = home / f"{key}.safetensors"
        model = open_clip.create_model(name, pretrained=None, force_quick_gelu=key == "openclip")
        save_model(model.eval(), path)
        del model
        if key == "clap":
            # Avoid the external tiktoken vocabulary. Exercise the transformer
            # with synthetic integer inputs of the model's native context length.
            tokens = np.full((len(SOUNDS), 256), 50258, np.int32)
            tokens[:, 0] = 50259
            tokens[:, 1] = np.arange(len(SOUNDS)) + 90
            tokens[:, 2] = 50257
            data = dict(
                name=name, weights=weights, path=str(path), tokens=tokens.tolist(), prompts=SOUNDS
            )
            hook = from_record(data, "cpu")
            wave = np.sin(2 * np.pi * 440 * np.arange(16000) / 16000).astype(np.float32)
            score = hook(Frame(0, image, pcm=wave))
            assert 0 <= score <= 1
        else:
            prepare(home, key, path)
            assert inventory(home, True)[key]["status"] == "verified"
            scorer = OpenCLIP.prepared(home, key, "cpu")
            score, label = scorer.score(image)
            assert 0 <= score <= 1 and label
            if key == "openclip":
                bundle = home / "ir"
                export_bundle(scorer, bundle)
                runtime = OpenVINO(bundle)
                try:
                    actual, _ = runtime.score(image)
                    assert abs(actual - score) < 0.03, (score, actual)
                    print("OpenVINO", runtime.device, "score difference", abs(actual - score))
                finally:
                    runtime.close()
            del scorer
        print(name, "passed synthetic inference")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        smoke(Path(directory))
