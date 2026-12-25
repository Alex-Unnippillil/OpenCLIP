"""Desktop integration with synthetic clips, real pointer events and FFmpeg."""

import hashlib
import json
import os
import time
from types import SimpleNamespace

import pytest

from game_clip_master.editor import save
from game_clip_master.editor.render import render
from game_clip_master.media import probe
from game_clip_master.workbench import WORKSPACE, Preferences


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    w = Window(tmp_path / "library")
    try:
        w.show()
        app.processEvents()
        yield w
    finally:
        w.close()
        app.processEvents()


def settle(w):
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + 30
    while True:
        QApplication.processEvents()
        if (
            not w.task
            and not w.library.pending
            and not w.library.reload_thumbs.isActive()
            and not w.library.transport.debounce.isActive()
        ):
            return
        assert time.monotonic() < end
        time.sleep(0.01)


def test_library_search_reuses_names_until_collection_changes(desktop, monkeypatch):
    from game_clip_master.storage import Store

    lib = desktop.library
    rows = [
        dict(source=f"folder/Match {n}.mp4", label="Straße", path=f"saved/play{n}.mp4")
        for n in range(12)
    ]
    monkeypatch.setattr(Store, "library", lambda self, archived: rows.copy())
    monkeypatch.setattr(lib, "draw", lambda: None)
    lib.refresh()
    assert lib.filtered is lib.items and lib.search_keys is None
    lib.search.setText(" STRASSE ")
    keys = lib.search_keys
    lib.turn(1)
    assert lib.page == 1 and len(lib.filtered) == 12
    lib.search.setText("match 7.")
    assert lib.page == 0 and lib.filtered == [rows[7]] and lib.search_keys is keys
    lib.search.setText("play7.mp4")
    assert lib.filtered == [rows[7]]
    del rows[7]
    lib.refresh()
    assert lib.filtered == [] and lib.search_keys is not keys
    lib.search.clear()
    assert lib.filtered is lib.items and len(lib.items) == 11


def test_desktop_keyboard_controls_and_input_names(desktop, tmp_path, sample):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QListWidget

    w, lib = desktop, desktop.library
    w.resize(1230, 776)
    video = sample()
    path = tmp_path / "keys.json"
    clips = [dict(source=str(video), start=i, end=i + 1) for i in range(2)]
    save(path, dict(project="keyboard", clips=clips, output_fps=25, aspect_ratio="16:9"))
    w.activateWindow()
    assert lib.load(path)
    settle(w)
    for page in w.views.values():
        for kind in (QComboBox, QLineEdit, QAbstractSpinBox, QListWidget):
            for widget in page.findChildren(kind):
                if not isinstance(widget.parent(), QAbstractSpinBox):
                    assert widget.accessibleName(), (kind, widget.objectName())
    ctrl = Qt.KeyboardModifier.ControlModifier
    key = Qt.Key
    lib.down_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(lib.down_button, key.Key_Space)
    assert lib.list.currentRow() == 1 and not lib.transport.playing
    lib.list.setFocus()
    QTest.keyClick(lib.list, key.Key_Up, ctrl)
    assert lib.list.currentRow() == 0 and lib.current()["start"] == 0
    lib.sequence.setFocus()
    QTest.keyClick(lib.sequence, key.Key_Right)
    assert lib.transport.scrub.value() == 40
    QTest.keyClick(lib.sequence, key.Key_Down)
    QTest.keyClick(lib.sequence, key.Key_End)
    assert lib.list.currentRow() == 1 and lib.transport.scrub.value() == 1999
    QTest.keyClick(lib.sequence, key.Key_Home)
    assert lib.transport.scrub.value() == 1000
    QTest.keyClick(lib.sequence, key.Key_F6)
    assert w.status.hasFocus()
    QTest.keyClick(w, key.Key_6, Qt.KeyboardModifier.AltModifier)
    QTest.qWait(180)
    assert w.heading.text() == "System"
    w.media_button.click()
    settle(w)
    assert "passed" in w.media_result.text() and w.media_result.hasFocus()


def test_desktop_autosave_failure_keeps_changes_until_saved(desktop, sample, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from game_clip_master.editor import load

    w, lib = desktop, desktop.library
    w.import_video(sample())
    settle(w)
    lib.transport.scrub.setValue(1000)
    lib.split()
    assert lib.flush_draft()
    first = lib.draft
    lib.change(-1)
    original_replace = type(first).replace

    def fail_replace(self, path):
        if path == first:
            raise PermissionError("Read only")
        return original_replace(self, path)

    with monkeypatch.context() as m:
        m.setattr(type(first), "replace", fail_replace)
        assert not lib.flush_draft()
        assert not lib.autosave.isActive()
        assert not lib.load(first)
        assert lib.current()["start"] == 1 and load(first)["clips"][0]["start"] == 0
        assert not list(first.parent.glob("*.tmp"))
        m.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
        assert not w.close() and w.isVisible()
        dest = tmp_path / "rescue.json"
        m.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(dest), ""))
        lib.save_plan()
        assert lib.load(first)
        assert load(dest)["clips"][0]["start"] == 1
    settle(w)


