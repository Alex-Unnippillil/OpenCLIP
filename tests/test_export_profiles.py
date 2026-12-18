import os
from hashlib import sha256

import pytest

from game_clip_master.editor import load, save, validate
from game_clip_master.editor.encoding import CODECS, select_encoder
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import preview
from game_clip_master.media import probe, run


def project(source):
    return {
        "project": "profiles",
        "output_fps": 24,
        "aspect_ratio": "9:16",
        "portrait_fit": "fit",
        "clips": [{"source": str(source), "start": i, "end": i + 0.5} for i in (1, 0)],
    }


@pytest.mark.parametrize("codec", CODECS)
def test_same_codec_software_export(sample, tmp_path, codec):
    listing = run(["ffmpeg", "-hide_banner", "-encoders"])
    if codec == "hevc" and "libx265" not in listing:
        pytest.skip("No software HEVC encoder")
    if codec == "av1" and "libaom-av1" not in listing and "libsvtav1" not in listing:
        pytest.skip("No software AV1 encoder")
    source = sample()
    before = sha256(source.read_bytes()).digest()
    edl = tmp_path / "source.json"
    plan = project(source) | {"video_codec": codec, "encode_on": "cpu"}
    save(edl, plan)
    output = tmp_path / "vertical.mp4"
    selected = []
    render(edl, output, 180, on_encoder=selected.append)
    media = probe(output)
    assert media.codec == codec and media.audio and selected[0].startswith("lib")
    assert (media.width, media.height) == (180, 320)
    assert media.duration == pytest.approx(1, abs=0.05)
    assert run(["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"]) == ""
    assert sha256(source.read_bytes()).digest() == before
    if codec == "h264":
        cut = plan["clips"][0]
        assert preview(cut, ratio="9:16", portrait="fit") != preview(cut, ratio="9:16")


def test_gpu_policy_checks_exact_dimensions_and_never_changes_codec(monkeypatch):
    calls = []

    def encode(args, timeout):
        calls.append(args[args.index("-c:v") + 1])
        assert "color=size=2160x3840:rate=60" in args
        if calls[-1].endswith("_nvenc"):
            raise RuntimeError("Driver missing")

    monkeypatch.setattr("game_clip_master.editor.encoding.run", encode)
    assert select_encoder("hevc", "auto", (2160, 3840), 60).name == "libx265"
    assert calls == ["hevc_nvenc", "libx265"]
    with pytest.raises(RuntimeError, match="Driver missing"):
        select_encoder("av1", "nvenc", (2160, 3840), 60)
    assert calls[-1] == "av1_nvenc"
    monkeypatch.setattr("game_clip_master.editor.encoding.run", lambda *args: None)
    assert select_encoder("av1", "auto", (2160, 3840), 60).name == "av1_nvenc"


def test_only_known_export_options():
    for key in ("video_codec", "encode_on", "portrait_fit"):
        with pytest.raises(ValueError):
            validate(project("test.mp4") | {key: "something else"})


def test_edit_output_in_desktop(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    from game_clip_master.ui.main import Window
    from game_clip_master.ui.output import OutputSettings

    def choose(dialog):
        assert dialog.portrait.isEnabled()
        dialog.codec.setCurrentIndex(dialog.codec.findData("hevc"))
        dialog.device.setCurrentIndex(dialog.device.findData("nvenc"))
        dialog.ratio.setCurrentText("16:9")
        assert "1920" in dialog.summary.text() and not dialog.portrait.isEnabled()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(OutputSettings, "exec", choose)
    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    lib = window.library
    edl = tmp_path / "example.json"
    save(edl, project(sample()))
    try:
        window.show()
        assert lib.load(edl)
        lib.output_settings()
        lib.flush_draft()
        saved = load(lib.draft)
        assert saved["aspect_ratio"] == "16:9" and saved["encode_on"] == "nvenc"
        assert saved["video_codec"] == "hevc" and saved["portrait_fit"] == "fit"
        assert lib.load(lib.draft)
        assert "H.265" in lib.format_button.text()
        for size in ((984, 630), (1240, 800)):
            window.resize(*size)
            QTest.qWait(100)
            assert window.views["Editor"].horizontalScrollBar().maximum() == 0
    finally:
        window.close()
        app.processEvents()


@pytest.mark.parametrize("fps", [24, 25, 30, 50, 60, 120])
def test_fractional_cuts_round_the_sequence_clock(fps):
    from game_clip_master.editor.render import frame_counts

    clips = [dict(start=0.73, end=1.081)] * 20
    counts = list(frame_counts(clips, fps))
    assert all(abs(sum(counts[:n]) - fps * n * 0.351) <= 0.500001 for n in range(1, 21))
    if fps == 30:
        assert sum(counts) == 211
    with pytest.raises(ValueError, match="one output frame"):
        list(frame_counts([dict(start=0, end=0.002)], fps))


def test_render_exact_frame_count_and_rate_across_fractional_cuts(tmp_path, sample):
    import json

    source = sample()
    plan = project(source)
    plan["aspect_ratio"] = "16:9"
    plan["output_fps"] = 30
    plan["clips"] = [
        dict(
            source=str(source),
            start=0.201,
            end=0.552,
            captions=[dict(start=0.225, end=0.432, text=f"Goal {i}")],
        )
        for i in range(6)
    ]
    path = tmp_path / "clock.json"
    save(path, plan)
    output = tmp_path / "reel.mp4"
    render(path, output, 72, device="cpu")
    media = probe(output)
    assert media.frames == 63 and media.duration == pytest.approx(2.1, abs=0.002)
    timings = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,avg_frame_rate,duration",
                "-of",
                "json",
                str(output),
            ]
        )
    )
    streams = {item["codec_type"]: item for item in timings["streams"]}
    assert streams["video"]["avg_frame_rate"] == "30/1"
    assert float(streams["audio"]["duration"]) == pytest.approx(2.1, abs=0.035)
    subs = run(["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:s:0", "-f", "srt", "-"])
    assert "00:00:01,779 --> 00:00:01,986" in subs and "Goal 5" in subs
