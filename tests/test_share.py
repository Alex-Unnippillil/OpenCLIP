import json
import os
import time
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from game_clip_master.controls import Controls
from game_clip_master.editor import package, save
from game_clip_master.media import probe, run


def project(source):
    return dict(
        project="test",
        aspect_ratio="16:9",
        short_side=720,
        encode_on="cpu",
        output_fps=24,
        title="Final play",
        description="A late save ⚡",
        clips=[
            dict(
                source=str(source),
                start=1,
                end=2,
                captions=[
                    dict(start=0, end=0.5, text="hidden"),
                    dict(start=1.25, end=1.8, text="Saved"),
                ],
            )
        ],
    )


def test_share_only_reviewed_metadata_and_visible_captions(sample, tmp_path):
    source = tmp_path / "personal.mov"
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(sample()),
            "-c",
            "copy",
            "-metadata",
            "artist=private author",
            "-metadata",
            "comment=private notes",
            "-metadata:s:v:0",
            "handler_name=private device",
            str(source),
        ]
    )
    before = sha256(source.read_bytes()).digest()
    edl = tmp_path / "plan.json"
    save(edl, project(source))
    folder = tmp_path / "post"
    cover = Image.new("RGB", (640, 360), "teal")
    assert package.export_package(edl, folder, cover) == "test"
    assert {f.name for f in folder.iterdir()} == {
        "Post.txt",
        "Captions.srt",
        "Thumbnail.png",
        "Highlight.mp4",
    }
    assert (folder / "Post.txt").read_text("utf-8") == "Final play\n\nA late save ⚡\n"
    subtitles = (folder / "Captions.srt").read_text("utf-8")
    assert "00:00:00,250" in subtitles and "Saved" in subtitles and "hidden" not in subtitles
    with Image.open(folder / "Thumbnail.png") as image:
        assert image.tobytes() == cover.tobytes()
    out = folder / "Highlight.mp4"
    media = probe(out)
    assert (media.audio, media.duration, media.frames) == (True, 1, 24)
    details = run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(out)]
    )
    assert not any(
        value in details
        for value in ("private author", "private notes", "private device", source.name)
    )
    tags = json.loads(details)["format"]["tags"]
    assert tags["title"] == "Final play" and tags["description"] == "A late save ⚡"
    with pytest.raises(ValueError):
        package.export_package(edl, folder, cover)
    assert before == sha256(source.read_bytes()).digest()


def test_package_cleans_staging_after_failure_or_stop(tmp_path, monkeypatch):
    plan = tmp_path / "test.json"
    save(plan, project("recording.mp4"))
    dest = tmp_path / "result"
    cover = Image.new("RGB", (20, 20), "blue")
    controls = Controls()

    def fail(edit, out, **kwargs):
        out.write_bytes(b"partial")
        raise RuntimeError("encoding failed")

    monkeypatch.setattr(package, "render", fail)
    with pytest.raises(RuntimeError, match="encoding failed"):
        package.export_package(plan, dest, cover, controls=controls)
    assert list(tmp_path.iterdir()) == [plan]

    def cancel(edit, out, **kwargs):
        controls.stop.set()

    monkeypatch.setattr(package, "render", cancel)
    with pytest.raises(InterruptedError):
        package.export_package(plan, dest, cover, controls=controls)
    assert list(tmp_path.iterdir()) == [plan]


def test_finish_exports_to_new_folder_and_respects_caption_opt_out(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFileDialog

    from game_clip_master.ui.finishing import FinishDialog
    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    w = Window(tmp_path)
    lib = w.library
    plan = tmp_path / "edit.json"
    save(plan, project(sample()) | dict(title="", description="", include_captions=False))

    def wait(condition):
        deadline = time.monotonic() + 45
        while not condition():
            app.processEvents()
            time.sleep(0.015)
            assert time.monotonic() < deadline, w.status.text()

    def choose(dialog):
        dialog.show()
        wait(lambda: not dialog.timer.isActive())
        assert dialog.bundle.isEnabled(), dialog.note.text()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: "")
        dialog.bundle.click()
        assert not dialog.package and not dialog.result()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
        dialog.bundle.click()
        return dialog.result()

    monkeypatch.setattr(FinishDialog, "exec", choose)
    try:
        w.show()
        assert lib.load(plan)
        wait(lambda: not lib.pending)
        lib.finish_edit()
        wait(lambda: w.task is None and not lib.pending)
        assert w.play_export.isVisible(), w.status.text()
        out = Path(lib.last_export)
        assert out.parent.parent == tmp_path and out.name == "Highlight.mp4"
        assert {f.name for f in out.parent.iterdir()} == {"Thumbnail.png", "Highlight.mp4"}
        assert "mov_text" not in run(["ffprobe", "-v", "error", "-show_streams", str(out)])
    finally:
        w.close()
        app.processEvents()
