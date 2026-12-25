import json
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import cli, doctor, drivers
from game_clip_master.capture import Frame
from game_clip_master.capture.audio import AudioTrack
from game_clip_master.editor import load
from game_clip_master.fusion import Scorer
from game_clip_master.media import probe
from game_clip_master.pipeline import Session, Settings
from game_clip_master.storage import Store
from game_clip_master.vision import Analyzer, Motion


def test_file_to_edl_to_mp4_with_database(sample, tmp_path, capsys):
    source = sample("a file's name.mp4")
    opts = ["--home", str(tmp_path)]
    assert (
        cli.main(
            [
                "scan-file",
                str(source),
                "--mark-at",
                "1.5",
                "--pre",
                ".5",
                "--post",
                ".5",
                "--audio",
                "--threshold",
                "1",
                *opts,
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["scores"] == 12 and report["events"] == 1
    assert load(report["edl"])["clips"] == [{"source": str(source), "start": 1, "end": 2}]
    out = tmp_path / "cut.mp4"
    assert cli.main(["render-edl", report["edl"], str(out), "--short-side", "72", *opts]) == 0
    assert probe(out).duration == pytest.approx(1, abs=0.05)
    with closing(sqlite3.connect(tmp_path / "clips.sqlite3")) as db:
        assert db.execute("SELECT status FROM sessions").fetchone() == ("finished",)
        assert db.execute("SELECT COUNT(audio) FROM scores").fetchone() == (12,)
        assert db.execute("SELECT label,start,end FROM events").fetchone() == ("manual", 1, 2)
        assert db.execute("SELECT project,path FROM exports").fetchone() == (
            report["session"],
            str(out),
        )


class Replay:
    def frames(self):
        for i in range(30):
            if i != 7:
                yield Frame(i / 10, np.full((48, 64, 3), 80, np.uint8))


def test_render_cli_delivers_mp4_when_history_cannot_open(tmp_path, sample, capsys):
    from game_clip_master.editor import save

    source = sample()
    plan = tmp_path / "edit.json"
    save(
        plan,
        dict(
            project="local",
            clips=[dict(source=str(source), start=0, end=1)],
            output_fps=30,
            aspect_ratio="16:9",
            encode_on="cpu",
        ),
    )
    output = tmp_path / "complete.mp4"
    blocked = tmp_path / "blocked"
    blocked.write_text("This is a file", encoding="utf-8")
    assert (
        cli.main(
            ["render-edl", str(plan), str(output), "--home", str(blocked), "--short-side", "90"]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["encoder"] == "libx264" and "history" in result["warning"]
    assert probe(output).frames == 30 and blocked.read_text(encoding="utf-8") == "This is a file"


def test_live_from_fake_source(tmp_path):
    config = Settings(1, 0.5, 4, 30, "16:9", (1.4, 2.9))
    with Store(tmp_path) as store:
        result = Session(store, Scorer(), config).live(Replay(), Analyzer(Motion()), 10, "libx264")
    assert result["events"] == 2 and result["repeated_frames"] == 1
    edl = Path(result["edl"])
    for clip in load(edl)["clips"]:
        assert probe(edl.parent / clip["source"]).duration == pytest.approx(clip["end"], abs=0.05)


def test_live_audio_alignment(tmp_path, monkeypatch):
    def start(self):
        self.callback(np.full((144000, 1), 2000, dtype=np.int16), 144000, None, None)
        return self

    monkeypatch.setattr(AudioTrack, "__enter__", start)
    monkeypatch.setattr(AudioTrack, "__exit__", lambda *args: None)
    with Store(tmp_path) as store:
        result = Session(store, Scorer(), Settings(0.7, 0.5, marks=(1.2,))).live(
            Replay(), Analyzer(Motion()), 10, "libx264", audio_device=1
        )
    edl = Path(result["edl"])
    path = edl.parent / load(edl)["clips"][0]["source"]
    assert probe(path).audio and probe(path).duration == pytest.approx(1.2, abs=0.06)


def test_real_kernel_guard_uses_result_and_sync(monkeypatch):
    monkeypatch.setattr(doctor, "driver_support", lambda: {"supports_13_2": True})
    calls = []

    class Matrix:
        is_cuda = True

        def __matmul__(self, other):
            calls.append("matmul")
            return self

        def __eq__(self, n):
            return np.array([n == 256])

    torch = SimpleNamespace(
        version=SimpleNamespace(cuda="13.2"),
        __version__="2.15.0+cu132",
        float32="float",
        cuda=SimpleNamespace(
            is_available=lambda: True,
            get_device_capability=lambda: (12, 0),
            get_device_name=lambda: "test",
            synchronize=lambda: calls.append("sync"),
        ),
        inference_mode=nullcontext,
        ones=lambda *a, **kw: Matrix(),
    )
    assert doctor.check_target(torch)["matmul"] == "passed"
    assert calls == ["matmul", "sync"]
    torch.cuda.get_device_capability = lambda: (8, 9)
    with pytest.raises(RuntimeError, match="sm_120"):
        doctor.check_target(torch)


@pytest.mark.parametrize("api,ok", [("13.1", False), ("13.2", True), ("14.0", True)])
def test_driver(monkeypatch, api, ok):
    monkeypatch.setattr(
        drivers.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=f" Driver Version: 601.32 CUDA Version: {api} "),
    )
    assert drivers.driver_support()["supports_13_2"] == ok


def test_shared_runtime_refused(monkeypatch):
    monkeypatch.setattr(doctor, "version", lambda name: "1.32.0" if name in doctor.ORT else None)
    with pytest.raises(RuntimeError, match="Conflicting"):
        doctor.providers()


def test_bad_scan_and_invalid_sampling(tmp_path):
    for fps in [1, 11]:
        with pytest.raises(ValueError):
            Settings(sample_fps=fps)
    assert cli.main(["scan-file", "unknown.mp4", "--home", str(tmp_path)]) == 1


def test_capture_checks_saved_audio_before_opening_stream(tmp_path, monkeypatch):
    import sys

    from game_clip_master.controls import Controls
    from game_clip_master.recording import record

    monkeypatch.setitem(
        sys.modules,
        "sounddevice",
        SimpleNamespace(
            query_hostapis=lambda: [{"name": "MME"}],
            query_devices=lambda: [dict(name="New mic", hostapi=0, max_input_channels=1)],
        ),
    )
    monkeypatch.setattr(AudioTrack, "__enter__", lambda *_: pytest.fail("Unexpected recording"))
    with Store(tmp_path) as store, pytest.raises(ValueError, match="Audio input changed"):
        Session(store, Scorer(), Settings()).live(
            Replay(), Analyzer(Motion()), 10, "libx264", audio_device=0, audio_label="Old mic (MME)"
        )
    with Store(tmp_path) as store, pytest.raises(ValueError, match="Audio input changed"):
        record(
            store,
            Replay(),
            Controls(),
            64,
            10,
            2,
            0,
            preferences={"input_label": "Old mic (MME)", "capture_encoder": "libx264"},
        )
