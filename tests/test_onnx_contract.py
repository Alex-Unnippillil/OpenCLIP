"""The integrity gate must run on the base install, before any ORT import."""

import json
from importlib import import_module
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def contract(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    return import_module("onnx_contract")


def test_integrity_gate(contract, tmp_path):
    base = contract.contract("openclip")
    files = {}
    for p in contract.PRECISIONS:
        for tower in contract.TOWERS:
            name = f"{tower}_encoder_{p}.onnx"
            path = tmp_path / name
            path.write_bytes(b"test")
            files[name] = contract.graph_spec(base, tower, p) | dict(
                bytes=4, sha256=contract.sha(path)
            )
    m = tmp_path / "model_manifest.json"
    m.write_text(json.dumps(base | dict(files=files)))
    digest = contract.sha(m)
    assert contract.verified_manifest(tmp_path, digest)["opset"] == 20
    path.write_bytes(b"swap")
    with pytest.raises(ValueError, match="SHA-256"):
        contract.verified_manifest(tmp_path, digest)
    m.write_text(json.dumps(base | dict(files=files, opset=27)))
    with pytest.raises(ValueError, match="Manifest SHA-256"):
        contract.verified_manifest(tmp_path, digest)
    with pytest.raises(ValueError, match="contract"):
        contract.verified_manifest(tmp_path, contract.sha(m))


def test_parity_rejects_changed_hits_and_invalid_rows(contract):
    parity = import_module("verify_onnx_parity")
    a = np.eye(3, dtype=np.float32)
    correct = np.argsort(-a, axis=1, kind="stable")
    gold = dict.fromkeys(("image_to_text", "text_to_image"), {"ranking": correct})
    assert parity.compare(a, a, "fp32")["passed"]
    assert not parity.compare(a, a[::-1], "fp16")["passed"]
    with pytest.raises(ValueError):
        parity.compare(a * np.nan, a, "fp16")
    changed = parity.retrieval(a[::-1], np.arange(3), gold)
    assert all(r["changed_hits_at_1"] == 2 and not r["passed"] for r in changed.values())
