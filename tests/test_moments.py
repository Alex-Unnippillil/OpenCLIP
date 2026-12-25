import json
from pathlib import Path

import pytest

from game_clip_master import cli, moments
from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.editor.render import render
from game_clip_master.media import probe
from game_clip_master.storage import Store


def metadata(root, name="source.mp4", timestamp=1200):
    file = root / "videoInfo.json"
    file.write_text(
        json.dumps(
            {
                "small_videos": {
                    "path": "https://ignored.invalid",
                    "videos": [
                        {
                            "file_name": name,
                            "highlights": [
                                {"event": 5, "timestamp": timestamp},
                                {"event": 0, "timestamp": 0},
                                {"event": 0, "timestamp": 0},
                                {"event": 94, "timestamp": timestamp},
                            ],
                        }
                    ],
                }
            }
        ),
        encoding="utf-8-sig",
    )
    return file


def test_legion_to_mp4(sample, tmp_path, capsys):
    video = sample()
    before = video.read_bytes()
    path = metadata(tmp_path)
    assert (
        cli.main(
            [
                "import-legion",
                str(path),
                str(tmp_path),
                "--unit",
                "ms",
                "--seconds",
                "1",
                "--home",
                str(tmp_path),
            ]
        )
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    plan = load(data["edl"])
    assert [c["label"] for c in plan["clips"]] == ["Elimination", "Victory", "Event 94"]
    assert plan["clips"][1]["moment"] == 1.2
    assert plan["clips"][0]["start"] == 0
    with Store(tmp_path) as store:
        assert len(store.library()) == 3
        assert store.details(data["session"])["events"][0]["score"] is None
    path = tmp_path / "out.mp4"
    render(data["edl"], path, 72)
    assert probe(path).duration == pytest.approx(3, abs=0.06)
    assert video.read_bytes() == before


@pytest.mark.parametrize(
    "name",
    [
        "../source.mp4",
        "a\\source.mp4",
        "//server/share.mp4",
        "file:other.mp4",
        "http://x.mp4",
        "",
        1,
        "X:\\a.mp4",
        "file.ps1",
    ],
)
def test_never_follow_metadata_paths(name, tmp_path):
    with pytest.raises(ValueError):
        moments.import_events(metadata(tmp_path, name), tmp_path, tmp_path, unit="ms")
    assert not (tmp_path / "sessions").exists()


@pytest.mark.parametrize("value", [3, -1, True, "2", float("nan"), float("inf")])
def test_bad_events_leave_no_partial_session(sample, tmp_path, value):
    sample()
    with pytest.raises(ValueError):
        moments.import_events(metadata(tmp_path, timestamp=value), tmp_path, tmp_path, unit="s")
    assert not (tmp_path / "sessions").exists()


def test_repeated_sources_are_probed_once_and_final_cancellation_is_respected(
    tmp_path, sample, monkeypatch
):
    video = sample()
    path = metadata(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    data["small_videos"]["videos"] *= 3
    path.write_text(json.dumps(data), encoding="utf-8")
    calls = []

    def inspect(source):
        calls.append(source)
        return probe(source)

    monkeypatch.setattr(moments, "probe", inspect)
    controls = Controls(lambda *_: controls.stop.set() if len(ticks) == 2 else ticks.append(1))
    ticks = []
    with pytest.raises(InterruptedError):
        moments.import_events(path, tmp_path, tmp_path, unit="ms", controls=controls)
    assert calls == [video.resolve()]
    assert not (tmp_path / "sessions").exists()


def test_batch_import_commits_once_and_rolls_back_bad_rows(tmp_path):
    with Store(tmp_path) as store:
        store.start("Bulk import")
        queries = []
        store.db.set_trace_callback(queries.append)
        clip = dict(moment=0.5, label="Goal", start=0, end=1, source="test.mp4")
        store.import_clips([clip] * 100)
        assert queries.count("COMMIT") == 1
        with pytest.raises(KeyError):
            store.import_clips([clip, {}])
        assert len(store.details(store.session)["events"]) == 100


def test_rank_activity_and_cancel(tmp_path, sample):
    source = sample(audio=False)
    result = moments.highlights(source, tmp_path, count=3, seconds=1)
    assert result["events"] >= 1
    clips = load(result["edl"])["clips"]
    assert all(c["label"] == "Motion peak" and c["score"] > 0 for c in clips)
    assert all(a["end"] <= b["start"] for a, b in zip(clips, clips[1:], strict=False))
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError):
        moments.highlights(source, tmp_path, controls=controls)
    with pytest.raises(ValueError, match="model"):
        moments.highlights(source, tmp_path, query="victory")
    with pytest.raises(ValueError, match="missing"):
        moments.highlights(source, tmp_path, engine="openclip")
    with Store(tmp_path) as store:
        assert len(store.history()) == 1


def test_prompt_rank_and_no_overlap(tmp_path, sample, monkeypatch):
    class Encoder:
        def __init__(self, device, name, weights, checkpoint, prompts):
            assert device == "cpu" and prompts[0] == "a glowing finish line"
            assert len(prompts) == 3 and Path(checkpoint).name == "test"
            self.scores = iter([0.8, 0.1, 0.9, 1.0, 0.1, 0.2])

        def score(self, rgb):
            return next(self.scores), "finish"

    monkeypatch.setattr(moments, "OpenCLIP", Encoder)
    monkeypatch.setattr(moments, "resolve", lambda *a: {"path": "test"})
    result = moments.highlights(
        sample(), tmp_path, engine="mobileclip2", query="a glowing finish line", count=1, seconds=1
    )
    (clip,) = load(result["edl"])["clips"]
    assert clip["label"] == "finish" and clip["moment"] == 1.5
    assert clip["end"] - clip["start"] == pytest.approx(1)
