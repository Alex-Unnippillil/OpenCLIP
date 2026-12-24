import subprocess

import pytest


@pytest.fixture(autouse=True)
def short_export_deadline(monkeypatch):
    # Synthetic cuts last only a few seconds. Report a stalled FFmpeg call
    # in its own test, before a CI job timeout discards the failure details.
    monkeypatch.setattr("game_clip_master.editor.render.ENCODE_TIMEOUT", 45)


@pytest.fixture
def sample(tmp_path):
    def create(name="source.mp4", audio=True):
        path = tmp_path / name
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=96x64:rate=10:duration=3",
        ]
        if audio:
            args += ["-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "aac"]
        subprocess.run([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
        return path

    return create
