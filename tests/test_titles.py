import json
import os

import pytest

from game_clip_master import cinema
from game_clip_master.editor import load, save, validate
from game_clip_master.editor.render import render
from game_clip_master.editor.titles import clean, evidence, generate, outline
from game_clip_master.media import run


def project(source):
    return dict(
        project="demo",
        aspect_ratio="16:9",
        output_fps=24,
        clips=[
            dict(
                source=str(source),
                start=0.5,
                end=2,
                label="Overtime",
                moment=1,
                captions=[
                    dict(start=0, end=0.25, text="private"),
                    dict(start=0.6, end=1, text="winning shot"),
                ],
            )
        ],
    )


def test_evidence_limits_and_local_only(sample, monkeypatch):
    clips = project(sample("private path.mp4"))["clips"]
    assert "speech" not in evidence(clips)
    assert evidence(clips, transcript=True)["speech"] == "winning shot"
    assert not evidence([clips[0] | {"moment": 2.5}])["events"]
    assert outline(clips)["title"] == "Overtime"

    def service(port, route, payload=None, timeout=None):
        assert port == 11434
        if route == "/api/tags":
            return {
                "models": [{"name": "model:latest"}, {"name": "gateway", "remote_model": "remote"}]
            }
        assert "private" not in str(payload)
        assert "winning shot" in str(payload)
        assert len(payload["messages"][1]["images"]) == 1
        return {
            "message": {
                "content": json.dumps(
                    {"title": "  Final play ", "description": "The winning shot."}
                )
            }
        }

    monkeypatch.setattr(cinema, "api", service)
    for name in ("cloud-model", "gateway", "missing"):
        with pytest.raises(ValueError):
            generate(clips, model=name)
    assert generate(clips, model="model", frames=True, transcript=True)["title"] == "Final play"
    with pytest.raises(ValueError):
        clean({"title": "Hi", "description": "ok", "file": "x"})
    with pytest.raises(ValueError):
        validate(project("a.mp4") | {"description": "a\x00b"})


def test_mp4_metadata_and_editor(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window
    from game_clip_master.ui.titles import TitleDialog

    app = QApplication.instance() or QApplication([])
    source = sample()
    path = tmp_path / "edit.json"
    save(path, project(source))
    window = Window(tmp_path)
    editor = window.library

    def write_text(dialog):
        dialog.from_events()
        assert dialog.title.text() == "Overtime"
        dialog.description.setPlainText("Victory & overtime = 2")
        return 1

    monkeypatch.setattr(TitleDialog, "exec", write_text)
    try:
        window.show()
        assert editor.load(path)
        editor.title_button.click()
        editor.flush_draft()
        assert load(editor.draft)["title"] == "Overtime"
        dest = tmp_path / "final.mp4"
        render(editor.draft, dest, 72)
        tags = json.loads(
            run(["ffprobe", "-v", "error", "-of", "json", "-show_format", str(dest)])
        )["format"]["tags"]
        assert tags["title"] == "Overtime" and tags["description"] == "Victory & overtime = 2"
        assert "title" not in load(path)
    finally:
        window.close()
        app.processEvents()
