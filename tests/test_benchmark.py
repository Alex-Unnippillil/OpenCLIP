import tempfile

import pytest

from game_clip_master.benchmark import benchmark, describe
from game_clip_master.controls import Controls


def test_synthetic_benchmark_compares_actual_exports(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    ticks = []
    report = benchmark(Controls(lambda *args: ticks.append(args)), short_side=90, fps=30, seconds=1)
    assert [t[0] for t in ticks] == list(range(6))
    modes = {r["device"]: r for r in report["results"]}
    assert set(modes) == {"copy", "nvenc", "qsv", "amf", "cpu"}
    assert modes["cpu"]["fps"] > 0 and modes["copy"]["bytes"] > 0
    assert "Fastest tested encoder" in describe(report)
    assert not list(tmp_path.iterdir())


def test_cancel_performance_test_discards_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    control = Controls()
    control.progress = lambda i, *_: control.stop.set() if i == 1 else None
    with pytest.raises(InterruptedError):
        benchmark(control, short_side=90, fps=30, seconds=1)
    assert not list(tmp_path.iterdir())
