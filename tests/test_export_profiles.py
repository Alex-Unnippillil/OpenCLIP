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
    select_encoder.cache_clear()

    def encode(args, timeout):
        calls.append(args[args.index("-c:v") + 1])
        assert "color=size=2160x3840:rate=60" in args
        if calls[-1].endswith(("_nvenc", "_qsv", "_amf")):
            raise RuntimeError("Driver missing")

    monkeypatch.setattr("game_clip_master.editor.encoding.run", encode)
    assert select_encoder("hevc", "auto", (2160, 3840), 60).name == "libx265"
    assert calls == ["hevc_nvenc", "hevc_qsv", "hevc_amf", "libx265"]
    with pytest.raises(RuntimeError, match="Driver missing"):
        select_encoder("av1", "nvenc", (2160, 3840), 60)
    assert calls[-1] == "av1_nvenc"
    monkeypatch.setattr("game_clip_master.editor.encoding.run", lambda *args: None)
    assert select_encoder("av1", "auto", (2160, 3840), 60).name == "av1_nvenc"
    for target in ("qsv", "amf"):
        assert select_encoder("h264", target, (1920, 1080), 60).name == "h264_" + target
    select_encoder.cache_clear()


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


def test_inside_a_frame_does_not_use_the_next_picture_or_lose_the_last(tmp_path):
    from io import BytesIO

    from PIL import Image

    source = tmp_path / "red then blue.mp4"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=128x72:r=10:d=0.1[r];color=blue:s=128x72:r=10:d=0.1[b];[r][b]concat=n=2:v=1:a=0",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo:d=0.2",
            "-r",
            "10",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(source),
        ]
    )
    original = source.read_bytes()
    clips = [
        dict(source=str(source), start=start, end=end) for start, end in [(0.02, 0.06), (0.12, 0.2)]
    ]

    def color(clip):
        with Image.open(BytesIO(preview(clip))) as image:
            r, _, b = image.convert("RGB").getpixel((160, 90))
            return "red" if r > 200 and b < 30 else "blue" if b > 200 and r < 30 else "other"

    assert [color(c) for c in clips] == ["red", "blue"]
    for i, cuts in enumerate([clips[-1:], clips]):
        path = tmp_path / f"trim{i}.json"
        video = path.with_suffix(".mp4")
        save(path, dict(project="clock", clips=cuts, output_fps=30, aspect_ratio="16:9"))
        render(path, video, 72, device="cpu")
        result = probe(video)
        assert result.audio and result.frames == (2 if i == 0 else 4)
        assert color(dict(source=str(video), start=0)) == ("blue" if i == 0 else "red")
        assert color(dict(source=str(video), start=result.duration - 0.01)) == "blue"
    assert source.read_bytes() == original


def test_separate_readers_keep_audio_and_direct_subtitles(sample, tmp_path, monkeypatch):
    import numpy as np

    from game_clip_master.processes import run_tool

    monkeypatch.setattr("game_clip_master.editor.render.separate_audio_input", lambda: True)
    source = sample()
    clip = dict(
        source=str(source),
        start=1.4,
        end=2.4,
        captions=[dict(start=1.6, end=2.2, text="Final round")],
    )
    path, output = tmp_path / "direct.json", tmp_path / "direct.mp4"
    save(path, dict(project="direct", clips=[clip], output_fps=30, aspect_ratio="16:9"))
    render(path, output, 72, device="cpu")
    assert probe(output).frames == 30
    subs = run(["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:s", "-f", "srt", "-"])
    assert "00:00:00,200 --> 00:00:00,800" in subs and "Final round" in subs
    pcm = run_tool(
        ["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:a", "-ac", "1", "-f", "f32le", "-"],
        check=True,
        capture_output=True,
        timeout=15,
    )
    samples = np.frombuffer(pcm.stdout, dtype="<f4")
    assert len(samples) >= 47000 and np.std(samples[6000:42000]) > 0.01


@pytest.mark.parametrize("suffix", [".ts", ".mkv"])
def test_nonzero_timestamps_and_long_gop(sample, tmp_path, suffix):
    video = tmp_path / ("recording" + suffix)
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(sample()),
            "-c",
            "copy",
            "-output_ts_offset",
            "5",
            str(video),
        ]
    )
    assert probe(video).duration == pytest.approx(3, abs=0.15)
    clip = dict(source=str(video), start=1.4, end=2.4)
    assert preview(clip)
    path = tmp_path / "offset.json"
    save(path, dict(project="offset", clips=[clip], output_fps=30, aspect_ratio="16:9"))
    output = tmp_path / "export.mp4"
    render(path, output, 72, device="cpu")
    media = probe(output)
    assert media.frames == 30 and media.audio and media.duration == pytest.approx(1)


def test_replay_remux_preserves_video_and_both_audio_tracks(tmp_path, sample):
    from game_clip_master.controls import Controls
    from game_clip_master.editor.render import remux

    source = sample()
    recording = tmp_path / "2 tracks.mkv"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(source),
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:duration=3",
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-map",
            "1:a",
            "-c",
            "copy",
            "-c:a:1",
            "aac",
            str(recording),
        ]
    )
    before = sha256(recording.read_bytes()).digest()
    output = tmp_path / "instant.mp4"
    remux(recording, output)
    assert probe(output).audio_count == 2

    def checksum(path):
        report = run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:v",
                "-map",
                "0:a",
                "-c",
                "copy",
                "-f",
                "streamhash",
                "-",
            ]
        )

        # FFmpeg 9 also prints container time bases in comment headers.
        # MKV and MP4 have different timescales even for identical packets.
        rows = [line for line in report.splitlines() if line and not line.startswith("#")]
        assert len(rows) == 3
        return rows

    assert checksum(output) == checksum(recording)
    with pytest.raises(ValueError, match="new"):
        remux(recording, output)
    cancelled = tmp_path / "cancelled.mp4"
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError):
        remux(recording, cancelled, controls)
    assert not cancelled.exists() and sha256(recording.read_bytes()).digest() == before


