"""Offline, fail-closed CPU parity against the frozen Game Clip Master PyTorch reference."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from onnx_contract import PRECISIONS, TOWERS, verified_manifest, verify

REFERENCE = "45972ec33ebebb2e8f3eaee21d242940da6c94815e4503f313dc6aacc819c4b9"


def compare(pred, ref, precision):
    if pred.shape != ref.shape or pred.dtype != np.float32 or not np.isfinite(pred).all():
        raise ValueError("Invalid encoder output")
    pred = pred.astype(np.float64)
    ref = ref.astype(np.float64)
    norms = np.linalg.norm(pred, axis=1)
    if not np.allclose(norms, 1, atol=2e-4):
        raise ValueError("Non-unit embeddings")
    cos = np.sum(pred * ref, axis=1) / (norms * np.linalg.norm(ref, axis=1))
    mean, minimum = float(cos.mean()), float(cos.min())
    limits = (0.99999, 0.9999) if precision == "fp32" else (0.999, 0.995)
    return dict(mean=mean, minimum=minimum, passed=mean >= limits[0] and minimum >= limits[1])


def retrieval(scores, labels, golden):
    result = {}
    for key, values, queries, targets in [
        ("image_to_text", scores, labels, np.arange(scores.shape[1])),
        ("text_to_image", scores.T, np.arange(scores.shape[1]), labels),
    ]:
        ranks = np.argsort(-values, axis=1, kind="stable")
        ref = np.asarray(golden[key]["ranking"])
        stats = {}
        for k in (1, 5):
            predicted = np.any(targets[ranks[:, :k]] == queries[:, None], axis=1)
            expected = np.any(targets[ref[:, :k]] == queries[:, None], axis=1)
            stats[f"recall_at_{k}"] = float(predicted.mean())
            stats[f"changed_hits_at_{k}"] = int(np.count_nonzero(predicted != expected))
            stats[f"identical_order_at_{k}"] = float(
                np.all(ref[:, :k] == ranks[:, :k], axis=1).mean()
            )
        stats["passed"] = not (stats["changed_hits_at_1"] or stats["changed_hits_at_5"])
        result[key] = stats
    return result


def encode(ort, path, spec, rows):
    # Hash and run the same immutable bytes. External files cannot be resolved.
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("Model changed during verification")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(raw, sess_options=options, providers=["CPUExecutionProvider"])
    del raw
    (input_,) = session.get_inputs()
    (output,) = session.get_outputs()
    if (
        input_.name != spec["input_name"]
        or input_.shape != spec["input_shape"]
        or output.name != "embeddings"
        or output.shape != spec["output_shape"]
    ):
        raise ValueError(f"Unexpected model interface: {input_.shape}, {output.shape}")
    rows = rows.astype(
        {"fp16": "float16", "fp32": "float32", "int64": "int64"}[spec["input_dtype"]], copy=False
    )

    def run(x):
        return session.run(None, {input_.name: x})[0]

    all_rows = np.concatenate([run(rows[i : i + 8]) for i in range(0, len(rows), 8)])
    for n in (1, 16):
        indices = np.arange(n) % len(rows)
        if not compare(run(rows[indices]), all_rows[indices], spec["precision_tag"])["passed"]:
            raise ValueError(f"Inconsistent outputs for batch {n}")
    return all_rows


def check(bundle, golden, manifest_sha256):
    if os.getenv("ALLOW_RELEASED_ONNX_OPSET_ONLY") not in (None, "1"):
        raise ValueError("Unsupported opset overrides must be removed")
    manifest = verified_manifest(bundle, manifest_sha256)
    key = manifest["key"]
    metrics = golden / "baseline_metrics.json"
    verify(metrics, REFERENCE)
    baseline = json.loads(metrics.read_bytes())["models"][key]
    if (
        baseline["checkpoint_sha256"] != manifest["checkpoint_sha256"]
        or baseline["tokenizer_sha256"] != manifest["tokenizer_sha256"]
    ):
        raise ValueError("Reference checkpoint or tokenizer mismatch")
    source = golden / f"{key}.npz"
    verify(source, baseline["vector_file_sha256"])
    import onnxruntime as ort

    runtime = ort.get_version_string()
    if runtime not in ("1.30.1", "1.32.0"):
        raise ValueError(f"Use the target ORT 1.30.1 or 1.32.0, got {runtime}")
    report = dict(
        model=key,
        runtime=runtime,
        provider="CPUExecutionProvider",
        manifest_sha256=manifest_sha256,
        batches=[1, 8, 16],
        passed=True,
    )
    with np.load(source, allow_pickle=False) as data:
        for p in PRECISIONS:
            vectors = {}
            result = {}
            for tower in TOWERS:
                name = f"{tower}_encoder_{p}.onnx"
                rows = data["images" if tower == "vision" else "tokens"]
                vectors[tower] = encode(ort, bundle / name, manifest["files"][name], rows)
                result[tower] = compare(
                    vectors[tower],
                    data["image_embeddings" if tower == "vision" else "text_embeddings"],
                    p,
                )
            result.update(
                retrieval(
                    vectors["vision"] @ vectors["text"].T, data["labels"], baseline["rankings"]
                )
            )
            report[p] = result
            report["passed"] &= all(item["passed"] for item in result.values())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--golden", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    result = check(args.bundle, args.golden, args.manifest_sha256)
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(0 if result["passed"] else 1)
