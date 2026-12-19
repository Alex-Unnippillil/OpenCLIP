import json
import os
import time
from copy import deepcopy

import pytest

from game_clip_master.editor import save, wording
from game_clip_master.editor.captions import sequence
from game_clip_master.editor.timeline import Timeline


def project(source):
    return dict(
        project="test",
        aspect_ratio="16:9",
        output_fps=30,
        clips=[
            dict(
                source=str(source),
                start=0.35,
                end=2.15,
                captions=[dict(start=n / 4, end=(n + 1) / 4, text=f"line {n}") for n in range(10)],
            )
        ],
    )


def test_draft_is_bounded_text_only_and_rejects_unknown_lines(monkeypatch):
    calls = []

    def reply(messages, schema, model, gguf, tokens, gpu):
        user = messages[-1]
        assert set(user) == {"role", "content"}
        payload = json.loads(user["content"])
        assert payload == {"subtitles": {"line1": "nice shot", "line2": "good game"}}
        assert schema["required"] == ["line1", "line2"] and schema["additionalProperties"] is False
        calls.append((gguf, gpu))
        return dict(line2="new words", line1="Nice shot!")

    monkeypatch.setattr(wording, "complete", reply)
    lines = ["nice shot", "good game"]
    assert wording.draft(lines, "Punctuate", gguf="local.gguf", gpu=True) == [
        "Nice shot!",
        "good game",
    ]
    assert calls == [("local.gguf", True)]
    assert wording.draft(lines, "Shorten", model="local") == ["nice shot", "new words"]
    for values in [[], lines * 4, [" "], ["a" * 241], ["猫" * 200] * 5]:
        with pytest.raises(ValueError):
            wording.draft(values, "Shorten")
    with pytest.raises(ValueError, match="language"):
        wording.draft(lines, "Translate", language=" ")
    for invalid in (
        ["a"],
        {"other": "test"},
        {"line1": None},
        {"line1": "\x00bad"},
        {"line1": "a" * 241},
    ):
        monkeypatch.setattr(wording, "complete", lambda *a, result=invalid: result)
        with pytest.raises(ValueError):
            wording.draft(["Goal"], "Translate", model="m", language="French")


def test_drafts_change_only_text_across_trims_and_undo(tmp_path):
    original = project(tmp_path / "source.mp4")
    path = tmp_path / "demo.json"
    save(path, original)
    timeline = Timeline(path)
    cues = list(sequence(timeline.clips))
    updated = wording.revise(timeline.clips, [(cues[0], "Début"), (cues[-1], "Fin")])
    expected = deepcopy(original)
    expected["clips"][0]["captions"][1]["text"] = "Début"
    expected["clips"][0]["captions"][8]["text"] = "Fin"
    assert timeline.plan == original
    timeline.set_captions(0, updated)
    assert timeline.plan == expected
    timeline.restore(0)
    assert timeline.plan == original
    timeline.restore(0, redo=True)
    assert timeline.plan == expected
    with pytest.raises(ValueError, match="changed"):
        wording.revise(timeline.clips, [(cues[0], "Stale")])


def test_review_selected_text_and_keep_edits_across_pages(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.captions import Captions
    from game_clip_master.ui.main import Window
    from game_clip_master.ui.wording import WordingDialog

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    editor = window.library
    plan = tmp_path / "edit.json"
    original = project(sample())
    save(plan, original)

    def wait(condition):
        limit = time.monotonic() + 40
        while not condition():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < limit

    def response(messages, *args):
        facts = json.loads(messages[1]["content"])
        assert facts["language"] == "French"
        assert list(facts["subtitles"].values()) == [
            "line 1",
            "line 3",
            "line 4",
            "line 5",
            "line 6",
        ]
        return {k: "Ligne " + v[-1] for k, v in facts["subtitles"].items()}

    def review(dialog):
        dialog.show()
        app.processEvents()
        assert len(dialog.inputs) == 6 and dialog.next.isEnabled()
        dialog.mode.setCurrentText("Translate")
        dialog.language.setText("French")
        dialog.inputs[1][1].setChecked(False)
        dialog.generate.click()
        wait(lambda: not dialog.timer.isActive())
        assert dialog.inputs[0][2].toPlainText() == "Ligne 1", dialog.note.text()
        dialog.inputs[2][1].setChecked(False)
        dialog.next.click()
        assert len(dialog.inputs) == 2
        dialog.inputs[-1][-1].setPlainText("Fin")
        dialog.previous.click()
        assert not dialog.inputs[1][1].isChecked()
        assert dialog.inputs[0][2].toPlainText() == "Ligne 1"
        dialog.apply.click()
        return dialog.result()

    try:
        window.resize(984, 630)
        window.show()
        assert editor.load(plan)
        wait(lambda: not editor.pending)
        cap = Captions(editor)
        cap.show()
        cancel = WordingDialog(cap)
        cancel.inputs[0][-1].setPlainText("Discard")
        cancel.reject()
        assert cap.clips == original["clips"]
        monkeypatch.setattr(wording, "complete", response)
        monkeypatch.setattr(WordingDialog, "exec", review)
        cap.wording.click()
        assert editor.timeline.plan == original
        cap.commit()
        lines = [c["text"] for c in editor.timeline.clips[0]["captions"]]
        assert lines == [
            "line 0",
            "Ligne 1",
            "line 2",
            "line 3",
            "Ligne 4",
            "Ligne 5",
            "Ligne 6",
            "line 7",
            "Fin",
            "line 9",
        ]
        editor.undo()
        assert editor.timeline.plan == original
        wait(lambda: not editor.pending)
    finally:
        window.close()
        app.processEvents()