def test_one_pass_export_and_gpu_decode_retry(tmp_path, monkeypatch):
    import importlib

    from game_clip_master.editor.encoding import Encoder

    module = importlib.import_module("game_clip_master.editor.render")
    source = tmp_path / "wide.mp4"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=160x90:r=24:d=2",
            "-c:v",
            "libx264",
            str(source),
        ]
    )
    path = tmp_path / "source.json"
    save(
        path,
        project(source)
        | {"aspect_ratio": "16:9", "clips": [dict(source=str(source), start=0.2, end=1.2)]},
    )
    original = module.encode
    calls = []

    def check(args, *rest):
        calls.append(args)
        assert args[-1].endswith(".mp4")
        if "-hwaccel" in args:
            assert "scale_cuda=" in args[args.index("-vf") + 1]
            raise RuntimeError("Missing CUDA decoder")
        original([a if a != "h264_nvenc" else "libx264" for a in args], *rest)

    monkeypatch.setattr(module, "encode", check)
    monkeypatch.setattr(module, "select_encoder", lambda *args: Encoder("h264_nvenc", ()))
    render(path, tmp_path / "direct.mp4", 90)
    assert len(calls) == 2 and "-hwaccel" not in calls[1]
    calls.clear()
    render(path, tmp_path / "effect.mp4", 90, "Funny")
    assert len(calls) == 1
    calls.clear()

    def full_disk(args, *rest):
        calls.append(args)
        raise RuntimeError("[h264_nvenc] No space left on device")

    monkeypatch.setattr(module, "encode", full_disk)
    with pytest.raises(RuntimeError, match="No space left"):
        render(path, tmp_path / "full.mp4", 90)
    assert len(calls) == 1 and "-hwaccel" in calls[0]
    assert not (tmp_path / "full.mp4").exists()


def test_profile_probe_uses_requested_size_and_expires(monkeypatch, tmp_path):
    import tempfile
    from threading import Event

    from game_clip_master.editor.encoding import check_profile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    stop = Event()
    result = check_profile("h264", "cpu", (90, 160), 60, stop)
    assert not result.hardware and result.name == "libx264" and not list(tmp_path.iterdir())
    stop.set()
    with pytest.raises(InterruptedError):
        check_profile("h264", "auto", (160, 90), 30, stop)
    assert not list(tmp_path.iterdir())


def test_auto_restarts_whole_montage_and_reports_final_encoder(tmp_path, sample, monkeypatch):
    import importlib

    from game_clip_master.controls import Controls
    from game_clip_master.editor.encoding import Encoder

    module = importlib.import_module("game_clip_master.editor.render")
    source = sample()
    before = sha256(source.read_bytes()).digest()
    plan = tmp_path / "timeline.json"
    save(plan, project(source))
    out = tmp_path / "retried.mp4"
    calls, selected = [], []
    real = module.encode

    def select(codec, device, size, fps):
        assert codec == "h264" and size == (90, 160) and fps == 24
        return Encoder("libx264" if device == "cpu" else "h264_nvenc", ())

    def interrupted_gpu(args, *rest):
        codec = args[args.index("-c:v") + 1]
        calls.append(codec)
        if calls == ["h264_nvenc", "h264_nvenc"]:
            raise RuntimeError("[h264_nvenc] device lost")
        real(["libx264" if x == "h264_nvenc" else x for x in args], *rest)

    monkeypatch.setattr(module, "select_encoder", select)
    monkeypatch.setattr(module, "encode", interrupted_gpu)
    controls = Controls()
    assert render(plan, out, 90, controls=controls, on_encoder=selected.append) == "profiles"
    assert calls == ["h264_nvenc", "h264_nvenc", "libx264", "libx264", "copy"]
    assert selected == ["libx264"]
    assert controls.metrics["fallback_from"] == "h264_nvenc"
    media = probe(out)
    assert media.frames == 24 and media.audio and media.codec == "h264"
    assert sha256(source.read_bytes()).digest() == before and not any(
        p.is_dir() for p in tmp_path.iterdir()
    )


@pytest.mark.parametrize(
    ("device", "error", "cancel"),
    [
        ("nvenc", "[h264_nvenc] device lost", False),
        ("auto", "[h264_nvenc] No space left on device", False),
        ("auto", "Bad input data", False),
        ("auto", "[h264_nvenc] device lost", True),
    ],
)
def test_no_cpu_retry_for_explicit_choice_storage_input_or_cancel(
    tmp_path, sample, monkeypatch, device, error, cancel
):
    import importlib

    from game_clip_master.controls import Controls
    from game_clip_master.editor.encoding import Encoder

    module = importlib.import_module("game_clip_master.editor.render")
    controls = Controls()
    plan = tmp_path / "timeline.json"
    save(plan, project(sample()))
    out = tmp_path / "failed.mp4"
    attempts = []

    def select(codec, mode, size, fps):
        attempts.append(mode)
        return Encoder("h264_nvenc", ())

    def fail(*args):
        if cancel:
            controls.stop.set()
        raise RuntimeError(error)

    monkeypatch.setattr(module, "select_encoder", select)
    monkeypatch.setattr(module, "encode", fail)
    with pytest.raises(InterruptedError if cancel else RuntimeError) as exc:
        render(plan, out, 90, controls=controls, device=device)
    if device == "nvenc":
        assert "Auto or CPU" in str(exc.value)
    assert attempts == [device] and not out.exists() and not controls.metrics.get("fallback_from")
