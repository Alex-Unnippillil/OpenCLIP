import subprocess

import pytest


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
