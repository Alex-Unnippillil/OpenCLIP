"""Edit and navigate a multi-source sequence in output time."""

from bisect import bisect_right
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QSizePolicy, QSlider, QWidget

from ..editor.captions import sequence
from .widgets import box, button, row, text


class SequenceMap(QWidget):
    default_hint = "Click to seek   ·   Drag ends to trim or a cut to reorder"

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setFixedHeight(64)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Sequence in export order")
        self.setAccessibleDescription(
            "Left and Right step one frame. Up and Down select a cut. Home and End seek within it."
        )
        self.setToolTip(
            "Gold marks show detected moments. Drag a handle to trim. Escape cancels. Ctrl+wheel zooms."
        )
        self.times = []
        self.drag = None
        self.zoom = 1
        self.panel = QWidget()
        layout = box(self.panel, gap=2)
        bar = row(layout, 5)
        text(bar, "Timeline", "strong")
        # Windows fallback fonts can give this hint an oversized minimum.
        # Let it wrap inside its share of the bar, including while dragging.
        self.help = text(bar, self.default_hint, "small", True)
        self.help.setToolTip(self.default_hint)
        self.help.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.setStretchFactor(self.help, 2)
        self.pan = QSlider(Qt.Orientation.Horizontal)
        self.pan.setAccessibleName("Visible timeline range")
        self.pan.setToolTip("Pan across the sequence")
        self.pan.setMaximumWidth(210)
        self.pan.setRange(0, 0)
        self.pan.valueChanged.connect(lambda _value: self.update())
        bar.addWidget(self.pan, 1)
        self.minus = button(bar, "−", lambda: self.magnify(self.zoom // 2), "compact")
        self.factor = text(bar, "1×", "strong")
        self.plus = button(bar, "+", lambda: self.magnify(self.zoom * 2), "compact")
        self.fit = button(bar, "Fit", lambda: self.magnify(1), "compact")
        for b, title in (
            (self.minus, "Zoom out"),
            (self.plus, "Zoom in"),
            (self.fit, "Fit all cuts"),
        ):
            b.setToolTip(title)
            b.setAccessibleName(title)
            b.setStyleSheet("padding:3px 4px;")
            b.setFixedWidth(54 if b is self.fit else 34)
        layout.addWidget(self)
        self.panel.hide()

    @property
    def span(self):
        return self.times[-1] / self.zoom

    @property
    def scale(self):
        return max(1, self.width() - 4) / self.span

    @property
    def origin(self):
        return self.pan.value() / 1000

    def x(self, t):
        return 2 + round((t - self.origin) * self.scale)

    def seconds(self, x):
        return min(self.times[-1], max(0, self.origin + (x - 2) / self.scale))

    def index(self, x):
        return min(len(self.times) - 2, bisect_right(self.times, self.seconds(x)) - 1)

    def rebuild(self):
        self.cancel()
        self.times = [0.0]
        for c in self.editor.timeline.clips:
            self.times.append(self.times[-1] + (c["end"] - c["start"]))
        self.cues = list(sequence(self.editor.timeline.clips))
        self.magnify(self.zoom)

    def playhead(self):
        e = self.editor
        if not (c := e.current()) or e.list.currentRow() >= len(self.times) - 1:
            return 0
        return self.times[e.list.currentRow()] + e.transport.scrub.value() / 1000 - c["start"]

    def follow(self):
        if self.times and self.zoom > 1 and not self.drag:
            t = self.playhead()
            if not self.origin <= t < self.origin + self.span:
                self.pan.setValue(round((t - self.span * 0.2) * 1000))
        self.update()

    def magnify(self, value, anchor=None):
        if not self.times or self.drag:
            return
        t = self.playhead() if anchor is None else self.seconds(anchor)
        fraction = 0.5 if anchor is None else anchor / max(1, self.width())
        self.zoom = max(1, min(64, value))
        self.pan.setMaximum(min(2147483647, round((self.times[-1] - self.span) * 1000)))
        self.pan.setPageStep(min(2147483647, round(self.span * 1000)))
        self.pan.setSingleStep(max(1, round(self.span * 20)))
        self.pan.setValue(round((t - self.span * fraction) * 1000))
        self.pan.setVisible(self.zoom > 1)
        self.factor.setText(f"{self.zoom}×")
        self.minus.setEnabled(self.zoom > 1)
        self.fit.setEnabled(self.zoom > 1)
        self.plus.setEnabled(self.zoom < 64)
        self.update()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.magnify(
                self.zoom * 2 if event.angleDelta().y() > 0 else self.zoom // 2,
                event.position().x(),
            )
            event.accept()
        else:
            event.ignore()

    def paintEvent(self, event):
        if not self.times or not self.editor.current():
            return
        active = self.editor.list.currentRow()
        accent = QColor(self.editor.app.accent)
        gold = QColor("#ffc56a")
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = p.font()
            font.setPixelSize(self.editor.app.values["text_size"] - 1)
            p.setFont(font)
            for tick in range(6):
                t = self.origin + self.span * tick / 5
                x = self.x(t)
                p.setPen(QColor("#b8c4dc"))
                label = f"{int(t // 60):02}:{t % 60:05.2f}"
                p.drawText(
                    min(x, self.width() - p.fontMetrics().horizontalAdvance(label)), 13, label
                )
                p.fillRect(x, 16, 1, 4, QColor("#6c7890"))
            for i in range(self.index(0), self.index(self.width()) + 1):
                c = self.editor.timeline.clips[i]
                # Bound painter coordinates even at maximum zoom on wide displays.
                x = max(-16, self.x(self.times[i]))
                w = max(1, min(self.width() + 16, self.x(self.times[i + 1]) - 3) - x)
                selected = i == active
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(
                    accent.darker(270) if selected else QColor("#313552" if i % 2 else "#26334d")
                )
                p.drawRoundedRect(x, 23, w, 34, 5, 5)
                p.fillRect(x + 2, 24, max(0, w - 4), 2, accent if selected else QColor("#9b93dc"))
                if w >= 30:
                    for side in (x + 4, x + w - 6):
                        p.fillRect(side, 33, 2, 14, accent if selected else QColor("#9ca9c3"))
                    p.setPen(QColor("#f4f7ff"))
                    name = f"{i + 1:02}    " + c.get("label", Path(c["source"]).name)
                    left = max(10, x + 12)
                    p.drawText(
                        left,
                        45,
                        p.fontMetrics().elidedText(
                            name,
                            Qt.TextElideMode.ElideRight,
                            max(0, min(self.width(), x + w - 11) - left),
                        ),
                    )
                if c["start"] <= c.get("moment", -1) < c["end"]:
                    mark = self.x(self.times[i] + c["moment"] - c["start"])
                    p.fillRect(mark - 1, 18, 2, 11, gold)
                    p.fillRect(mark - 3, 18, 6, 3, gold)
                if self.drag and self.drag[1] == "move" and self.target == i:
                    p.setPen(accent)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(x, 22, w, 36, 5, 5)
            first = bisect_right(self.cues, self.origin, key=lambda cue: cue.end)
            for i in range(first, len(self.cues)):
                cue = self.cues[i]
                if cue.start >= self.origin + self.span:
                    break
                left = max(0, self.x(cue.start))
                p.fillRect(left, 59, max(1, min(self.width(), self.x(cue.end)) - left - 1), 3, gold)
            if self.hasFocus():
                p.setPen(gold)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 4, 4)
            pos = self.x(self.playhead())
            p.fillRect(pos - 1, 16, 2, 42, QColor("white"))
            p.fillRect(pos - 4, 16, 8, 4, QColor("white"))
            if self.drag and self.drag[1] in ("start", "end"):
                p.fillRect(self.line - 1, 16, 3, 45, gold)

    def hit(self, x, y):
        i = self.index(x)
        left, right = self.x(self.times[i]), self.x(self.times[i + 1]) - 3
        if not 22 <= y <= 57:
            return i, "seek"
        if right - left >= 30:
            if x - left <= 9:
                return i, "start"
            if right - x <= 9:
                return i, "end"
        return i, "move"

    def mousePressEvent(self, event):
        if not self.times or event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        i, mode = self.hit(x, event.position().y())
        self.editor.transport.pause(False)
        self.drag = (i, mode, x)
        self.target = i
        self.line = round(x)
        self.update()

    def bounds(self, x):
        i, mode, origin = self.drag
        c = self.editor.timeline.clips[i]
        fps = self.editor.fps.currentData()
        delta = (x - origin) / self.scale
        if self.editor.app.values["snap_frames"]:
            delta = round(delta * fps) / fps
        start, end = c["start"], c["end"]
        if mode == "start":
            start = max(0, min(end - 1 / fps, start + delta))
        else:
            limit = self.editor.durations.get(c["source"], end)
            end = min(limit, max(start + 1 / fps, end + delta))
        return start, end

    def mouseMoveEvent(self, event):
        if not self.times:
            return
        x = event.position().x()
        if not self.drag:
            _, mode = self.hit(x, event.position().y())
            self.setCursor(
                {
                    "start": Qt.CursorShape.SizeHorCursor,
                    "end": Qt.CursorShape.SizeHorCursor,
                    "move": Qt.CursorShape.OpenHandCursor,
                    "seek": Qt.CursorShape.PointingHandCursor,
                }[mode]
            )
            return
        i, mode, _ = self.drag
        self.target = self.index(x)
        if mode in ("start", "end"):
            start, end = self.bounds(x)
            self.help.setText(f"In {start:.3f}    Out {end:.3f}    ·    {end - start:.2f} s")
            c = self.editor.timeline.clips[i]
            self.line = self.x(self.times[i] - c["start"] + (start if mode == "start" else end))
        elif mode == "move":
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.help.setText(f"Move cut {i + 1} to position {self.target + 1}   ·   Esc cancels")
        self.update()

    def cancel(self):
        self.drag = None
        self.help.setText(self.default_hint)
        self.unsetCursor()
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        e = self.editor
        if key == Qt.Key.Key_Escape and self.drag:
            self.cancel()
        elif self.drag or not e.current() or event.modifiers() != Qt.KeyboardModifier.NoModifier:
            super().keyPressEvent(event)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            e.step(-1 if key == Qt.Key.Key_Left else 1)
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            dest = e.list.currentRow() + (-1 if key == Qt.Key.Key_Up else 1)
            if 0 <= dest < e.list.count():
                e.list.setCurrentRow(dest)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            bar = e.transport.scrub
            bar.setValue(bar.minimum() if key == Qt.Key.Key_Home else bar.maximum())
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        if not self.drag or event.button() != Qt.MouseButton.LeftButton:
            return
        i, mode, origin = self.drag
        x = event.position().x()
        dest = self.index(x)
        e = self.editor
        try:
            if mode in ("start", "end") and abs(x - origin) >= 2:
                start, end = self.bounds(x)
                if end - start < 1 / e.fps.currentData() - 1e-7:
                    raise ValueError("Keep at least one frame in the cut.")
                e.timeline.trim(i, start, end)
                e.rebuild(
                    i,
                    round(
                        (start if mode == "start" else max(start, end - 1 / e.fps.currentData()))
                        * 1000
                    ),
                )
            elif (
                mode == "move" and i != dest and abs(x - origin) >= QApplication.startDragDistance()
            ):
                e.rebuild(e.timeline.move(i, dest - i))
            else:
                pos = round(
                    1000 * (e.timeline.clips[dest]["start"] + self.seconds(x) - self.times[dest])
                )
                if e.list.currentRow() == dest:
                    e.transport.seek(pos)
                else:
                    e.new_position = pos
                    e.list.setCurrentRow(dest)
        except ValueError as exc:
            e.app.status.setText(str(exc))
        finally:
            self.cancel()
