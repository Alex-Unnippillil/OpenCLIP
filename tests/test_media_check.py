import json
import subprocess

import pytest

from game_clip_master import cli, doctor


def test_media_check_encodes_probes_and_decodes_without_capture(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert doctor.media_check()["passed"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_required_media_check_fails_cleanly(missing, monkeypatch, capsys, tmp_path):
    from game_clip_master import media

    original = media.run_tool

    def run(args, **kwargs):
        if args[0] == missing:
            raise FileNotFoundError(f"Missing {missing}")
        return original(args, **kwargs)

    monkeypatch.setattr(media, "run_tool", run)
    monkeypatch.setattr(doctor, "report", lambda _: {"target_ready": False})
    options = ["doctor", "--home", str(tmp_path)]
    assert cli.main(options) == 0
    assert "media_check" not in json.loads(capsys.readouterr().out)
    assert cli.main([*options, "--require-media"]) == 1
    result = capsys.readouterr()
    check = json.loads(result.out)["media_check"]
    assert not check["passed"] and missing in check["error"]
    assert "PATH" in result.err
    assert not list(tmp_path.iterdir())


def test_required_media_is_independent_of_cuda(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "report", lambda _: {"target_ready": False})
    monkeypatch.setattr(doctor, "media_check", lambda: {"passed": True})
    options = ["doctor", "--require-media", "--home", str(tmp_path)]
    assert cli.main(options) == 0
    assert cli.main([*options, "--require-target"]) == 1


def test_media_timeout_is_recoverable(monkeypatch):
    def timeout():
        raise subprocess.TimeoutExpired("ffmpeg", 20)

    monkeypatch.setattr(doctor, "check_media", timeout)
    assert not doctor.media_check()["passed"]


def test_encoder_errors_cannot_claim_a_fallback(monkeypatch):
    def fail(*args):
        raise RuntimeError("Encode failed")

    monkeypatch.setattr(doctor, "trial", fail)
    trials = doctor.encoder_trials(["libx264", "h264_nvenc"])
    assert all(not trial["passed"] and "selected" not in trial for trial in trials.values())
    assert "Not included" in trials["av1_nvenc"]["error"]
    headline, summary = doctor.describe_pc(
        {
            "media_check": {"passed": True},
            "encoder_trials_1080p30": trials,
            "cuda": {},
            "nvidia_driver": {},
            "openvino_trials": {},
        }
    )
    assert "No H.264" in headline and "no device tested" in summary


def test_device_trials_continue_after_plugin_failure(monkeypatch):
    from game_clip_master.vision import openvino

    def check(name):
        if name == "NPU":
            raise TimeoutError("Device stalled")

    monkeypatch.setattr(openvino, "test_device", check)
    trials = doctor.device_trials(["NPU", "CPU"])
    assert trials["CPU"]["passed"] and not trials["NPU"]["passed"]
    assert "Device stalled" in trials["NPU"]["error"]
    assert doctor.device_trials({"error": "Discovery failed"}) == {}


def test_doctor_probes_installed_cpu_plugin(tmp_path, capsys):
    pytest.importorskip("openvino")
    assert cli.main(["doctor", "--probe-devices", "--home", str(tmp_path)]) == 0
    checks = json.loads(capsys.readouterr().out)
    assert checks["openvino_trials"]["CPU"]["passed"], checks["openvino_trials"]
    assert "encoder_trials_1080p30" not in checks
