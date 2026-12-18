import pytest

from game_clip_master.editor import save, validate
from game_clip_master.editor.render import render
from game_clip_master.media import probe


def plan(ratio="16:9"):
    return {
        "project": "match",
        "aspect_ratio": ratio,
        "output_fps": 10,
        "clips": [
            {"source": "a.mp4", "start": 0.5, "end": 1.5},
            {"source": "b.mp4", "start": 1, "end": 2},
        ],
    }


@pytest.mark.parametrize("ratio,size", [("16:9", (128, 72)), ("9:16", (72, 128))])
def test_ordered_render_with_missing_audio(sample, tmp_path, ratio, size):
    sample("a.mp4")
    sample("b.mp4", audio=False)
    edl = tmp_path / "edl.json"
    save(edl, plan(ratio))
    output = tmp_path / "final.mp4"
    assert render(edl, output, 72) == "match"
    media = probe(output)
    assert (media.width, media.height) == size and media.audio
    assert media.duration == pytest.approx(2, abs=0.08)
    with pytest.raises(ValueError, match="new"):
        render(edl, output)


@pytest.mark.parametrize(
    "change",
    [
        {"project": ""},
        {"clips": []},
        {"extra": 5},
        {"output_fps": True},
        {"output_fps": 0},
        {"aspect_ratio": "4:3"},
    ],
)
def test_invalid_edl(change):
    with pytest.raises(ValueError):
        validate(plan() | change)


@pytest.mark.parametrize(
    "change",
    [
        {"source": "https://example.org/video.mp4"},
        {"source": "//server/file.mp4"},
        {"start": 1.5},
        {"end": float("nan")},
        {"start": -1},
        {"end": float("inf")},
    ],
)
def test_invalid_clip(change):
    data = plan()
    data["clips"][0].update(change)
    with pytest.raises(ValueError):
        validate(data)
