"""Offline only. Convert a pinned, local Game Clip Master checkpoint into standalone encoders."""

import argparse
import gc
import json
import os
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from onnx_contract import (
    BATCH_MAX,
    BPE_SHA,
    MODELS,
    OPSET,
    PRECISIONS,
    TOWERS,
    contract,
    graph_spec,
    sha,
    verified_manifest,
    verify,
)


def export(args):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if args.output.exists():
        raise FileExistsError("Choose a new model directory")
    base = contract(args.model)
    if args.checkpoint.suffix.lower() != ".safetensors" or args.checkpoint.is_symlink():
        raise ValueError("Use a local regular safetensors file")
    verify(args.checkpoint, base["checkpoint_sha256"])
    import onnx
    import torch
    from open_clip.tokenizer import default_bpe

    from game_clip_master.vision.openclip import OpenCLIP

    verify(Path(default_bpe()), BPE_SHA)
    packages = {
        k: version(k)
        for k in ("open_clip_torch", "torch", "torchvision", "onnx", "onnxscript", "timm")
    }
    if packages["open_clip_torch"] != "4.3.0" or packages["onnx"] != "1.22.0":
        raise ValueError("Use the conversion environment in docs/onnx.md")
    torch.backends.mha.set_fastpath_enabled(False)
    torch.manual_seed(0)
    scorer = OpenCLIP("cpu", base["model_id"], base["weights"], checkpoint=args.checkpoint)
    model = scorer.model.eval()

    class Encoder(torch.nn.Module):
        def __init__(self, tower):
            super().__init__()
            self.clip = model
            self.tower = tower

        def forward(self, x):
            out = self.clip.encode_image(x) if self.tower == "vision" else self.clip.encode_text(x)
            return torch.nn.functional.normalize(out.float(), dim=-1)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        directory = Path(temp) / "bundle"
        directory.mkdir()
        base.update(files={}, converter=packages)
        for precision in PRECISIONS:
            if precision == "fp16":
                model.half()
            for tower in TOWERS:
                spec = graph_spec(base, tower, precision)
                shape = (2, *spec["input_shape"][1:])
                if tower == "vision":
                    x = torch.randn(
                        shape, dtype=torch.float16 if precision == "fp16" else torch.float32
                    )
                else:
                    x = torch.zeros(shape, dtype=torch.int64)
                    x[:, 0] = 49406
                    x[:, 1] = 49407
                path = directory / f"{tower}_encoder_{precision}.onnx"
                print("Exporting", path.name, flush=True)
                with torch.no_grad():
                    torch.onnx.export(
                        Encoder(tower).eval(),
                        (x,),
                        str(path),
                        dynamo=True,
                        opset_version=OPSET,
                        dynamic_shapes=({0: torch.export.Dim("batch", min=1, max=BATCH_MAX)},),
                        input_names=[spec["input_name"]],
                        output_names=[spec["output_name"]],
                        external_data=False,
                        verbose=False,
                    )
                gc.collect()
                onnx.checker.check_model(str(path))
                proto = onnx.load(str(path), load_external_data=False)
                if any(
                    o.domain not in ("", "ai.onnx") or o.version != OPSET
                    for o in proto.opset_import
                ):
                    raise ValueError(f"Unexpected opset imports {proto.opset_import}")
                if any(t.external_data for t in proto.graph.initializer):
                    raise ValueError("External initializers are disabled for these models")
                del proto
                base["files"][path.name] = spec | dict(bytes=path.stat().st_size, sha256=sha(path))
                gc.collect()
        manifest = directory / "model_manifest.json"
        manifest.write_text(json.dumps(base, indent=2, allow_nan=False), encoding="utf8")
        fingerprint = sha(manifest)
        verified_manifest(directory, fingerprint)
        directory.rename(args.output)
        print("Trusted manifest SHA-256", fingerprint)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=list(MODELS), required=True)
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    export(p.parse_args())
