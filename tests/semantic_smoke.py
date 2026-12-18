"""Optional real-weight check. Pass the home containing a prepared MobileCLIP2 receipt."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def check(models, device, root):
    from PySide6.QtWidgets import QApplication

    from game_clip_master.controls import Controls
    from game_clip_master.editor import load
    from game_clip_master.editor.render import render
    from game_clip_master.media import probe
    from game_clip_master.moments import highlights
    from game_clip_master.ui.sample import create_sample
    from game_clip_master.vision.models import digest

    app = QApplication.instance() or QApplication([])
    source = Path(load(create_sample(root, Controls())["edl"])["clips"][0]["source"])
    before = digest(source)
    for label, query, start in [
        ("moon", "a dark blue night sky with a bright moon above the mountains", 8),
        ("sun", "a large yellow sun rising above red and orange mountains", 4),
    ]:
        result = highlights(
            source,
            root,
            engine="mobileclip2",
            query=query,
            count=1,
            seconds=3,
            model_home=models,
            device=device,
        )
        (cut,) = load(result["edl"])["clips"]
        out = root / f"{label}.mp4"
        render(result["edl"], out, 720)
        media = probe(out)
        print(label, cut["start"], cut["end"], "duration", media.duration, "audio", media.audio)
        assert start <= cut["start"] and cut["end"] <= start + 4, cut
        assert media.audio and abs(media.duration - 3) < 0.05
    assert before == digest(source)
    app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--home", required=True, type=Path, help="Folder with models/mobileclip2.json"
    )
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        check(args.home, args.device, Path(folder))
