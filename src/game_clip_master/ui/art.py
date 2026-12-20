"""Original scalable icons and dusk landscape artwork drawn entirely in Qt."""

import math
import random

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QPushButton, QSizePolicy

from ..styles import STYLES

MINT = "#6be5cc"
PATHS = {
    "Capture": "M4 4h16v16H4z M8 4v16 M16 4v16 M4 9h4m8 0h4M4 15h4m8 0h4",
    "Game events": "M7 6h10c3 0 4 4 5 11 0 3-3 3-5 0l-2-2H9l-2 2C5 20 2 20 2 17 3 10 4 6 7 6z M8 9v5m-2.5-2.5h5 M15 12h.3m2.5-2h.3",
    "Clip library": "M3 7h18v14H3z M6 3h12 M10 11l5 3-5 3z",
    "Editor": "M3 5h18M3 12h18M3 19h18M8 2v6m8 1v6M6 16v6",
    "Settings": "M12 3a9 9 0 1 1-.01 0M12 8a4 4 0 1 1-.01 0 M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
    "System": "M2 12h5l3-8 4 16 3-8h5",
    "import": "M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6",
    "folder": "M2 5h8l2 3h10l-2 12H3z",
    "timer": "M12 5a8 8 0 1 1-.01 0M9 2h6M12 8v5l3 1",
    "dot": "M12 6a6 6 0 1 1-.01 0",
    "recording": "M12 2a10 10 0 1 1-.01 0M12 6a6 6 0 1 1-.01 0M12 8a4 4 0 1 1-.01 0",
    "tray": "M4 18h16v3H4zM12 3v11m-5-5 5 5 5-5",
    "replay": "M3 11a9 9 0 1 1 3 8M3 4v7h7M12 8v5l3 2",
    "undo": "M9 4 3 10l6 6M3 10h11a6 6 0 0 1 6 6v3",
    "redo": "m15 4 6 6-6 6M21 10H10a6 6 0 0 0-6 6v3",
    "plus": "M12 4v16M4 12h16",
    "check": "M4 13l5 5L20 6",
    "down": "M5 9l7 7 7-7",
    "bolt": "M14 2 4 14h7l-1 8 10-12h-7z",
    "share": "M12 15V3M7 8l5-5 5 5M4 14v6h16v-6",
    "play": "M6 4l13 8L6 20z",
    "arrow": "M5 12h14m-6-6 6 6-6 6",
    "clock": "M12 3a9 9 0 1 1-.01 0M12 7v6l4 2",
    "shield": "M12 2 4 5v7q0 6 8 10 8-4 8-10V5zM8 11l3 3 5-5",
}


def icon(name, color="#b3bfd5", size=20):
    if name == "brand":
        paths = f'<path fill="{MINT}" d="M2 4h12L4 20H0l7-11H2z"/><path fill="#ab9aff" d="M17 4h6l-7 11h6l-3 5H7z"/>'
    else:
        paths = (
            f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.8" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    QSvgRenderer(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{paths}</svg>'.encode()
    ).render(p)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def gradient(x, y, X, Y, colors):
    g = QLinearGradient(x, y, X, Y)
    for i, c in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), QColor(c))
    return g


def poly(p, color, pts):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([QPointF(*a) for a in pts]))


