from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import moments
from game_clip_master.capture import Frame
from game_clip_master.capture.file import VideoFile
from game_clip_master.controls import Controls
from game_clip_master.editor import load, rules
from game_clip_master.vision import similarity
from game_clip_master.vision.index import FrameIndex, directory, trim


class Tower:
    def __init__(self, *args, prompts=("goal", "menu", "pause"), **kwargs):
        self.calls = 0
        self.fingerprint = "test"
        self.prompts = prompts
        self.text = np.eye(3, 512, dtype=np.float32)

    def encode_image(self, rgb):
        self.calls += 1
        return np.eye(1, 512, (self.calls - 1) % 3, dtype=np.float32)

    def score(self, rgb):
        return similarity(self.encode_image(rgb), self.text, self.prompts)


def test_reuse_after_changing_prompt_without_decoding(tmp_path, sample, monkeypatch):
    path = sample()
    monkeypatch.setattr(moments, "OpenCLIP", Tower)
    monkeypatch.setattr(moments, "resolve", lambda *_: {"path": "fixture", "sha256": "test"})

    def find(query):
        return moments.highlights(
            path, tmp_path, engine="openclip", query=query, index_mb=128, seconds=1
        )

    first = find("win")
    assert first["index_misses"] == 6 and not first["index_hits"]
    monkeypatch.setattr(VideoFile, "frames", lambda *args, **kw: pytest.fail("second decode"))
    second = find("red team")
    assert second["index_hits"] == 6 and not second["index_misses"]
    assert load(second["edl"])["clips"][0]["label"] == "red team"
    monkeypatch.setattr(rules, "model_for", lambda *args: Tower())
    clip = dict(source=str(path), start=0, end=3)
    assert rules.search([clip], "win", home=tmp_path, model="openclip", index_mb=128) == [clip]


def test_range_identity_tamper_cancellation_and_eviction(tmp_path):
    path = tmp_path / "original"
    path.write_bytes(b"abc")
    tower = Tower()
    controls = Controls()

    def frames(start, end):
        for i in range(int((end - start) * 2)):
            yield Frame(start + i / 2, None)

    video = SimpleNamespace(media=SimpleNamespace(path=path), frames=frames, fps=2)

    def search(precision="fp32", model="a", start=0):
        return FrameIndex(tmp_path, model, precision, controls, 128).scores(
            video, tower, start, 150
        )

    initial = search()
    assert tower.calls == 300
    assert search() == initial and tower.calls == 300
    tower.text = tower.text[::-1]
    assert search() != initial and tower.calls == 300
    root = directory(tmp_path)
    (file,) = root.glob("*.f16")
    data = file.read_bytes()
    assert b"original" not in data
    file.write_bytes(b"!" * 32 + data[32:])
    search()
    assert tower.calls == 600
    search("fp16")
    search(model="b")
    search(start=10)
    path.write_bytes(b"def")
    search()
    assert tower.calls == 1780 and len(list(root.glob("*.f16"))) == 5
    controls.stop.set()
    with pytest.raises(InterruptedError):
        search()
    controls.stop.clear()

    def cancel(*args):
        controls.stop.set()

    controls.progress = cancel
    with pytest.raises(InterruptedError):
        search(model="cancel")
    assert len(list(root.iterdir())) == 5
    (root / "personal.f16").write_bytes(b"keep")
    assert trim(tmp_path, file.stat().st_size) == 4
    assert trim(tmp_path) == 1
    assert (root / "personal.f16").read_bytes() == b"keep" and path.read_bytes() == b"def"
