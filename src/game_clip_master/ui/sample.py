"""Render a short original flight sequence for exploring the editor without capture."""

import math
import random
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from uuid import uuid4

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient

from ..media import FFMPEG, local_path, probe
from ..moments import publish
from ..processes import start_tool
from .art import gradient, poly

SKIES = [
    ("#223569", "#8d77c7", "#ffd69a", "#784378", "#312959", "#151735"),
    ("#34194f", "#db477b", "#ffab51", "#932e5c", "#49194d", "#220f33"),
    ("#030d33", "#0b417a", "#69f8dd", "#25648e", "#112f5c", "#081735"),
]
NAMES = ("First light", "Solar crossing", "Night flight")


def frame(index):
    scene = index // 96
    t = (index % 96) / 24
    top, middle, sky, far, near, front = SKIES[scene]
    img = QImage(960, 540, QImage.Format.Format_RGB32)
    with QPainter(img) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(0, 0, 960, 540, gradient(0, 0, 0, 350, [top, middle, sky]))
        p.setPen(Qt.PenStyle.NoPen)
        rng = random.Random(35)
        for i in range(145):
            x, y = rng.randrange(960), rng.randrange(265)
            p.fillRect(x, y, 2, 2, QColor(255, 253, 230, int(95 + 85 * math.sin(t * 2 + i))))
        sx, sy = (665 - 10 * t, 207 - 7 * t) if scene != 2 else (266 - 9 * t, 135)
        halo = QRadialGradient(sx, sy, 232)
        halo.setColorAt(0, QColor("#eefff2a0"))
        halo.setColorAt(1, QColor("#00fff2a0"))
        p.fillRect(0, 0, 960, 450, halo)
        p.setBrush(QColor("#fff1ae" if scene != 2 else "#e0fbff"))
        radius = (80, 126, 48)[scene]
        p.drawEllipse(QPointF(sx, sy), radius, radius)
        # The three ridgelines and nearby trees move at different apparent speeds.
        for z, color in enumerate((far, near, front)):
            layer = random.Random(81 + z + scene * 4)
            x = -100 - (12, 38, 105)[z] * t
            while x < 985:
                width = layer.randint(145, 380)
                peak = x + width * layer.uniform(0.35, 0.65)
                y = layer.randint(143, 271) + z * 89
                poly(
                    p,
                    color,
                    [
                        (x - 70, 450 + z * 45),
                        (peak, y),
                        (x + width + 80, 450 + z * 45),
                        (x + width + 80, 540),
                        (x - 70, 540),
                    ],
                )
                poly(
                    p,
                    ("#45fff1b0" if scene != 2 else "#4569ffe3"),
                    [
                        (peak, y),
                        (peak + 53, y + 58),
                        (peak + 22, y + 41),
                        (peak + 4, y + 32),
                        (peak + 4, y + 16),
                        (peak - 30, y + 40),
                    ],
                )
                x += width * 0.73
        for i in range(75):
            x = (i * 37 - t * 166) % 1120 - 80
            h = rng.uniform(30, 165)
            for dy in (0, 0.22, 0.44):
                y = 526 - h + h * dy
                poly(
                    p,
                    "#0a1026",
                    [(x, y), (x - h * 0.19, y + h * 0.68), (x + h * 0.19, y + h * 0.68)],
                )

        # A small banked glider flies through the valley with twin exhaust trails.
        def center(sec):
            return 325 + 62 * sec, 247 - 53 * math.sin(1.45 * sec + scene * 0.55)

        x, y = center(t)
        for offset in (-8, 8):
            for j in range(34):
                p.setPen(QPen(QColor(106, 255, 244, 180 - j * 5), 4 - j * 0.08))
                a = center(t - j * 0.022)
                b = center(t - (j + 1) * 0.022)
                p.drawLine(
                    QPointF(a[0] - 45 - j * 11, a[1] + offset),
                    QPointF(b[0] - 56 - j * 11, b[1] + offset),
                )
        p.translate(x, y)
        p.rotate(-10 * math.cos(1.45 * t + scene * 0.55))
        p.scale(1.0 + 0.2 * scene, 1.0 + 0.2 * scene)
        poly(p, "#141833", [(-57, -33), (3, -10), (45, -7), (79, 4), (7, 16), (-55, 39), (-33, 2)])
        poly(p, "#969bff", [(-57, -33), (9, -5), (-32, 3)])
        poly(p, "#fff4ce", [(-28, 0), (25, -12), (79, 4), (12, 4)])
        poly(p, "#23274d", [(5, -5), (22, -10), (43, -5)])
        poly(p, "#68fff0", [(-55, 39), (-22, 9), (32, 5)])
        poly(p, "#70ffe0", [(-61, 0), (-28, -6), (-28, 8)])
    return bytes(img.constBits())


def create_sample(home, controls):
    root = local_path(home) / "samples"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / f"Skyline-{uuid4().hex[:10]}.mp4"
    with TemporaryDirectory(dir=root) as folder, TemporaryFile() as log:
        temp = local_path(folder) / "flight.mp4"
        args = [
            *FFMPEG,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgra",
            "-s",
            "960x540",
            "-framerate",
            "24",
            "-i",
            "pipe:0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:duration=12",
            "-af",
            "volume=0.25,tremolo=f=2:d=0.7,afade=t=in:d=1,afade=t=out:st=11:d=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            str(temp),
        ]
        with start_tool(args, stdin=subprocess.PIPE, stderr=log) as proc:
            try:
                for i in range(288):
                    if controls.stop.is_set():
                        raise InterruptedError("Sample creation cancelled.")
                    proc.stdin.write(frame(i))
                    if i % 12 == 0:
                        controls.report(i, 288, 0)
                proc.stdin.close()
                if proc.wait(timeout=60):
                    log.seek(0)
                    raise RuntimeError(log.read().decode(errors="replace")[-600:])
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        probe(temp)
        temp.rename(dest)
    clips = [
        dict(source=str(dest.resolve()), start=4 * i, end=4 * i + 4, moment=i * 4 + 2, label=label)
        for i, label in enumerate(NAMES)
    ]
    return publish(home, "Skyline demo", clips)