def landscape(p):
    """A violet mountain pass with a split sun, distant peaks, lake and pines."""
    rng = random.Random(936)
    p.fillRect(
        0,
        0,
        1000,
        240,
        gradient(0, 0, 0, 240, ["#181c42", "#6742a0", "#fa887c", "#442e66", "#131a35"]),
    )
    for _ in range(110):
        x, y = rng.randrange(380, 996), rng.randrange(108)
        p.fillRect(x, y, rng.choice([1, 1, 2]), 1, QColor(240, 240, 255, rng.randrange(50, 210)))
    glow = QRadialGradient(789, 108, 170)
    glow.setColorAt(0, QColor("#ffb85c"))
    glow.setColorAt(1, QColor(248, 115, 124, 0))
    p.fillRect(600, 0, 370, 220, glow)
    p.save()
    path = QPainterPath()
    path.addEllipse(QPointF(789, 110), 69, 69)
    p.setClipPath(path)
    p.fillRect(715, 36, 149, 155, gradient(0, 40, 0, 160, ["#fff4be", "#ffba7a", "#fe7788"]))
    for i in range(6):
        p.fillRect(715, 101 + i * 9, 149, i + 1, QColor("#f48487"))
    p.restore()
    for _ in range(26):
        x, y = rng.randint(400, 960), rng.randint(27, 129)
        poly(p, "#44ffc5bb", [(x, y), (x + rng.randint(18, 95), y), (x + 25, y + 1.7)])
    for x, y in [(653, 49), (903, 21), (582, 86)]:
        poly(p, "#cebdea", [(x, y), (x + 48, y - 15), (x + 1, y + 1.7)])
    for offset, base, tint, shade in [
        (0, 149, "#845597", "#ffacaa"),
        (35, 163, "#503a80", "#b97da6"),
        (82, 178, "#332b63", "#8b5b9a"),
    ]:
        x = 325 + offset
        while x < 1050:
            mid = x + rng.randint(36, 91)
            right = mid + rng.randint(45, 101)
            h = base - (rng.randint(15, 44) if abs(mid - 790) < 94 else rng.randint(40, 99))
            poly(
                p,
                tint,
                [(x, base), (mid - 20, h + 14), (mid, h), (mid + 18, h + 17), (right, base)],
            )
            direction = 1 if mid < 790 else -1
            poly(
                p,
                shade,
                [
                    (mid, h),
                    (mid + direction * 26, h + 23),
                    (mid + direction * 11, h + 18),
                    (mid + direction * 18, h + 27),
                    (mid + direction * 5, h + 15),
                ],
            )
            x = right - 24
    p.fillRect(400, 177, 600, 63, gradient(0, 177, 0, 240, ["#bb77ab", "#563784", "#1c203d"]))
    for _ in range(145):
        x, y = rng.randrange(500, 990), rng.randrange(177, 240)
        p.fillRect(
            x, y, rng.randrange(1, 44), 1, QColor("#bdffa098" if abs(x - 780) < 35 else "#99533479")
        )
    for point, direction in [(739, -1), (824, 1)]:

        def bank(x, point=point):
            return 213 - abs(point - x) * 0.54 + 5 * math.sin(x * 0.066)

        edge = [(x, bank(x)) for x in range(point, point + direction * 390, direction * 6)]
        poly(p, "#10152c", edge + [(edge[-1][0], 250), (point, 250)])
        for _ in range(92):
            x = point + direction * rng.random() * 325
            y = bank(x) + 4
            h = (abs(x - point) * 0.43 + 12) * rng.uniform(0.19, 1.1)
            for dy, width in [(1, 0.10), (0.82, 0.15), (0.6, 0.2)]:
                poly(
                    p,
                    "#10152c",
                    [
                        (x, y - h * dy),
                        (x - width * h, y - h * (dy - 0.62)),
                        (x + width * h, y - h * (dy - 0.62)),
                    ],
                )
    p.fillRect(
        0,
        0,
        700,
        240,
        gradient(
            0, 0, 700, 0, ["#181f35", "#181f35", "#1c2139", "#ec212441", "#801d2440", "#00152232"]
        ),
    )


