import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master.capture import Frame
from game_clip_master.fusion import Scorer, Signals
from game_clip_master.vision import Analyzer, Motion, models
from game_clip_master.vision import openclip as clip
from game_clip_master.vision import openvino as engine


def test_hysteresis_cooldown_and_same_label_suppression():
    scorer = Scorer(window=0.1, threshold=0.7, hysteresis=0.2, cooldown=1, dedup=4)
    values = [
        (0, 0.9, "A"),
        (0.2, 0.6, "A"),
        (0.4, 0.9, "A"),
        (0.6, 0.3, "A"),
        (0.8, 0.9, "B"),
        (1, 0.2, "A"),
        (1.2, 0.9, "A"),
        (1.4, 0.2, "A"),
        (1.6, 0.9, "B"),
        (3, 0.2, "A"),
        (4, 0.9, "A"),
    ]
    assert [t for t, v, name in values if scorer.update(Signals(t, v), name).triggered] == [
        0,
        1.6,
        4,
    ]


def test_window_weights_and_missing_modalities():
    scorer = Scorer(window=1, weights=(2, 1, 1))
    assert scorer.update(Signals(0, 1, 0, 0), "A").score == 0.5
    assert scorer.update(Signals(0.5, 1), "A").score == 0.75
    assert scorer.update(Signals(1, 0), "A").score == 0.5
    with pytest.raises(ValueError):
        scorer.update(Signals(1, 0.5), "A")
    with pytest.raises(ValueError):
        scorer.update(Signals(2, float("nan")), "A")


def test_synchronous_hooks():
    analyzer = Analyzer(Motion(), audio_hook=lambda frame: frame.time, hud_hook=lambda f: 0.8)
    rgb = np.zeros((2, 2, 3), dtype=np.uint8)
    assert analyzer.sample(Frame(0.5, rgb))[0] == Signals(0.5, 0, 0.5, 0.8)
    assert analyzer.sample(Frame(0.9, rgb + 240))[0] == Signals(0.9, 1, 0.9, 0.8)


class Tensor:
    def __init__(self, array):
        self.array = np.array(array, dtype=np.float32)

    def to(self, device):
        return self

    def unsqueeze(self, dim):
        return self

    def float(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.array


def test_openclip_caches_prompts_and_uses_keywords(monkeypatch):
    calls = []
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_DISABLE_TELEMETRY", "1")
    monkeypatch.setattr(
        models, "version", lambda name: "4.2.1" if name == "open_clip_torch" else "2.15.0"
    )

    class Model:
        def eval(self):
            calls.append("eval")

        def encode_text(self, tokens, *, normalize):
            assert normalize
            calls.append("text")
            return Tensor([[1, 0], [0, 1], [-1, 0]])

        def encode_image(self, image, *, normalize):
            assert normalize
            calls.append("image")
            return Tensor([[1, 0]])

    def create(name, *, pretrained, device, weights_only, force_naflex_vision, **kwargs):
        assert name == "ViT-B-32" and pretrained == "test.safetensors" and weights_only
        assert kwargs["force_quick_gelu"]
        return Model(), None, lambda img: Tensor([1])

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(inference_mode=nullcontext))
    monkeypatch.setitem(
        sys.modules,
        "open_clip",
        SimpleNamespace(
            get_pretrained_cfg=lambda *a: dict(
                mean=[], std=[], interpolation="bicubic", resize_mode="shortest", quick_gelu=True
            ),
            get_tokenizer=lambda name: lambda strings: Tensor([1]),
            create_model_and_transforms=create,
        ),
    )
    model = clip.OpenCLIP("cpu", checkpoint="test.safetensors", prompts=["win", "loss", "idle"])
    for _ in range(2):
        value, label = model.score(np.zeros((8, 8, 3), dtype=np.uint8))
        assert value > 0.99 and label == "win"
    assert calls == ["eval", "text", "image", "image"]


@pytest.fixture
def bundle(tmp_path):
    payload = {"text": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "prompts": ["red", "green", "blue"]}
    (tmp_path / "text.json").write_text(json.dumps(payload))
    return tmp_path


def test_fallback_on_driver_crash_or_timeout(bundle, monkeypatch):
    attempts = []

    class Fake:
        def __init__(self, path, device):
            self.pipe = self
            self.device = device
            attempts.append(device)

        def send(self, value):
            self.value = value

        def receive(self, timeout):
            if self.device == "NPU":
                raise EOFError("driver stopped")
            if self.device == "GPU":
                raise TimeoutError
            return np.array([[1, 0, 0]])

        def close(self):
            self.closed = True

    monkeypatch.setattr(engine, "Worker", Fake)
    monkeypatch.setattr(engine, "intel_npu_driver", lambda: {"DriverVersion": "old"})
    model = engine.OpenVINO(bundle)
    assert attempts == ["NPU", "GPU", "CPU"]
    assert model.score(np.zeros((8, 8, 3), dtype=np.uint8))[1] == "red"
    assert set(model.errors) == {"NPU", "GPU"}
    model.close()


def test_openvino_cpu_graph(bundle, monkeypatch):
    ov = pytest.importorskip("openvino")
    from openvino import opset13 as ops

    data = ops.parameter([1, 3, 224, 224], np.float32)
    graph = ov.Model([ops.reduce_mean(data, [2, 3], False)], [data])
    ov.save_model(graph, bundle / "vision.xml")
    monkeypatch.setattr(engine, "intel_npu_driver", lambda: None)
    model = engine.OpenVINO(bundle)
    try:
        rgb = np.full((32, 48, 3), [255, 0, 0], dtype=np.uint8)
        assert model.score(rgb)[1] == "red"
        assert model.device in ("NPU", "GPU", "CPU")
    finally:
        model.close()


def test_clap_patches_cached_and_aligned(monkeypatch):
    from game_clip_master.vision.clap import NaFlexCLAP

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(inference_mode=nullcontext))
    calls = []

    class Model:
        audio = SimpleNamespace(cfg=SimpleNamespace(audio_seq_len=1504))

        def to(self, device):
            return self

        def eval(self):
            return self

        def encode_text(self, tokens, *, normalize):
            calls.append("text")
            return Tensor([[1, 0], [0, 1], [-1, 0]])

        def encode_audio(self, batch, *, normalize):
            assert sorted(batch) == ["patch_coord", "patch_valid", "patches"]
            return Tensor([[1, 0]])

    def factory(*, max_seq_len):
        assert max_seq_len == 1504
        return lambda wave: {k: Tensor([1]) for k in ("patches", "patch_coord", "patch_valid")}

    hook = NaFlexCLAP(
        Model(),
        factory,
        Tensor([1]),
        ["cheering", "speech", "quiet"],
        lambda t: None if t < 1 else (Tensor([0]), 32000),
    )
    frame = np.zeros((8, 8, 3), np.uint8)
    assert hook(Frame(0.5, frame)) is None
    assert hook(Frame(1, frame)) > 0.9
    assert hook(Frame(2, frame)) > 0.9
    assert calls == ["text"]
