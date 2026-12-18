"""Optional offline test using real Tiny English weights and FFmpeg's flite voice."""

import argparse
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def check(models, root):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from game_clip_master.editor import load, save
    from game_clip_master.editor.captions import sequence
    from game_clip_master.editor.speech import available
    from game_clip_master.media import FFMPEG, probe, run
    from game_clip_master.ui.captions import Captions
    from game_clip_master.ui.main import Window
    from game_clip_master.vision.models import digest

    if not available(models):
        raise RuntimeError("Prepare the speech model before this test.")
    app = QApplication.instance() or QApplication([])
    source = root / "practice.mp4"
    run(
        [
            *FFMPEG,
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:r=24:d=8",
            "-f",
            "lavfi",
            "-i",
            "flite=text='The blue team won the game. We captured the flag.':voice=slt",
            "-af",
            "adelay=800:all=1,apad",
            "-t",
            "8",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(source),
        ]
    )
    before = digest(source)
    original = root / "source.edl.json"
    save(
        original,
        dict(
            project="test",
            aspect_ratio="9:16",
            portrait_fit="fit",
            output_fps=24,
            short_side=720,
            clips=[dict(source=str(source), start=0.3, end=5.3)],
        ),
    )
    window = Window(root)
    window.pref.home = models
    editor = window.library
    window.show()
    try:
        assert editor.load(original)
        review = Captions(editor)
        review.show()

        def start():
            child = app.activeModalWidget()
            child.start_button.click()
            QTimer.singleShot(90000, child.reject)

        QTimer.singleShot(50, start)
        review.transcribe()
        text = " ".join(cue.text for cue in review.cues)
        print("Recognized", text, flush=True)
        assert "blue team" in text.casefold() and "flag" in text.casefold()
        review.search.setText("flag")
        assert review.reel.isEnabled()
        review.reel.click()
        assert editor.current()["label"] == "Caption match 1"
        editor.flush_draft()
        assert editor.load(editor.draft)
        out = root / "reel.mp4"
        editor.export(str(out))
        deadline = time.monotonic() + 120
        while window.task or editor.pending:
            app.processEvents()
            time.sleep(0.02)
            assert time.monotonic() < deadline
        assert out.exists(), window.status.text()
        media = probe(out)
        assert (media.width, media.height, media.audio) == (720, 1280, True)
        assert abs(media.duration - (editor.current()["end"] - editor.current()["start"])) < 0.08
        subs = run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-"])
        assert "flag" in subs.casefold() and digest(source) == before
        assert not list(sequence(load(original)["clips"]))
        print("Verified", media, subs)
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    with TemporaryDirectory() as temp:
        check(parser.parse_args().home.resolve(), Path(temp))