class Hero(QFrame):
    # Redrawing status, controls or OBS stats should never rebuild the landscape.
    _cached_size = None

    def paintEvent(self, event):
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr)
        if self._cached_size != key:
            self._background = QPixmap(self.size() * dpr)
            self._background.setDevicePixelRatio(dpr)
            self._background.fill(Qt.GlobalColor.transparent)
            with QPainter(self._background) as p:
                self._paint_background(p)
            self._cached_size = key
        with QPainter(self) as p:
            p.drawPixmap(0, 0, self._background)

    def _paint_background(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(self.rect().toRectF().adjusted(1, 1, -1, -1), 16, 16)
        p.setClipPath(shape)
        p.fillRect(self.rect(), QColor("#181f35"))
        p.save()
        scale = self.height() / 240
        # Snap the left edge to a device pixel so the gradient has no seam.
        p.translate(round(self.width() - 1000 * scale), 0)
        p.scale(scale, scale)
        landscape(p)
        p.restore()
        p.setPen(QPen(QColor("#504673"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)


PALETTES = [
    ("#265779", "#74ead0", "#ecffdf", "#1c3952"),
    ("#912642", "#fc834c", "#ffda62", "#691f39"),
    ("#4f44aa", "#ff7aad", "#fff596", "#472369"),
    ("#4042a6", "#ff95bd", "#fef1bc", "#36215f"),
    ("#26196a", "#4d8ce3", "#98f7ff", "#2c2875"),
    ("#876bb9", "#ffb9c0", "#fff8ed", "#725f9f"),
    ("#30144c", "#e52e86", "#ffac3d", "#241438"),
    ("#092946", "#11705d", "#35efaa", "#102537"),
]


class StyleTile(QPushButton):
    accent = MINT

    def __init__(self, name, choose):
        super().__init__()
        self.name = name
        self.index = list(STYLES).index(name)
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setToolTip("Natural color" if name == "Auto" else name + " export filter")
        self.setFixedHeight(82)
        self.setMinimumWidth(62)
        # Eight equal columns should shrink before the page needs a scroll bar.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: choose(name))

    def minimumSizeHint(self):
        return QSize(62, 82)

    def sizeHint(self):
        return self.minimumSizeHint()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        c1, c2, c3, c4 = PALETTES[self.index]
        i = self.index
        box = QRectF(2, 3, w - 4, 53)
        shape = QPainterPath()
        shape.addRoundedRect(box, 9, 9)
        p.save()
        p.setClipPath(shape)
        p.fillRect(self.rect(), gradient(0, 0, 0, 55, [c1, c2, c3]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c3))
        p.drawEllipse(QPointF(w * 0.58, 29), 14, 14)
        rng = random.Random(410 + i)
        if i == 1:
            for x in range(24):
                a = rng.randrange(w)
                poly(p, c2 if x % 2 else c3, [(a, 60), (a + 27, rng.randint(-4, 41)), (a + 9, 55)])
        elif i == 2:
            for _ in range(25):
                p.setBrush(QColor(rng.choice([c1, c2, c3, c4])))
                p.drawEllipse(
                    QPointF(rng.random() * w, rng.random() * 50),
                    rng.randint(2, 7),
                    rng.randint(2, 5),
                )
        elif i == 4:
            for _ in range(5):
                x = rng.randrange(w)
                poly(
                    p, c3, [(x, 0), (x - 16, 24), (x - 5, 21), (x - 20, 54), (x, 18), (x - 10, 20)]
                )
        elif i == 5:
            for _ in range(21):
                p.setBrush(QColor(255, 247, 250, rng.randint(50, 180)))
                p.drawEllipse(QPointF(rng.random() * w, rng.randint(20, 56)), 10, 10)
        elif i == 7:
            p.fillRect(self.rect(), QColor(c4))
            for x in range(6, w, 6):
                for y in range(3, rng.randint(12, 65), 5):
                    p.fillRect(x, y, 3, 3, QColor(rng.choice([c1, c2, c3])))
        else:
            if i == 6:
                for y in range(27, 54, 4):
                    p.fillRect(0, y, w, 2, QColor(c2))
            poly(
                p,
                c4,
                [
                    (0, 25),
                    (w * 0.18, 37),
                    (w * 0.36, 22),
                    (w * 0.67, 43),
                    (w, 20),
                    (w, 60),
                    (0, 60),
                ],
            )
            poly(
                p,
                "#16162f",
                [
                    (0, 46),
                    (w * 0.22, 34),
                    (w * 0.55, 49),
                    (w * 0.78, 39),
                    (w, 44),
                    (w, 60),
                    (0, 60),
                ],
            )
            if i == 3:
                for _ in range(15):
                    p.setBrush(QColor("#ffbee7"))
                    p.drawEllipse(QPointF(rng.randrange(w), rng.randrange(60)), 3, 1.6)
        p.restore()
        active = self.isChecked()
        if active or self.underMouse() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(self.accent if active else "#dee6fa"), 2))
            p.drawRoundedRect(box, 9, 9)
        if active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.accent))
            p.drawEllipse(QPointF(w - 14, 15), 8, 8)
            icon("check", "#11202a", 13).paint(p, w - 20, 9, 12, 12)
        p.setPen(QColor(self.accent if active else "#cdd2e4"))
        p.drawText(QRectF(0, 58, w, 24), Qt.AlignmentFlag.AlignCenter, self.name)
        p.end()