def test_desktop_oversized_edit_does_not_replace_current_timeline(desktop, sample, tmp_path):
    video = sample()
    desktop.import_video(video)
    settle(desktop)
    original = desktop.library.timeline
    path = tmp_path / "huge.json"
    plan = original.plan | {"clips": [dict(source=str(video), start=0, end=3000000)]}
    save(path, plan)
    assert not desktop.library.load(path)
    assert desktop.library.timeline is original
    assert "timeline" in desktop.status.text()


def test_timeline_pointer_edit_reopen_and_export(desktop, tmp_path, sample):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    w = desktop
    lib = w.library
    ruler = lib.sequence
    video = sample()
    original = hashlib.sha256(video.read_bytes()).hexdigest()
    clips = [
        dict(source=str(video), start=i, end=i + 1, label=f"Play {i}", moment=i + 0.5)
        for i in range(3)
    ]
    source = tmp_path / "base.json"
    save(source, dict(project="demo", clips=clips, output_fps=30, aspect_ratio="16:9"))
    assert lib.load(source)
    settle(w)

    def drag(x, dx, escape=False):
        QTest.mousePress(ruler, Qt.MouseButton.LeftButton, pos=QPoint(x, 38))
        QTest.mouseMove(ruler, QPoint(x + dx, 38))
        if escape:
            QTest.keyClick(ruler, Qt.Key.Key_Escape)
        QTest.mouseRelease(ruler, Qt.MouseButton.LeftButton, pos=QPoint(x + dx, 38))

    drag(6, round(0.2 * ruler.scale), True)
    assert not lib.timeline.past
    drag(6, round(0.2 * ruler.scale))
    assert lib.current()["start"] == pytest.approx(0.2)
    drag(ruler.x(ruler.times[1]) - 7, -round(0.2 * ruler.scale))
    assert lib.current()["end"] == pytest.approx(0.8)
    drag(ruler.x(0.2), round(2 * ruler.scale))
    assert lib.list.currentRow() == 2
    assert [c["label"] for c in lib.timeline.clips] == ["Play 1", "Play 2", "Play 0"]
    lib.undo()
    assert lib.timeline.clips[0]["label"] == "Play 0"
    lib.undo(True)
    assert len(lib.timeline.past) == 3
    for _ in range(8):
        ruler.plus.click()
    assert ruler.zoom == 64
    ruler.pan.setValue(ruler.pan.maximum())
    assert ruler.index(ruler.width() - 3) == 2
    ruler.fit.click()
    assert ruler.zoom == 1 and not ruler.pan.isVisible()
    lib.ratio.setCurrentText("9:16")
    target = tmp_path / "ordered.json"
    lib.write(target)
    assert lib.load(target)
    settle(w)
    assert lib.sequence.times[-1] == pytest.approx(2.6)
    assert lib.timeline.clips[2]["start"] == pytest.approx(0.2)
    output = tmp_path / "ready.mp4"
    render(target, output, 180)
    media = probe(output)
    assert (media.width, media.height, media.audio) == (180, 320, True)
    assert media.duration == pytest.approx(2.6, abs=0.1)
    assert hashlib.sha256(video.read_bytes()).hexdigest() == original


def test_customize_reset_and_small_editor(desktop, tmp_path, sample):
    from PySide6.QtTest import QTest

    from game_clip_master.ui.appearance import Customize

    w = desktop
    lib = w.library
    w.resize(984, 630)
    w.import_video(sample())
    settle(w)
    assert not lib.sequence.isVisible()
    lib.timeline_button.click()
    QTest.qWait(60)
    assert lib.sequence.isVisible()
    d = Customize(w)
    for k, v in dict(
        text_size=15,
        sidebar="Icons",
        accent="Amber",
        theme="High contrast",
        density="Compact",
        startup="Editor",
        preview_fps=15,
        workspace_layout="Larger preview",
    ).items():
        d.fields[k].setCurrentIndex(d.fields[k].findData(v))
    for k in ["show_thumbs", "show_styles", "show_stats", "mute_start", "snap_frames"]:
        d.fields[k].click()
    d.save()
    QTest.qWait(100)
    assert not w.style_panel.isVisible() and w.stats.isVisible()
    assert w.nav["Editor"].text() == "" and w.nav["Editor"].accessibleName() == "Editor"
    lib.sequence.help.setText("Drag an edge to trim. " * 12)
    lib.sequence.magnify(2)
    QTest.qWait(50)
    page = w.views["Editor"]
    layout = page.widget().layout()
    assert page.horizontalScrollBar().maximum() == 0, (
        page.viewport().size(),
        page.widget().minimumSizeHint(),
        [layout.itemAt(i).minimumSize() for i in range(layout.count())],
    )
    from PySide6.QtWidgets import QBoxLayout

    assert all(
        group.direction() == QBoxLayout.Direction.TopToBottom
        for group in (lib.toolbar, lib.tool_groups, lib.export_row)
    )
    assert lib.list.item(0).icon().isNull()
    assert lib.transport.scrub.accent == "#ffd078"
    restored = Preferences(tmp_path / "library")
    assert restored.data == w.values
    with pytest.raises(ValueError):
        restored.save({"accent": "untrusted"})
    d = Customize(w)
    d.reset()
    d.reject()
    assert w.values["accent"] == "Amber"
    w.update_pref("moment_count", 12)
    d = Customize(w)
    d.reset()
    d.save()
    assert all(w.values[k] == options[0] for k, options in WORKSPACE.items())
    assert w.values["moment_count"] == 12


