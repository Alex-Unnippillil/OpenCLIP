"""Optional offline replay-to-package acceptance check. No downloads or user media."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def exercise(home, backend):
    from PySide6.QtWidgets import QApplication

    from game_clip_master.controls import Controls
    from game_clip_master.editor import finishing, reel, wording
    from game_clip_master.editor.captions import sequence
    from game_clip_master.editor.package import VIDEO_NAME, export_package
    from game_clip_master.editor.timeline import Timeline
    from game_clip_master.media import probe, run
    from game_clip_master.ui.sample import create_sample
    from game_clip_master.vision.models import digest

    app = QApplication.instance() or QApplication([])
    controls = Controls()
    project = Timeline(create_sample(home, controls)["edl"])
    original = Path(project.clips[0]["source"])
    before = digest(original)
    speech = [
        "We are just about ready to take off over those mountains.",
        "Look at the sun coming up over that ridge on the left.",
        "I think we should probably head back home before it gets too dark.",
    ]
    project.set_captions(
        0,
        [
            c | dict(captions=[dict(start=c["start"] + 0.2, end=c["end"] - 0.2, text=line)])
            for c, line in zip(project.clips, speech, strict=True)
        ],
    )
    picks = reel.scan(project.clips, 24, controls)
    ratings = reel.rate(project.clips, picks, 3, context="Night flight", transcript=True, **backend)
    preferred = reel.matches(project.clips, picks, 3, "Night flight", True)
    chosen = reel.choose(project.clips, picks, 3, 15, ratings, strongest=True, preferred=preferred)
    assert picks[next(iter(chosen))].label == "Night flight"
    project.replace_sequence(0, list(chosen.values()))
    cues = list(sequence(project.clips))
    drafted = wording.draft([cue.text for cue in cues], "Shorten", **backend)
    project.set_captions(0, wording.revise(project.clips, zip(cues, drafted, strict=True)))
    assert [(c.start, c.end) for c in sequence(project.clips)] == [(c.start, c.end) for c in cues]
    options = finishing.candidates(
        project.clips, "Auto", "9:16", "fit", 0, project.clips[0]["start"], controls.stop
    )
    result = finishing.suggest(
        project.clips, options, context="A glider over mountain valleys", transcript=True, **backend
    )
    cover = finishing.thumbnail(options[result["cover"]], result["headline"], "mint")
    project.finish_edit(0, result["transitions"], result["title"], result["description"])
    project.plan.update(encode_on="cpu", portrait_fit="fit")
    draft = home / "edit.json"
    project.write(draft, "9:16", 24, size=720)
    dest = home / "package"
    export_package(draft, dest, cover, controls=controls)
    assert {p.name for p in dest.iterdir()} == {
        VIDEO_NAME,
        "Thumbnail.png",
        "Captions.srt",
        "Post.txt",
    }
    out = dest / VIDEO_NAME
    media = probe(out)
    assert (media.width, media.height, media.audio, media.frames) == (
        720,
        1280,
        True,
        72 * len(chosen),
    )
    run(["ffmpeg", "-v", "error", "-xerror", "-i", str(out), "-f", "null", "-"])
    assert before == digest(original)
    print(
        json.dumps(
            dict(
                model_pick=picks[ratings.index(reel.BEST)].label,
                first_scene=picks[next(iter(chosen))].label,
                edited_captions=drafted,
                title=result["title"],
                seconds=media.duration,
                frames=media.frames,
                audio=media.audio,
                source_unchanged=True,
            )
        )
    )
    app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--gguf", type=Path, help="Trusted local instruct model")
    options.add_argument("--ollama", help="Installed local model name")
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        exercise(Path(root), dict(gguf=args.gguf, model=args.ollama or ""))


if __name__ == "__main__":
    main()
