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
