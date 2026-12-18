import json
import os
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from game_clip_master import cli
from game_clip_master.controls import Controls
from game_clip_master.editor import load, save, speech
from game_clip_master.editor.captions import match_reel, sequence


class Fake:
    def transcribe(self, samples, **kwargs):
        assert samples.dtype == np.float32 and samples.size <= 28 * 16000
        assert kwargs["vad_filter"] and kwargs["word_timestamps"]
        return [
            NS(
                words=[
                    NS(word=" Blue", start=0.2, end=0.5),
                    NS(word=" team!", start=0.5, end=0.9),
                    NS(word=" Win.", start=1, end=1.7),
                ]
            )
        ], None


def project(source):
    return dict(
        project="reel",
        aspect_ratio="16:9",
        output_fps=24,
        clips=[
            dict(source=str(source), start=1, end=2.5),
            dict(
                source=str(source),
                start=0,
                end=0.9,
                captions=[dict(start=0.25, end=0.75, text="Manual")],
            ),
        ],
    )


def test_verified_model_rejects_missing_and_changed_files(tmp_path):
    assert not speech.available(tmp_path)
    with pytest.raises(ValueError, match="Missing"):
        speech.verified_files(tmp_path)
    folder = speech.folder(tmp_path)
    folder.mkdir(parents=True)
    (folder / "config.json").write_bytes(bytes(speech.FILES["config.json"][0]))
    with pytest.raises(ValueError, match="fingerprint"):
        speech.verified_files(tmp_path)


def test_offline_transcript_to_new_edit(sample, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(speech, "load_model", lambda home: Fake())
    media = sample()
    original = project(media.name)
    edl = tmp_path / "old.json"
    dest = tmp_path / "new.json"
    save(edl, original)
    assert cli.main(["transcribe", str(edl), str(dest), "--home", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["added"] == 2
    assert load(edl) == original
    result = load(dest)
    assert result["clips"][1]["captions"] == original["clips"][1]["captions"]
    assert result["clips"][0]["source"] == str(media.resolve())
    assert result["clips"][0]["captions"] == [
        dict(start=1.2, end=1.9, text="Blue team!"),
        dict(start=2, end=2.5, text="Win."),
    ]
    assert cli.main(["transcribe", str(edl), str(dest)]) == 1
    with pytest.raises(ValueError, match="No empty"):
        speech.transcribe(result["clips"], tmp_path)
    clips, n = speech.transcribe(result["clips"], tmp_path, selected=1)
    assert n == 1 and clips[0] == result["clips"][0]
    assert clips[1]["captions"][0]["text"] == "Blue team!"
    assert result == load(dest)


def test_silent_and_cancelled_jobs_preserve_text(tmp_path, sample, monkeypatch):
    clips = project(sample(audio=False))["clips"]
    with pytest.raises(ValueError, match="no audio"):
        speech.transcribe(clips, tmp_path)
    clips = project(sample("sound.mp4"))["clips"]
    before = json.dumps(clips)
    monkeypatch.setattr(
        speech, "load_model", lambda home: NS(transcribe=lambda *a, **kw: ([], None))
    )
    with pytest.raises(ValueError, match="No speech"):
        speech.transcribe(clips, tmp_path, selected=1)
    controls = Controls(lambda *_: controls.stop.set())
    monkeypatch.setattr(speech, "load_model", lambda home: Fake())
    with pytest.raises(InterruptedError):
        speech.transcribe(clips, tmp_path, controls, selected=1)
    assert before == json.dumps(clips)


def test_chunk_boundary_only_keeps_one_copy(monkeypatch):
    intervals = []

    def audio(path, start, duration):
        intervals.append((start, duration))
        return np.ones(10)

    def words(*args, **kwargs):
        t = 26 if len(intervals) == 1 else 1
        return [NS(words=[NS(start=t - 0.1, end=t + 0.5, word="Victory")])], None

    monkeypatch.setattr(speech, "samples", audio)
    found = list(speech.recognize(NS(transcribe=words), dict(start=10, end=48), None, None, 0, 38))
    assert intervals == [(10, 27), (35, 13)]
    assert found == [(35.9, 36.5, "Victory")]


def test_match_reel_merges_only_within_a_cut_and_respects_trim():
    cut = dict(
        source="a.mp4",
        start=1,
        end=21,
        score=0.88,
        captions=[
            dict(start=0, end=1, text="Hidden victory"),
            dict(start=1.5, end=2, text="Victory"),
            dict(start=3.5, end=4, text="More victory"),
            dict(start=10, end=11, text="irrelevant"),
            dict(start=20, end=25, text="Another VICTORY"),
        ],
    )
    assert match_reel([cut], "", 30) == []
    assert match_reel([cut], "missing", 30) == []
    result = match_reel([cut, cut], "vIcToRy", 30)
    assert [(x["start"], x["end"]) for x in result] == [(1, 5), (19, 21)] * 2
    assert len(result[0]["captions"]) == 2
    assert len(list(sequence(result))) == 6
    assert "score" in cut and all("score" not in c for c in result)


def test_speech_review_search_and_cut(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    from game_clip_master.ui.captions import Captions
    from game_clip_master.ui.main import Window
    from game_clip_master.ui.speech import SpeechDialog

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    path = tmp_path / "edit.json"
    save(path, project(sample()))
    editor = window.library
    monkeypatch.setattr(speech, "available", lambda home: True)
    monkeypatch.setattr(speech, "load_model", lambda home: Fake())
    try:
        window.show()
        assert editor.load(path)
        original = editor.timeline.clips.copy()
        dialog = Captions(editor)
        dialog.show()
        child = SpeechDialog(dialog)
        child.show()
        child.start_button.click()
        child.cancel.click()
        deadline = time.monotonic() + 25
        while child.task is not None:
            app.processEvents()
            time.sleep(0.02)
            assert time.monotonic() < deadline
        assert child.result() == QDialog.DialogCode.Rejected
        assert editor.timeline.clips == original
        child = SpeechDialog(dialog)
        child.show()
        child.start_button.click()
        while child.task is not None:
            app.processEvents()
            time.sleep(0.02)
            assert time.monotonic() < deadline
        assert child.result() == QDialog.DialogCode.Accepted, child.note.text()
        dialog.clips = child.clips
        dialog.rebuild()
        dialog.search.setText("unknown")
        assert not dialog.reel.isEnabled()
        dialog.search.setText("blue")
        assert len(dialog.cues) == 1
        assert dialog.reel.isEnabled()
        dialog.reel.click()
        QTest.qWait(60)
        assert len(editor.timeline.clips) == 1 and editor.current()["label"] == "Caption match 1"
        editor.undo()
        assert editor.timeline.clips == child.clips
        editor.undo()
        assert editor.timeline.clips == original
    finally:
        window.close()
        app.processEvents()
