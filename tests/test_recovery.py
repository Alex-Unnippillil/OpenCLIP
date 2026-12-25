"""Offline recovery keeps the edit list and each original recording intact."""

from threading import Event

import pytest

from game_clip_master.editor import save
from game_clip_master.editor.recovery import (
    RecordingError,
    drafts_in,
    match_folder,
    missing_recordings,
    repaired_clips,
    verify_recordings,
)


def test_draft_scan_handles_old_edits_unavailable_sources_and_bad_json(tmp_path, sample):
    folder = tmp_path / "drafts"
    folder.mkdir()
    video = sample()
    (folder / "invalid.edl.json").write_text("{", encoding="utf-8")
    missing = folder / "lost.edl.json"
    plan = dict(
        project="draft",
        output_fps=60,
        aspect_ratio="9:16",
        clips=[dict(source="../lost.mp4", start=1, end=2)],
    )
    save(missing, plan)
    for i in range(12):
        save(
            folder / f"{i}.edl.json",
            plan | dict(title=f"Clip {i}", clips=[dict(source=str(video), start=0, end=1)]),
        )
    result = list(drafts_in(tmp_path))
    assert len(result) == 13
    unavailable = [d for d in result if d.missing]
    assert len(unavailable) == 1
    assert unavailable[0].path == missing and unavailable[0].names == ("lost.mp4",)
    stop = Event()
    stop.set()
    assert not list(drafts_in(tmp_path, stop))


def test_matching_requires_distinct_unambiguous_local_videos(tmp_path, sample):
    folder = tmp_path / "moved"
    folder.mkdir()
    target = sample("moved/goal.mp4")
    other = sample("moved/same.mp4")
    names = [
        str(tmp_path / d) for d in ("old/goal.mp4", "first/same.mp4", "second/same.mp4", "no.mp4")
    ]
    assert match_folder(names, folder) == {names[0]: str(target)}
    with pytest.raises(ValueError, match="local"):
        match_folder(names, "https://example.org/files")
    with pytest.raises(RecordingError, match="distinct"):
        verify_recordings(dict.fromkeys(names[1:3], 2), dict.fromkeys(names[1:3], other), Event())
    with pytest.raises(RecordingError, match="local recording"):
        verify_recordings({names[0]: 1}, {names[0]: "https://example.org/video.mp4"}, Event())


def test_validate_latest_out_point_before_replacing_repeated_clips(tmp_path, sample):
    video = sample()
    old = str(tmp_path / "absent.mp4")
    clips = [
        dict(source=old, start=3, end=4),
        dict(source=old, start=0, end=1, label="Earlier", moment=0.5),
    ]
    required = missing_recordings(clips)
    assert required == {old: 4}
    with pytest.raises(RecordingError, match="4.000") as exc:
        verify_recordings(required, {old: video}, Event())
    assert exc.value.source == old
    clips[0].update(start=2, end=3)
    checked = verify_recordings(missing_recordings(clips), {old: video}, Event())
    new = repaired_clips(clips, checked)
    assert all(c["source"] == str(video) for c in new)
    assert new[1]["moment"] == 0.5 and new[1]["label"] == "Earlier"
    assert all(c["source"] == old for c in clips)


def test_relink_cancellation_does_not_publish_partial_results(tmp_path, sample, monkeypatch):
    from game_clip_master.editor import recovery

    stop = Event()
    source = str(tmp_path / "lost.mp4")
    path = sample()
    original_probe = recovery.probe

    def late_cancel(path):
        value = original_probe(path)
        stop.set()
        return value

    monkeypatch.setattr(recovery, "probe", late_cancel)
    with pytest.raises(InterruptedError):
        verify_recordings({source: 2}, {source: path}, stop)
