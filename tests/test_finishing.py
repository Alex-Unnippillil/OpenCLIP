import os
import subprocess
import time
from hashlib import sha256
from threading import Event

import numpy as np
import pytest
from PIL import Image

from game_clip_master.editor import finishing, load, save
from game_clip_master.editor.render import render, transitions
from game_clip_master.editor.timeline import Timeline
from game_clip_master.media import probe, run


def project(path):
    return dict(
        project="test",
        aspect_ratio="16:9",
        output_fps=30,
        clips=[
            dict(source=str(path), start=0, end=1, label="Opening", moment=0.5),
            dict(
                source=str(path),
                start=1,
                end=2,
                label="Last play",
                moment=1.7,
                captions=[
                    dict(start=0.1, end=0.6, text="outside trim"),
                    dict(start=1.1, end=1.8, text="Nice shot"),
                ],
            ),
            dict(source=str(path), start=2, end=3, label="End"),
        ],
    )


def test_review_transitions_keep_duration_captions_and_undo(tmp_path, sample):
    source = sample()
    original = sha256(source.read_bytes()).digest()
    path = tmp_path / "timeline.json"
    data = project(source)
    save(path, data)
    timeline = Timeline(path)
    timeline.finish_edit(1, ["cut", "dip", "blur"], "Highlight", "A final shot")
    assert timeline.clips[1]["transition"] == "dip"
    assert timeline.restore(2) == 1
    assert timeline.plan == data
    assert timeline.restore(1, redo=True) == 2
    assert timeline.plan["title"] == "Highlight"
    edit = tmp_path / "finished.json"
    timeline.write(edit, "16:9", 30)
    timeline.split(1, 1.5, 30)
    assert timeline.clips[1]["transition"] == "dip" and "transition" not in timeline.clips[2]
    out = tmp_path / "video.mp4"
    render(edit, out, 72, device="cpu")
    media = probe(out)
    assert media.audio and media.frames == 90 and media.duration == pytest.approx(3, abs=0.02)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(out),
            "-map",
            "0:v",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ]
    )
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 72, 128)
    assert frames[25].mean() > 20 and frames[29].mean() < 5 and frames[30].mean() < 5
    assert frames[35].mean() > 20 and frames[60].std() < frames[67].std()
    srt = run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-"])
    assert "Nice shot" in srt and "00:00:01,100" in srt and "outside trim" not in srt
    assert sha256(source.read_bytes()).digest() == original
    assert transitions(timeline.clips, [1, 1, 1, 1], 1, 30) == ""
    with pytest.raises(ValueError):
        timeline.finish_edit(0, ["cut", "color=red", "cut", "cut"], "a", "b")


def test_frame_selection_respects_trims_and_local_model_boundaries(sample, tmp_path, monkeypatch):
    pytest.importorskip("cv2")
    source = sample("private.mp4")
    clips = project(source)["clips"]
    stop = Event()
    options = finishing.candidates(clips, "Funny", "9:16", "fit", 1, 1.4, stop)
    assert len(options) == 4 and (options[0].cut, options[0].time) == (1, 1.4)
    assert all(clips[x.cut]["start"] <= x.time < clips[x.cut]["end"] for x in options)
    with pytest.raises(InterruptedError):
        stop.set()
        finishing.candidates(clips, "Auto", "16:9", "crop", 0, 0, stop)
    cover = finishing.thumbnail(options[0], "W" * 42, "mint")
    assert cover.size == (720, 1280)
    dest = tmp_path / "thumbnail.jpg"
    finishing.save_thumbnail(dest, cover)
    with Image.open(dest) as image:
        assert image.format == "JPEG" and image.size == cover.size
    with pytest.raises(FileExistsError):
        finishing.save_thumbnail(dest, cover)
    with pytest.raises(ValueError):
        finishing.save_thumbnail(source, cover)

    def answer(messages, schema, model, gguf, tokens, gpu):
        assert "private" not in str(messages) and "outside trim" not in str(messages)
        assert "Nice shot" in messages[1]["content"]
        assert len(messages[1]["images"]) == 4 and "into_3" in schema["required"]
        return {
            "title": "Highlight",
            "description": "A shot",
            "cover": "2",
            "headline": "Long title " * 8,
            "into_2": "teal",
            "into_3": "cut",
        }

    monkeypatch.setattr(finishing, "complete", answer)
    draft = finishing.suggest(clips, options, model="local", frames=True, transcript=True)
    assert draft["cover"] == 1 and draft["transitions"] == ["cut", "teal", "cut"]
    assert draft["headline"] == "Highlight"
    monkeypatch.setattr(
        finishing, "complete", lambda *args: answer(*args) | {"into_3": "movie=unexpected"}
    )
    with pytest.raises(ValueError, match="into_3"):
        finishing.suggest(clips, options, model="local", frames=True, transcript=True)


def test_finish_dialog_edits_only_on_apply(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.finishing import FinishDialog
    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    w = Window(tmp_path)
    lib = w.library
    path = tmp_path / "edit.json"
    save(path, project(sample()))

    def wait(condition):
        deadline = time.monotonic() + 35
        while not condition():
            app.processEvents()
            time.sleep(0.015)
            assert time.monotonic() < deadline

    try:
        w.show()
        assert lib.load(path)
        wait(lambda: not lib.pending)
        d = FinishDialog(lib)
        d.show()
        wait(lambda: not d.timer.isActive())
        assert len(d.buttons) == 4 and d.save_image.isEnabled(), d.note.text()
        d.buttons[2].click()
        assert d.selected == 2 and not d.canvas.pixmap().isNull()
        d.effect.setCurrentIndex(d.effect.findData("teal"))
        d.all_effects()
        assert d.joins == ["cut", "teal", "teal"]
        assert "transition" not in lib.timeline.clips[1]
        d.title.setText("Edited")
        d.apply.click()
        assert (
            lib.timeline.plan["title"] == "Edited" and lib.timeline.clips[2]["transition"] == "teal"
        )
        lib.undo()
        assert "title" not in lib.timeline.plan and load(path) == lib.timeline.plan
        wait(lambda: not lib.pending)
    finally:
        w.close()
        app.processEvents()