def test_debug_history_is_private_bounded_and_exclusive(desktop, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    w = desktop
    data = w.diagnostics
    private = "very-private"
    for i in range(42):
        data.record(
            "Manual",
            dict(
                captured_seconds=i,
                edl=private,
                encoder="h264_amf",
                suggestions=[{"label": private}],
            ),
        )
    data.record(private, dict(encoder=private, events=private), RuntimeError(private))
    data.record("Import", error=InterruptedError(private))
    w.debug()
    panel = w.debug_panel
    contents = panel.content.toPlainText()
    assert private not in contents
    history = json.loads(contents)["recent"]
    assert len(history) == 40 and history[0]["status"] == "cancelled"
    assert history[1]["category"] == "RuntimeError" and history[1]["task"] == "Task"
    assert history[2]["encoder"] == "h264_amf" and history[2]["selected"] == 1
    dest = tmp_path / "report.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(dest), ""))
    panel.save()
    panel.clear()
    panel.save()
    assert not data.history and dest.read_text() == contents
    assert "kept" in panel.note.text()
    panel.close()


def test_preview_cache_and_frame_limit(desktop, sample, monkeypatch):
    from PySide6.QtGui import QImage

    from game_clip_master.ui import playback

    w = desktop
    lib = w.library
    w.import_video(sample())
    settle(w)
    hits = lib.cache_hits
    lib.request_frame()
    assert lib.cache_hits == hits + 1
    lib.style.setCurrentText("Retro")
    settle(w)
    assert len(lib.stills) >= 2
    tr = lib.transport
    times = iter([0, 0.001, 0.033])
    monkeypatch.setattr(playback, "perf_counter", lambda: next(times))
    mock = SimpleNamespace(
        isValid=lambda: True, toImage=lambda: QImage(96, 64, QImage.Format.Format_RGB888)
    )
    tr.playing = True
    for _ in range(3):
        tr.frame(mock)
    tr.playing = False
    assert (tr.frames_shown, tr.frames_skipped) == (2, 1)


def test_auto_highlights_from_two_obs_replays(desktop, tmp_path, sample):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidgetItem

    from game_clip_master.recording import add_media
    from game_clip_master.storage import Store

    w = desktop
    assert w.update_pref("sensitivity", "Sensitive")
    videos = [sample("first.mp4"), sample("second.mp4")]
    for v in videos:
        with Store(tmp_path / "shelf") as store:
            result = add_media(store, v, "OBS replay")
        entry = QListWidgetItem(v.name)
        entry.setData(Qt.ItemDataRole.UserRole, result["edl"])
        w.obs.recent.insertItem(0, entry)
        entry.setSelected(True)
    w.obs.pick.click()
    settle(w)
    assert [c["source"] for c in w.library.timeline.clips] == [str(v) for v in videos]
    assert w.diagnostics.history[-1]["task"] == "Search"
    assert w.diagnostics.history[-1]["status"] == "ok"
    if w.diagnostics.history[-1]["selected"]:
        w.library.undo()
    assert all("moment" not in c for c in w.library.timeline.clips)


def test_debug_failure_and_cache_reset_preserve_edit(desktop, sample):
    w = desktop
    w.import_video(sample())
    settle(w)
    lib = w.library
    lib.fields[0].setValue(0.23)
    lib.transport.display(750)
    w.debug()
    w.debug_panel.purge()
    assert lib.fields[0].value() == 0.23 and lib.transport.scrub.value() == 750

    def failure():
        raise ValueError("private recording path")

    w.run("Search", failure, lambda _: None)
    settle(w)
    w.debug_panel.refresh()
    report = w.debug_panel.content.toPlainText()
    assert json.loads(report)["recent"][0]["category"] == "ValueError"
    assert "private recording path" not in report
    w.debug_panel.close()


def test_desktop_pc_check_returns_readable_results(desktop, monkeypatch):
    from game_clip_master import doctor

    result = {
        "media_check": {"passed": True},
        "encoder_trials_1080p30": {
            "h264_nvenc": {"passed": False, "selected": "libx264"},
            "libx264": {"passed": True, "selected": "libx264"},
        },
        "nvidia_driver": {},
        "cuda": {},
        "openvino_trials": {"CPU": {"passed": True}, "NPU": {"passed": False}},
    }
    monkeypatch.setattr(doctor, "pc_check", lambda: result)
    desktop.pc_button.click()
    settle(desktop)
    assert desktop.heading.text() == "System"
    assert "CPU (libx264)" in desktop.media_result.text()
    details = desktop.log.toPlainText()
    assert "h264_nvenc · unavailable" in details
    assert "OpenVINO NPU · test failed" in details
    assert "OpenVINO CPU · test passed" in details
    assert desktop.pc_button.isEnabled() and desktop.resume_button.isEnabled()


def test_trim_follows_selected_cut_without_rounding_unedited_end(desktop, sample, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    lib = desktop.library
    video = sample()
    plan = tmp_path / "inputs.json"
    clips = [
        dict(source=str(video), start=0, end=1.23456),
        dict(source=str(video), start=1.5, end=3),
    ]
    save(plan, dict(project="bounds", clips=clips, aspect_ratio="16:9", output_fps=30))
    assert lib.load(plan)
    settle(desktop)
    lib.fields[0].setValue(0.5)
    lib.list.setCurrentRow(1)
    assert lib.timeline.clips[0]["start"] == 0.5
    assert lib.timeline.clips[0]["end"] == 1.23456
    assert "0.73 s" in lib.list.item(0).text() and "2.23 seconds" in lib.total.text()
    assert lib.list.currentRow() == 1 and lib.current()["start"] == 1.5
    lib.transport.scrub.setValue(lib.transport.scrub.maximum())
    lib.mark(1)
    assert not lib.pending_trim()
    lib.fields[1].setValue(1.2)
    try:
        lib.list.setCurrentRow(0)
        assert lib.list.currentRow() == 1 and lib.fields[1].value() == 1.2
        assert not lib.ready_to_render() and not lib.preserve_edit()
        assert not lib.load(plan)
        assert "one frame" in desktop.status.text()
        lib.fields[1].setFocus()
        QTest.keyClick(lib.fields[1], Qt.Key.Key_Escape)
        assert not lib.pending_trim() and lib.fields[1].value() == 3
    finally:
        lib.reset_trim()
    lib.undo()
    assert lib.current()["start"] == 0 and not lib.timeline.past


def test_desktop_save_and_export_apply_pending_trim(desktop, sample, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog

    from game_clip_master.editor import load

    video = sample()
    original = hashlib.sha256(video.read_bytes()).digest()
    lib = desktop.library
    desktop.import_video(video)
    settle(desktop)
    lib.timeline.plan["encode_on"] = "cpu"
    lib.side.setCurrentText("720")
    lib.fields[0].setValue(0.5)
    desktop.activateWindow()
    lib.list.setFocus()
    QTest.qWait(80)
    dest = tmp_path / "edit copy"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(dest), ""))
    QTest.keyClick(lib.list, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert load(dest.with_suffix(".json"))["clips"][0]["start"] == 0.5
    dest = tmp_path / "short clip"
    lib.fields[1].setValue(1.5)
    lib.export_button.click()
    settle(desktop)
    result = probe(dest.with_suffix(".mp4"))
    assert result.duration == pytest.approx(1, abs=0.06) and result.audio
    assert lib.preserve_edit() and load(lib.draft)["clips"][0]["end"] == 1.5
    assert hashlib.sha256(video.read_bytes()).digest() == original


def test_draft_recovery_and_library_switch(desktop, sample, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from game_clip_master.editor import load

    lib = desktop.library
    desktop.resume_button.click()
    assert "No usable draft" in desktop.status.text()
    desktop.import_video(sample())
    settle(desktop)
    lib.fields[0].setValue(0.5)
    old = lib.draft
    folder = tmp_path / "New clips"
    folder.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(folder))
    desktop.change_folder()
    assert load(old)["clips"][0]["start"] == 0.5
    assert lib.draft.parent == folder / "drafts"
    lib.fields[0].setValue(1)
    assert lib.preserve_edit() and load(lib.draft)["clips"][0]["start"] == 1
    missing = lib.draft.parent / "gone.edl.json"
    save(
        missing,
        lib.timeline.plan | {"clips": [dict(source=str(tmp_path / "absent.mp4"), start=0, end=1)]},
    )
    for i in range(11):
        (missing.parent / f"corrupt-{i}.edl.json").write_text("{", encoding="utf-8")
    assert not lib.load(missing) and "Missing recording" in desktop.status.text()
    assert lib.load(old) and lib.current()["start"] == 0.5
    desktop.show_page("Capture")
    desktop.resume_button.click()
    assert desktop.heading.text() == "Editor" and lib.current()["start"] == 1
    assert "Resumed draft" in desktop.status.text() and load(old)["clips"][0]["start"] == 0.5


def test_invalid_trim_returns_to_edit_before_demo_or_import(desktop, sample, monkeypatch):
    from game_clip_master.ui import sample as demo

    w, lib = desktop, desktop.library
    video = sample()
    w.import_video(video)
    settle(w)
    initial = lib.timeline
    lib.fields[1].setValue(0)
    try:
        for action in (w.demo_button.click, lambda: w.import_video(video)):
            w.show_page("Capture")
            action()
            assert not w.task and w.heading.text() == "Editor"
            assert "one frame" in w.status.text()
            assert lib.pending_trim() and lib.timeline is initial
    finally:
        lib.reset_trim()
    monkeypatch.setattr(
        demo, "create_sample", lambda *_: {"edl": str(video.with_suffix(".json")), "events": 1}
    )
    w.show_page("Capture")
    w.demo_button.click()
    settle(w)
    assert lib.timeline is initial and "Demo ready" not in w.status.text()


def test_editor_batch_order_append_undo_and_resume(desktop, sample, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QFileDialog

    from game_clip_master.storage import Store
    from game_clip_master.ui.imports import RecordingOrder

    w, lib = desktop, desktop.library
    w.show_page("Editor")
    assert lib.start_panel.isVisible() and not lib.workspace.isVisible()
    first, second = sample("Málaga one.mp4"), sample("Second.mp4", audio=False)
    paths = [str(first), str(second)]
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: (paths, ""))

    def arrange(dialog):
        dialog.show()
        dialog.activateWindow()
        dialog.items.setFocus()
        QTest.qWait(80)
        assert dialog.items.accessibleName() and dialog.paths() == tuple(paths)
        assert not dialog.destination.isVisible()
        QTest.keyClick(dialog.items, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
        assert dialog.paths() == tuple(reversed(paths)) and dialog.position.text() == "2 of 2"
        dialog.accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RecordingOrder, "exec", arrange)
    lib.pick_videos.click()
    assert w.task_progress.isVisible() and w.task_progress.accessibleName()
    settle(w)
    assert lib.workspace.isVisible() and not w.task_progress.isVisible()
    assert [c["source"] for c in lib.timeline.clips] == paths[::-1]
    assert all("moment" not in c for c in lib.timeline.clips)
    lib.fields[0].setValue(0.5)
    lib.import_recordings(paths, append=True)
    settle(w)
    assert lib.timeline.clips[0]["start"] == 0.5
    assert [c["source"] for c in lib.timeline.clips] == paths[::-1] + paths
    assert lib.list.currentRow() == 2
    lib.undo()
    assert len(lib.timeline.clips) == 2 and lib.timeline.clips[0]["start"] == 0.5
    lib.undo(True)
    assert lib.flush_draft()
    assert lib.load(lib.draft)
    settle(w)
    assert [c["source"] for c in lib.timeline.clips] == paths[::-1] + paths
    with Store(lib.folder) as store:
        assert len(store.history()) == 1 and len(store.library(False)) == 2


def test_import_rejects_damaged_selection_before_replacing_edit(desktop, sample, tmp_path):
    from game_clip_master.storage import Store

    w, lib = desktop, desktop.library
    original = sample()
    w.import_video(original)
    settle(w)
    before = lib.timeline
    bad = tmp_path / "unfinished.mp4"
    bad.write_bytes(b"invalid")
    for append in (True, False):
        lib.import_recordings([original, bad], append)
        settle(w)
        assert "unfinished.mp4" in w.status.text()
        assert lib.timeline is before and len(lib.timeline.clips) == 1
        assert not w.busy and not w.task_progress.isVisible()
    with Store(lib.folder) as store:
        assert len(store.history()) == 1 and len(store.library(False)) == 1


def test_import_checks_distinct_files_and_observes_last_cancel(sample, monkeypatch):
    from game_clip_master import recording
    from game_clip_master.controls import Controls

    path = sample()
    probes = []
    monkeypatch.setattr(recording, "probe", lambda src: probes.append(src) or probe(src))
    controls = Controls(lambda done, total, n: controls.stop.set() if done == total else None)
    with pytest.raises(InterruptedError, match="cancelled"):
        recording.inspect_recordings((path, path), controls)
    assert probes == [path]
    with pytest.raises(ValueError, match="gone.mp4"):
        recording.inspect_recordings((path.with_name("gone.mp4"),), Controls())


def test_video_drop_is_local_copy_only_and_all_or_nothing(desktop, tmp_path, monkeypatch):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui import main
    from game_clip_master.ui.imports import dropped_videos, parse_marks

    w, mime = desktop, QMimeData()
    paths = [str(tmp_path / name) for name in ("a.MP4", "two words.mkv")]
    urls = [QUrl.fromLocalFile(path) for path in paths]
    for bad in ("https://example.org/x.mp4", "file://server/file.mp4", "file:///C:/file.json"):
        mime.setUrls([*urls, QUrl(bad)])
        assert not dropped_videos(mime)
    mime.setUrls(urls)
    chosen = []
    monkeypatch.setattr(main, "choose_recordings", lambda app, files: chosen.append(files))
    args = (mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    only_move = QDropEvent(QPoint(3, 3), Qt.DropAction.MoveAction, *args)
    w.dropEvent(only_move)
    assert not only_move.isAccepted()
    actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
    event = QDropEvent(QPoint(3, 3), actions, *args)
    w.busy = "Export"
    w.dropEvent(event)
    assert not event.isAccepted()
    w.busy = ""
    w.dropEvent(event)
    QApplication.processEvents()
    assert event.isAccepted() and event.dropAction() == Qt.DropAction.CopyAction
    assert chosen == [tuple(paths)]
    assert parse_marks(" 0, 12.5 ") == (0, 12.5)
    for bad in ("-1", "nan", "inf", "1,,2"):
        with pytest.raises(ValueError):
            parse_marks(bad)


def test_settings_probe_reset_and_history_failure_keeps_export(desktop, sample, monkeypatch):
    import sqlite3
    from pathlib import Path

    from PySide6.QtWidgets import QApplication, QFileDialog

    from game_clip_master.storage import Store
    from game_clip_master.ui.output import OutputSettings

    w, lib = desktop, desktop.library
    w.import_video(sample())
    settle(w)
    lib.side.addItem("90", 90)
    lib.side.setCurrentIndex(lib.side.findData(90))
    box = OutputSettings(lib)
    box.show()
    box.device.setCurrentIndex(box.device.findData("cpu"))
    box.try_profile.click()
    assert not box.try_profile.isEnabled()
    deadline = time.monotonic() + 30
    while box.pending is not None:
        QApplication.processEvents()
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert box.result.text() == "CPU passed · libx264" and box.try_profile.isEnabled()
    box.device.setCurrentIndex(box.device.findData("auto"))
    assert "passed" not in box.result.text()
    box.try_profile.click()
    box.reject()
    assert box.pending is None and box.stop.is_set()
    lib.timeline.plan["encode_on"] = "cpu"
    home = Path(lib.folder)
    existing = home / "Highlights.mp4"
    existing.write_bytes(b"keep me")
    lib.export(str(existing))
    assert "already in use" in w.status.text() and not w.task

    def offline(*args):
        raise sqlite3.OperationalError("unavailable")

    monkeypatch.setattr(Store, "exported", offline)
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda app, title, proposal, fmt: (proposal, fmt)
    )
    lib.export()
    settle(w)
    assert "History unavailable" in w.status.text() and w.play_export.isVisible()
    latest = json.loads(w.diagnostics.report())["recent"][0]
    assert latest["task"] == "Export" and latest["encoder"] == "libx264"
    output = home / "Highlights (2).mp4"
    assert Path(lib.last_export) == output and existing.read_bytes() == b"keep me"
    media = probe(output)
    assert media.audio and (media.width, media.height, media.frames) == (160, 90, 90)
    snapshots = list((home / "edits").glob("*.json"))
    assert len(snapshots) == 1

    def cancel(*args, **kwargs):
        raise InterruptedError("Export cancelled")

    monkeypatch.setattr("game_clip_master.ui.library.render", cancel)
    lib.export()
    settle(w)
    assert "cancelled" in w.status.text()
    assert list((home / "edits").glob("*.json")) == snapshots
    assert not (home / "Highlights (3).mp4").exists()


def test_audio_input_revalidation_never_opens_stream(desktop, monkeypatch):
    import sys

    from game_clip_master.capture.audio import check_input

    w = desktop
    seen = []
    devices = [
        dict(name="Speakers", hostapi=0, max_input_channels=0),
        dict(name="USB mic", hostapi=0, max_input_channels=2),
        dict(name="USB mic", hostapi=1, max_input_channels=2),
    ]
    api = SimpleNamespace(
        query_hostapis=lambda: [{"name": "MME"}, {"name": "WASAPI"}],
        query_devices=lambda: devices,
        check_input_settings=lambda **kwargs: seen.append(kwargs),
        PortAudioError=RuntimeError,
        InputStream=lambda *a, **kw: pytest.fail("The format check must not start recording"),
    )
    monkeypatch.setitem(sys.modules, "sounddevice", api)
    assert w.values["input_id"] is None and not w.input_check.isEnabled()
    w.list_devices()
    settle(w)
    choices = w.devices
    assert choices.count() == 3 and choices.currentData() is None
    choices.setCurrentIndex(choices.findData(2))
    saved = Preferences(w.pref.home).data
    assert saved["input_label"] == "USB mic (WASAPI)" and saved["input_id"] == 2
    assert w.input_check.isEnabled()
    w.input_check.click()
    settle(w)
    assert "No sound recorded" in w.status.text()
    assert seen == [dict(device=2, channels=1, samplerate=48000, dtype="int16")]
    devices[2]["name"] = "Built-in mic"
    with pytest.raises(ValueError, match="input changed"):
        check_input(2, saved["input_label"])
    assert len(seen) == 1
    w.list_devices()
    settle(w)
    assert not w.input_check.isEnabled() and choices.currentData() is None
    assert Preferences(w.pref.home).data["input_id"] is None and not w.values["input_label"]
    assert "Audio is off" in w.status.text()


def test_legacy_number_alone_does_not_arm_mic(tmp_path):
    pref = Preferences(tmp_path)
    pref.path.write_text(json.dumps({"input_id": 0, "monitor": 2}), encoding="utf-8")
    updated = Preferences(tmp_path)
    assert updated.data["input_id"] is None and updated.data["monitor"] == 2
    assert "Find inputs" in updated.warning


@pytest.mark.parametrize("task", ["Preview", "Export"])
def test_live_stats_handle_encoding_without_capture_metrics(desktop, task):
    from game_clip_master.controls import Controls

    w = desktop
    w.busy = task
    w.controls = Controls()
    try:
        w.controls.metrics.update(encoder="libx264")
        w.show_stats()
        assert "libx264" in w.stats.text() and "repeated frames" not in w.stats.text()
        w.controls.metrics.update(encoder="libaom-av1", fallback_from="av1_amf")
        w.show_stats()
        assert "libaom-av1" in w.stats.text() and "av1_amf" in w.stats.text()
        w.debug()
        assert task in w.debug_panel.tip.text() and "Capture used" not in w.debug_panel.tip.text()
        assert json.loads(w.diagnostics.report())["current"]["fallback_from"] == "av1_amf"
        w.controls.metrics.update(fallback_from="private source path")
        assert "private source path" not in w.diagnostics.report()
        w.debug_panel.close()
    finally:
        w.busy = ""


def wait_dialog(dialog):
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + 30
    while dialog.pending is not None:
        QApplication.processEvents()
        assert time.monotonic() < end
        time.sleep(0.01)


def test_find_moved_draft_reconnect_and_export(desktop, tmp_path, sample, monkeypatch):
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog

    from game_clip_master.media import FFMPEG, run
    from game_clip_master.ui.recovery import DraftBrowser, LocateRecordings

    w, lib = desktop, desktop.library
    video = sample("Årena.mp4")
    digest = hashlib.sha256(video.read_bytes()).digest()
    root = Path(lib.folder) / "drafts"
    root.mkdir(exist_ok=True)
    old = root / "play.edl.json"
    clips = [
        dict(source=str(video), start=1.5, end=2.5, moment=2, label="Goal"),
        dict(source=str(video), start=0, end=1, transition="dip"),
    ]
    plan = dict(
        project="match",
        title="Final",
        clips=clips,
        output_fps=30,
        aspect_ratio="16:9",
        encode_on="cpu",
    )
    save(old, plan)
    before = old.read_bytes()
    os.utime(old, (1600000000, 1600000000))
    moved = tmp_path / "New recordings"
    moved.mkdir()
    new = video.rename(moved / video.name)
    for i in range(11):
        save(
            root / f"new{i}.edl.json",
            plan
            | dict(title="Later", clips=[dict(source=str(tmp_path / "other.mp4"), start=0, end=1)]),
        )
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(moved))
    visited = []

    def browse(d):
        d.show()
        wait_dialog(d)
        assert d.items.count() == 12
        QTest.keyClick(d.search, Qt.Key.Key_Down)
        assert d.items.currentRow() == 1
        QTest.keyClick(d.search, Qt.Key.Key_Up)
        assert d.items.currentRow() == 0
        d.search.setText("absent")
        assert not d.confirm.isEnabled() and not d.location.text()
        d.search.setText("finaL")
        assert d.items.count() == 1 and d.matches[0].path == old
        d.search.setText("åRENA")
        assert d.items.count() == 1 and d.matches[0].missing == 1
        assert d.confirm.text() == "Locate recordings"
        visited.append("browse")
        d.confirm.click()
        return d.result()

    def locate(d):
        d.show()
        assert not d.confirm.isEnabled()
        d.match_button.click()
        wait_dialog(d)
        assert d.items.count() == 1 and d.confirm.isEnabled()
        assert Path(d.new.text()) == new and Path(d.old.text()) == video
        d.confirm.click()
        wait_dialog(d)
        assert d.checked and d.result()
        visited.append("locate")
        return d.result()

    monkeypatch.setattr(DraftBrowser, "exec", browse)
    monkeypatch.setattr(LocateRecordings, "exec", locate)
    w.show_page("Editor")
    w.activateWindow()
    lib.pick_videos.setFocus()
    settle(w)
    QTest.keyClick(
        lib.pick_videos,
        Qt.Key.Key_O,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    settle(w)
    assert visited == ["browse", "locate"]
    assert lib.draft != old and lib.draft.is_file() and lib.load(lib.draft)
    assert lib.timeline.clips == [c | {"source": str(new)} for c in clips]
    lib.side.addItem("90", 90)
    lib.side.setCurrentIndex(lib.side.findData(90))
    out = tmp_path / "review.mp4"
    lib.export(str(out))
    settle(w)
    assert out.exists(), w.status.text()
    media = probe(out)
    assert media.audio and media.frames == 60 and media.duration == pytest.approx(2, abs=0.01)
    run([*FFMPEG, "-xerror", "-i", str(out), "-f", "null", "-"])
    assert old.read_bytes() == before and hashlib.sha256(new.read_bytes()).digest() == digest


def test_wrong_video_keeps_current_edit_and_original_draft(desktop, tmp_path, sample, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from game_clip_master.ui.recovery import LocateRecordings

    lib = desktop.library
    video = sample()
    desktop.import_video(video)
    settle(desktop)
    assert lib.preserve_edit()
    saved, timeline = lib.draft, lib.timeline
    before = saved.read_bytes()
    project = tmp_path / "missing.json"
    save(project, timeline.plan | dict(clips=[dict(source="absent.mp4", start=2, end=5)]))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(video), ""))

    def too_short(d):
        d.show()
        d.choose_button.click()
        assert d.confirm.isEnabled()
        d.confirm.click()
        wait_dialog(d)
        assert not d.checked and "5.000 s" in d.status.text()
        assert d.choose_button.isEnabled() and d.isVisible()
        d.reject()
        return d.result()

    monkeypatch.setattr(LocateRecordings, "exec", too_short)
    assert not lib.load(project, reconnect=True)
    assert lib.timeline is timeline and lib.draft == saved and saved.read_bytes() == before
    assert "cancelled" in desktop.status.text()


def test_editor_rechecks_missing_sources_before_render(desktop, tmp_path, sample, monkeypatch):
    w, lib = desktop, desktop.library
    video = sample()
    w.import_video(video)
    settle(w)
    assert lib.preserve_edit()
    old = lib.draft
    old_data = old.read_bytes()
    # Simulate the disk detaching without renaming a file held by a Windows decoder.
    missing = str(tmp_path / "disconnected.mp4")
    lib.timeline.clips[0] = lib.current() | {"source": missing}
    monkeypatch.setattr(lib, "locate", lambda limits: {missing: probe(video)})
    target = tmp_path / "unreviewed.mp4"
    lib.export(str(target))
    assert not w.task and not target.exists()
    assert lib.draft.is_file() and lib.draft != old and old.read_bytes() == old_data
    assert lib.current()["source"] == str(video)
    lib.undo()
    assert lib.current()["source"] == missing
    lib.undo(True)
    assert lib.current()["source"] == str(video)
    settle(w)


def test_step_follows_output_frame_grid_from_trimmed_start(desktop, sample, tmp_path):
    lib = desktop.library
    plan = tmp_path / "trim.json"
    save(
        plan,
        dict(
            project="frame step",
            output_fps=60,
            aspect_ratio="16:9",
            clips=[dict(source=str(sample()), start=0.125, end=2.8)],
        ),
    )
    assert lib.load(plan)
    settle(desktop)
    bar = lib.transport.scrub
    assert bar.minimum() == 125
    for fps in (24, 25, 30, 50, 60, 120):
        lib.fps.setCurrentIndex(lib.fps.findData(fps))
        bar.setValue(125)
        for i in range(1, fps + 1):
            lib.step(1)
            assert bar.value() == 125 + round(1000 * i / fps)
        for _ in range(fps):
            lib.step(-1)
        assert bar.value() == 125
    bar.setValue(128)
    lib.step(1)
    assert bar.value() == 133
    bar.setValue(131)
    lib.step(-1)
    assert bar.value() == 125


def test_screen_test_is_opt_in_and_reports_fallback_and_failure(desktop, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from game_clip_master import recording
    from game_clip_master.ui import main

    w = desktop
    w.show_page("Settings")
    w.pref.save(dict(capture_encoder="h264_nvenc"))
    calls = []
    monkeypatch.setattr(
        main, "screen_source", lambda settings, fps: calls.append(settings["monitor"])
    )

    def test_source(*args):
        if len(calls) > 1:
            raise RuntimeError("Monitor disconnected")
        return dict(
            picture="dark",
            encoder="libx264",
            width=1280,
            height=720,
            captured_seconds=2,
            repeated_frames=0,
        )

    monkeypatch.setattr(recording, "check_capture", test_source)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    w.test_capture()
    assert not calls and not w.task
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    w.test_capture()
    settle(w)
    assert len(calls) == 1
    msg = w.capture_result.text()
    assert "nearly black" in msg and "CPU" in msg and "libx264" in msg
    assert w.update_pref("monitor", 1)
    assert "settings changed" in w.capture_result.text()
    w.test_capture()
    settle(w)
    assert (
        "Monitor disconnected" in w.capture_result.text()
        and "nearly black" not in w.capture_result.text()
    )
