import json
import os
from hashlib import sha256

import pytest

from game_clip_master import cli
from game_clip_master.editor import load, save, validate
from game_clip_master.editor.captions import (
    at,
    from_markers,
    replace_line,
    sequence,
    write_subtitles,
)
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline
from game_clip_master.media import probe, run


def project(source="game.mp4"):
    return dict(
        project="captions",
        aspect_ratio="9:16",
        output_fps=24,
        clips=[
            dict(source=str(source), start=1, end=2.5, label="Last round", moment=2),
            dict(source=str(source), start=0, end=1, label="Victory"),
        ],
    )


def test_remap_split_trim_history_and_reopen(tmp_path):
    edit = tmp_path / "round.json"
    save(edit, project())
    tl = Timeline(edit)
    clips = from_markers(tl.clips)
    assert from_markers(clips) == clips
    tl.set_captions(0, clips)
    assert at(tl.clips[0], 1) == "Last round" and not at(tl.clips[0], 2.5)
    tl.split(0, 1.75, 24)
    assert [c.end for c in sequence(tl.clips)] == [0.75, 1.5, 2.5]
    tl.trim(0, 1.25, 1.5)
    tl.move(2, -2)
    assert [(c.start, c.end, c.text) for c in sequence(tl.clips)] == [
        (0, 1, "Victory"),
        (1, 1.25, "Last round"),
        (1.25, 2, "Last round"),
    ]
    tl.remove(1)
    tl.restore(1)
    tl.trim(1, 1, 1.75)
    assert list(sequence(tl.clips))[1].end == 1.75
    out = tmp_path / "edited.json"
    tl.write(out, "9:16", 30)
    assert list(sequence(Timeline(out).clips)) == list(sequence(tl.clips))
    assert not list(sequence(load(edit)["clips"]))


def test_plain_utf8_subtitles_no_tags_or_clobber(tmp_path):
    edl = project()
    edl["clips"][0]["label"] = "Goal {\\b1} <tag> 🏆\nNext"
    edl["clips"] = from_markers(edl["clips"])
    plan = tmp_path / "edit.json"
    save(plan, edl)
    for ext in ("ass", "srt"):
        path = tmp_path / f"test.{ext}"
        assert cli.main(["subtitles", str(plan), str(path)]) == 0
        payload = path.read_text(encoding="utf8")
        assert (
            "🏆 Next" in payload
            and "Victory" in payload
            and "\\b1" not in payload
            and "<tag>" not in payload
        )
        assert (
            "00:00:01,500 --> 00:00:02,500" in payload
            if ext == "srt"
            else "0:00:01.50,0:00:02.50" in payload
        )
        with pytest.raises(FileExistsError):
            write_subtitles(edl["clips"], path)
    with pytest.raises(ValueError):
        write_subtitles(project()["clips"], tmp_path / "empty.srt")
    with pytest.raises(ValueError):
        write_subtitles(edl["clips"], tmp_path / "output.cmd")


@pytest.mark.parametrize(
    "line",
    [
        dict(start=0.3, end=0.4, text="\x00oops"),
        dict(start=0.3, end=float("nan"), text="Nonfinite"),
        dict(start=1, end=0.4, text="Backwards"),
        dict(start=1, end=3, text=" "),
        dict(start=0.1, end=2, text="Overlap"),
    ],
)
def test_validation(line):
    data = project()
    data["clips"][1]["captions"] = [dict(start=0, end=0.25, text="Okay"), line]
    with pytest.raises(ValueError):
        validate(data)


@pytest.mark.parametrize("audio,include", [(True, True), (False, True), (True, False)])
def test_read_mp4_subtitle_track(sample, tmp_path, audio, include):
    source = sample(audio=audio)
    before = sha256(source.read_bytes()).digest()
    plan = project(source)
    plan["include_captions"] = include
    plan["clips"] = from_markers(plan["clips"])
    plan["clips"][0] = replace_line(
        plan["clips"][0], 0, dict(start=1.25, end=2.25, text="Nice play")
    )
    edl = tmp_path / "edit.json"
    save(edl, plan)
    output = tmp_path / "play.mp4"
    render(edl, output, 72)
    media = probe(output)
    assert media.audio == audio and media.duration == pytest.approx(2.5, abs=0.06)
    streams = json.loads(
        run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output)])
    )["streams"]
    assert any(s["codec_name"] == "mov_text" for s in streams) == include
    if include:
        decoded = run(
            ["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:s:0", "-f", "srt", "-"]
        )
        assert "00:00:00,250 --> 00:00:01,250" in decoded and "Nice play" in decoded
        assert "00:00:01,500 --> 00:00:02,500" in decoded and "Victory" in decoded
    assert sha256(source.read_bytes()).digest() == before


def test_editor_review_jump_remove_and_undo(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.captions import Captions, EditLine
    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    edl = tmp_path / "demo.json"
    save(edl, project(sample()))
    editor = window.library
    try:
        window.resize(984, 630)
        window.show()
        assert editor.load(edl)
        QTest.qWait(100)
        dialog = Captions(editor)
        dialog.show()
        dialog.labels.click()
        assert len(dialog.cues) == 2
        dialog.lines.setCurrentRow(1)
        dialog.remove.click()
        assert len(dialog.cues) == 1
        dialog.reject()
        assert not list(sequence(editor.timeline.clips))

        dialog = Captions(editor)

        def complete(line):
            line.value.setText("Watch the corner")
            line.fields[0].setValue(0.25)
            line.fields[1].setValue(0.75)
            line.save()
            return line.result()

        monkeypatch.setattr(EditLine, "exec", complete)
        dialog.add.click()
        dialog.labels.click()
        dialog.lines.setCurrentRow(0)
        dialog.seek.click()
        assert editor.transport.scrub.value() == 1250
        assert editor.transport.subtitle.text() == "Watch the corner"
        assert len(editor.sequence.cues) == 2
        editor.transport.scrub.setValue(2100)
        assert editor.transport.subtitle.isHidden()
        editor.flush_draft()
        assert list(sequence(load(editor.draft)["clips"])) == editor.sequence.cues
        editor.undo()
        assert not editor.sequence.cues
        editor.undo(True)
        assert len(editor.sequence.cues) == 2
        assert window.views["Editor"].horizontalScrollBar().maximum() == 0
    finally:
        window.close()
        app.processEvents()
