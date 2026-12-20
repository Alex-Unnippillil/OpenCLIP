import hashlib
import json
import xml.etree.ElementTree as ET

import pytest

from game_clip_master.controls import Controls
from game_clip_master.editor.drafts import export
from game_clip_master.editor.rules import Rules, scan, search
from game_clip_master.media import FFMPEG, probe, run


def plan(path):
    return dict(
        project="Demo",
        aspect_ratio="16:9",
        output_fps=30,
        clips=[
            dict(
                source=str(path),
                start=1.25,
                end=2.45,
                label="Win & <MVP>",
                moment=1.9,
                captions=[dict(start=1.4, end=2.1, text="Save B")],
            )
        ],
    )


@pytest.fixture
def multi(tmp_path):
    path = tmp_path / "My recording.mkv"
    run(
        [
            *FFMPEG,
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=24:duration=5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=16000:duration=5",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-g",
            "24",
            "-bf",
            "0",
            "-sc_threshold",
            "0",
            "-c:a",
            "pcm_s16le",
            str(path),
        ]
    )
    return path


def test_track_selection_and_lossless_copy(tmp_path, multi):
    original = hashlib.sha256(multi.read_bytes()).digest()
    p = plan(multi)
    assert not scan(p["clips"], Rules(db=-35, stream=0), 30)
    assert scan(p["clips"], Rules(db=-35, stream=1), 30) == p["clips"]
    with pytest.raises(ValueError, match="no audio track"):
        scan(p["clips"], Rules(db=-35, stream=2), 30)
    folder = export(p, tmp_path / "outputs", "copy")
    (row,) = json.loads((folder / "commands.json").read_text())
    assert row["selected"] == [1, 3] and row["requested"] == [1.25, 2.45]
    assert row["argv"].count("copy") == 2
    m = probe(folder / row["file"])
    assert m.audio_count == 2 and m.codec == "h264" and m.duration == pytest.approx(2, abs=0.15)
    with pytest.raises(FileExistsError):
        export(p, folder, "copy")
    assert original == hashlib.sha256(multi.read_bytes()).digest()


def test_fast_search_and_boolean_rules_without_decoding(tmp_path):
    c = plan(tmp_path / "missing.mkv")["clips"][0] | dict(start=0, end=5)
    assert search([c, c | dict(label="loss", captions=[])], '"save" OR win*') == [c]
    windows = scan([c], Rules(caption="save", event="WIN", mode="all", before=0.25, after=0.5), 30)
    assert len(windows) == 1 and windows[0]["start"] == 1.5 and windows[0]["end"] == 2.5
    assert windows[0]["captions"][0]["start"] == 1.5 and c["captions"][0]["start"] == 1.4
    other = scan([c], Rules(caption="Save", invert=True, before=0, after=0), 30)
    assert [(p["start"], p["end"]) for p in other] == [(0, 1.25), (2.25, 5)]
    assert all("moment" not in part and not part["captions"] for part in other)
    assert (
        len(scan([c], Rules(caption="save", event="win", mode="xor", before=0, after=0), 30)) == 2
    )
    with pytest.raises(ValueError):
        scan([c], Rules(), 30)
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError):
        export(plan("missing.mp4"), tmp_path / "none", "copy", controls=controls)
    assert not (tmp_path / "none").exists()


def test_roundtrip_handoff(tmp_path, sample):
    p = plan(sample("a & b.mp4", False))
    p["clips"].append(p["clips"][0] | {"label": "=cmd", "start": 0, "end": 1})
    folder = export(p, tmp_path / "timeline", "handoff")
    xml = ET.parse(folder / "timeline.fcpxml")
    assert len(xml.findall(".//asset")) == 1
    a, b = xml.findall(".//asset-clip")
    assert a.get("name") == "Win & <MVP>" and b.get("offset") == "36/30s"
    assert xml.find(".//media-rep").get("src").endswith("a%20%26%20b.mp4")
    assert "'=cmd" in (folder / "cuts.csv").read_text(encoding="utf-8-sig")
    assert "00:00:00,150" in (folder / "timeline.srt").read_text()
    assert "00:00:01,400" in (folder / "source-time-001.srt").read_text()
    assert (folder / "timeline.ass").is_file()
    assert "00:00:01:06" in (folder / "timeline.edl").read_text()
    assert json.loads((folder / "original.edl.json").read_text()) == p


@pytest.mark.parametrize(("mode", "size"), [("proxy", (640, 360)), ("stack", (720, 1280))])
def test_social_and_review_drafts(multi, tmp_path, mode, size):
    p = plan(multi)
    p["clips"][0]["track"] = [[1.5, 0.2], [2, 0.8]]
    folder = export(p, tmp_path / mode, mode, corner="br", device="cpu")
    out = probe(folder / f"{mode}-001.mp4")
    assert (out.width, out.height) == size and out.audio_count == 2
    assert out.duration == pytest.approx(1.2, abs=0.15)
    assert scan(p["clips"], Rules(motion=0.01), 30)


def test_desktop_review_and_undo(tmp_path, sample, monkeypatch):
    import time

    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    from game_clip_master.ui.cut_tools import CutTools
    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "demo.json"
    path.write_text(json.dumps(plan(sample())))
    w = Window(tmp_path)
    try:
        w.show()
        lib = w.library
        assert lib.load(path)
        assert lib.cut_button.isEnabled()
        # Native Windows controls are wider. Keep Cut tools independent of
        # the file toolbar even when the font or button padding grows.
        lib.cut_button.setMinimumWidth(165)
        for width in (984, 1230, 1536):
            w.resize(width, 700)
            QTest.qWait(90)
            assert w.views["Editor"].horizontalScrollBar().maximum() == 0
        d = CutTools(lib)
        d.show()
        app.processEvents()
        d.activity.setChecked(False)
        d.before.setValue(0)
        d.after.setValue(0)
        d.event.setText("win")
        monkeypatch.setattr(QDialog, "exec", lambda self: 1)
        d.start()
        deadline = time.monotonic() + 10
        while w.task:
            assert time.monotonic() < deadline
            QTest.qWait(50)
        assert lib.current()["start"] == 1.75, w.status.text()
        lib.undo()
        assert lib.current()["start"] == 1.25
    finally:
        w.close()
        app.processEvents()
