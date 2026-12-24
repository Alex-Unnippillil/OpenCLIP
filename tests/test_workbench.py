"""Exercise the desktop's capture, edit and export paths with local synthetic media."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from game_clip_master import cli, doctor
from game_clip_master.capture import Frame
from game_clip_master.capture.audio import AudioTrack
from game_clip_master.capture.file import VideoFile
from game_clip_master.controls import Controls
from game_clip_master.editor import load, save
from game_clip_master.editor.timeline import Timeline, preview
from game_clip_master.fusion import Scorer
from game_clip_master.media import local_path, probe
from game_clip_master.pipeline import Session, Settings
from game_clip_master.storage import Store
from game_clip_master.vision import Analyzer, Hud, Motion
from game_clip_master.vision.models import digest, inventory, resolve


def test_review_relative_clips_and_restore(sample, tmp_path):
    source = sample("round one.mp4")
    original = tmp_path / "original.edl.json"
    save(
        original,
        dict(
            project="round",
            output_fps=30,
            aspect_ratio="16:9",
            clips=[
                dict(source=source.name, start=0, end=1),
                dict(source=source.name, start=1, end=2),
            ],
        ),
    )
    before = original.read_bytes()
    timeline = Timeline(original)
    assert timeline.move(0, -1) == 0
    assert timeline.move(1, -1) == 0
    assert timeline.clips[0]["start"] == 1
    with pytest.raises(ValueError):
        timeline.trim(0, 1, 0)
    assert timeline.clips[0]["end"] == 2
    timeline.trim(0, 1.1, 1.8)
    assert preview(timeline.clips[0]).startswith(b"\x89PNG")
    timeline.remove(1)
    with pytest.raises(ValueError):
        timeline.remove(0)
    out = tmp_path / "subdir" / "modified.json"
    out.parent.mkdir()
    timeline.write(out, "9:16", 24)
    assert load(out)["clips"] == [dict(source=str(source), start=1.1, end=1.8)]
    assert original.read_bytes() == before


def test_live_user_mark_and_graceful_stop(tmp_path):
    controls = Controls()
    released = []

    class Replay:
        def frames(self):
            try:
                for i in range(100):
                    if i == 8:
                        controls.mark.set()
                    if i == 15:
                        controls.stop.set()
                    yield Frame(i / 10, np.zeros((48, 64, 3), np.uint8))
            finally:
                released.append(True)

    with Store(tmp_path) as store:
        result = Session(store, Scorer(), Settings(0.5, 4), controls).live(
            Replay(), Analyzer(Motion()), 10, "libx264"
        )
    assert released and result["events"] == 1 and result["captured_seconds"] == 1.5
    path = Path(result["edl"])
    clip = load(path)["clips"][0]
    assert clip["end"] == 1.2 and probe(path.parent / clip["source"]).duration == pytest.approx(
        1.2, abs=0.05
    )
    assert not list(path.parent.glob("ring-*"))
    with Store(tmp_path) as store:
        row = store.history()[0]
        assert row["edl"] == str(path) and row["events"] == 1 and row["status"] == "finished"
        assert Path(row["latest"]).is_file()


def test_recording_audio_window_and_live_history(sample):
    frames = list(VideoFile(sample(), 4, True, True).frames())
    assert frames[0].pcm.shape == (4000,) and frames[0].rate == 16000
    assert frames[-1].pcm.size == 32000
    silent = sample("silent.mp4", False)
    assert all(f.pcm is None for f in VideoFile(silent, 4, True, True).frames())
    track = AudioTrack(0, 3)
    assert track.recent(2) is None
    track.callback(np.full((144000, 1), 16384, np.int16), 144000, None, None)
    assert track.recent(2).shape == (96000,)
    assert np.allclose(track.recent(2), 0.5)


def test_hud_region_excludes_surrounding_motion(tmp_path):
    hud = Hud((0, 0, 0.5, 0.5))
    frame = Frame(0, np.zeros((64, 96, 3), np.uint8))
    assert hud(frame) == 0
    frame.rgb[:, 48:] = 255
    assert hud(frame) == 0
    frame.rgb[:32, :48] = 255
    assert hud(frame) == 1
    path = tmp_path / "victory.png"
    Image.fromarray(frame.rgb[:32, :48]).save(path)
    match = Hud((0, 0, 0.5, 0.5), path)
    assert match(frame) == 1
    frame.rgb.fill(0)
    assert match(frame) == 0
    with pytest.raises(ValueError):
        Hud((0, 1, 0.4, 0.2))


def test_cli_hud_history_and_no_events(sample, tmp_path, capsys):
    source = sample()
    opts = ["--home", str(tmp_path)]
    assert (
        cli.main(
            [
                "scan-file",
                str(source),
                "--hud-region",
                "0",
                "0",
                "1",
                ".25",
                "--threshold",
                "1",
                "--mark-at",
                "4",
                *opts,
            ]
        )
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["events"] == 0 and data["unused_marks"] == [4] and data["edl"] is None
    assert cli.main(["history", *opts]) == 0
    assert json.loads(capsys.readouterr().out)[0]["session"] == data["session"]
    with Store(tmp_path) as store:
        assert store.db.execute("SELECT COUNT(hud) FROM scores").fetchone()[0] == 12
    assert cli.main(["run-live", "--clap", *opts]) == 1
    assert "explicit --audio-device" in capsys.readouterr().err
    assert cli.main(["scan-file", str(source), "--vision", "openclip", *opts]) == 1
    assert "prepare-model" in capsys.readouterr().err


def test_model_inventory_checks_before_inference(tmp_path):
    path = tmp_path / "model.safetensors"
    path.write_bytes(b"fake")
    data = dict(name="ViT-B-32", weights="openai", path=str(path), bytes=4, sha256=digest(path))
    record = tmp_path / "models" / "openclip.json"
    record.parent.mkdir()
    record.write_text(json.dumps(data))
    assert resolve(tmp_path, "openclip") == data
    assert inventory(tmp_path, True)["openclip"]["status"] == "verified"
    path.write_bytes(b"edit")
    assert inventory(tmp_path, True)["openclip"]["status"] == "unavailable"
    with pytest.raises(ValueError, match="changed"):
        resolve(tmp_path, "openclip")


def test_automatic_trigger_to_export_and_session_detail(tmp_path, capsys):
    source = tmp_path / "event.mp4"
    # Four quiet samples followed by repeated full-frame changes.
    rgb = np.zeros((12, 48, 64, 3), np.uint8)
    rgb[4::2] = 255
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-video_size",
            "64x48",
            "-framerate",
            "4",
            "-i",
            "pipe:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        input=rgb.tobytes(),
        check=True,
    )
    opts = ["--home", str(tmp_path)]
    assert (
        cli.main(
            [
                "scan-file",
                str(source),
                "--pre",
                ".5",
                "--post",
                ".5",
                "--hud-region",
                "0",
                "0",
                "1",
                "1",
                *opts,
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["events"] == 1
    out = tmp_path / "highlights.mp4"
    assert cli.main(["render-edl", result["edl"], str(out), "--short-side", "72", *opts]) == 0
    capsys.readouterr()
    assert cli.main(["history", "--session", result["session"], *opts]) == 0
    details = json.loads(capsys.readouterr().out)
    event = details["events"][0]
    assert event["label"] == "motion" and event["score"] == pytest.approx(1)
    assert (event["time"], event["start"], event["end"]) == (1.5, 1, 2)
    assert details["exports"][0]["path"] == str(out)
    assert probe(out).duration == pytest.approx(1, abs=0.05)


def test_ffprobe_minimum_and_encoder_fallback(monkeypatch):
    monkeypatch.setattr(
        doctor,
        "run",
        lambda args, t: "ffmpeg version 9.1" if args[0] == "ffmpeg" else "ffprobe version 7.1",
    )
    monkeypatch.setattr(doctor, "encoders", lambda: ["h264_nvenc", "libx264"])
    attempted = []

    def trial(name, *args):
        attempted.append(name)
        if name != "libx264":
            raise RuntimeError("No hardware")

    monkeypatch.setattr(doctor, "trial", trial)
    assert not doctor.ffmpeg()["supported"]
    results = doctor.encoder_trials()
    assert not results["h264_nvenc"]["passed"] and results["libx264"]["passed"]
    assert results["h264_nvenc"]["selected"] == "libx264"
    assert attempted == ["h264_nvenc", "libx264"]


def test_cancellation_closes_media_and_records_status(sample, tmp_path):
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError), Store(tmp_path) as store:
        Session(store, Scorer(), Settings(), controls).scan(VideoFile(sample()), Analyzer(Motion()))
    with Store(tmp_path) as store:
        assert store.history()[0]["status"] == "cancelled"
        with pytest.raises(ValueError, match="Unknown session"):
            store.details("absent")


def test_damaged_openvino_bundle_rejected_before_compile(tmp_path):
    from game_clip_master.vision.openvino import OpenVINO

    (tmp_path / "vision.xml").write_text("edited")
    (tmp_path / "text.json").write_text(json.dumps({"sha256": {"vision.xml": "wrong"}}))
    with pytest.raises(ValueError, match="changed"):
        OpenVINO(tmp_path)


@pytest.mark.parametrize(
    "value",
    [
        r"\\server\share\clip.mp4",
        r"\\?\C:\clip.mp4",
        "https://example.com/clip.mp4",
        "file:remote.mp4",
        "C:relative.mp4",
        "clip.mp4:stream",
    ],
)
def test_non_local_inputs(value):
    with pytest.raises(ValueError):
        local_path(value)


@pytest.mark.skipif(
    sys.platform != "win32" and not os.environ.get("DISPLAY"), reason="needs Tk display"
)
def test_desktop_scan_edit_preview_export(sample, tmp_path):
    import tkinter as tk

    from game_clip_master.desktop import Desktop

    root = tk.Tk()
    root.withdraw()
    app = Desktop(root, tmp_path)

    def wait_until_idle():
        deadline = time.monotonic() + 60
        while app.task is not None:
            assert time.monotonic() < deadline, app.status.get()
            root.update()
            time.sleep(0.025)
        root.update()

    try:
        source = sample()
        app.values["source"].set(str(source))
        app.values["marks"].set("1.5")
        app.values["threshold"].set("1")
        app.scan()
        wait_until_idle()
        assert app.timeline and app.rows[0]["events"] == 1, app.status.get()
        app.values["start"].set(".5")
        app.values["end"].set("2.5")
        app.trim()
        app.show_frame()
        wait_until_idle()
        assert app.image.width() == 320, app.status.get()
        app.values["ratio"].set("9:16")
        app.values["side"].set("72")
        out = tmp_path / "desktop.mp4"
        app.export(out)
        wait_until_idle()
        assert out.exists() and app.rows[0]["latest"] == str(out), app.status.get()
        media = probe(out)
        assert (media.width, media.height) == (72, 128)
        assert media.duration == pytest.approx(2, abs=0.04)
        app.sessions.selection_set("0")
        app.restore()
        assert app.timeline.clips[0]["start"] == 0
    finally:
        app.close()
