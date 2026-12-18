from contextlib import ExitStack

import numpy as np

from ..media import LOCAL, decoded, probe
from . import Frame


class VideoFile:
    """Decode only the sampling cadence. Audio blocks share the same start and time base."""

    def __init__(self, path, fps=4, audio=False, waveform=False, *, max_width=None):
        self.media = probe(path)
        if not 2 <= fps <= 10:
            raise ValueError("Sampling must be 2–10 FPS")
        self.width, self.height = self.media.width, self.media.height
        if max_width and self.width > max_width:
            self.height = max(1, round(self.height * max_width / self.width))
            self.width = max_width
        self.fps = fps
        self.audio = audio and self.media.audio
        self.waveform = waveform

    def frames(self):
        m = self.media
        filters = f"fps={self.fps}:start_time=0:round=up"
        if self.width != m.width:
            filters += f",scale={self.width}:{self.height}:flags=fast_bilinear"
        with ExitStack() as stack:
            video = stack.enter_context(
                decoded(
                    [
                        *LOCAL,
                        "-noautorotate",
                        "-i",
                        str(m.path),
                        "-map",
                        "0:v:0",
                        "-vf",
                        filters,
                        "-pix_fmt",
                        "rgb24",
                        "-f",
                        "rawvideo",
                    ]
                )
            )
            if self.audio:
                audio = stack.enter_context(
                    decoded(
                        [
                            *LOCAL,
                            "-i",
                            str(m.path),
                            "-map",
                            "0:a:0",
                            "-af",
                            "aresample=async=1:first_pts=0",
                            "-t",
                            str(m.duration),
                            "-ac",
                            "1",
                            "-ar",
                            "16000",
                            "-f",
                            "f32le",
                        ]
                    )
                )
            size = self.width * self.height * 3
            i = 0
            history = np.empty(0, dtype=np.float32)
            while raw := video.read(size):
                if len(raw) != size:
                    raise RuntimeError("Partial RGB frame from FFmpeg")
                energy = None
                wave = None
                if self.audio:
                    count = round((i + 1) * 16000 / self.fps) - round(i * 16000 / self.fps)
                    pcm = np.frombuffer(audio.read(count * 4), dtype="<f4")
                    if pcm.size:
                        energy = min(1.0, float(np.sqrt(np.mean(pcm**2))) * 5)
                        if self.waveform:
                            history = np.concatenate([history, pcm])[-32000:]
                            wave = history
                if i / self.fps < m.duration:
                    yield Frame(
                        i / self.fps,
                        np.frombuffer(raw, np.uint8).reshape(self.height, self.width, 3),
                        energy,
                        wave,
                    )
                i += 1
            if not i:
                raise RuntimeError("No video frames decoded")
            if self.audio:
                while audio.read(65536):
                    continue
