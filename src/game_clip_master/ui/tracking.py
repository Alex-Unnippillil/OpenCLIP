"""Select a subject in source coordinates without opening an external player."""

from threading import Event

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QLabel

from ..editor.camera import first_frame, track
from .widgets import box, button, row, text


class FocusFrame(QLabel):
    selected = Signal()

    def __init__(self):
        super().__init__("Loading the first frame…")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.target = None
        self.setFixedSize(600, 320)

    def display(self, frame):
        h, w, _ = frame.shape
        image = QImage(frame.data, w, h, 3 * w, QImage.Format.Format_RGB888)
        pix = QPixmap.fromImage(image).scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setFixedSize(pix.size())
        self.setPixmap(pix)

    def mousePressEvent(self, event):
        if not self.pixmap().isNull() and self.isEnabled():
            p = event.position()
            self.target = (p.x() / self.width(), p.y() / self.height())
            self.selected.emit()
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.target is None:
            return
        x, y = self.target
        mid = QPointF(x * self.width(), y * self.height())
        view = self.height() * 9 / 16
        left = max(0, min(self.width() - view, mid.x() - view / 2))
        with QPainter(self) as painter:
            shade = QColor(0, 0, 0, 135)
            painter.fillRect(QRectF(0, 0, left, self.height()), shade)
            painter.fillRect(
                QRectF(left + view, 0, self.width() - left - view, self.height()), shade
            )
            painter.setPen(QPen(QColor("#4ce4c2"), 2))
            painter.drawRect(QRectF(left, 1, view, self.height() - 2))
            painter.drawEllipse(mid, 12, 12)
            painter.drawEllipse(mid, 2, 2)


class TrackDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.setWindowTitle("Vertical framing")
        self.setFixedWidth(642)
        self.editor = editor
        self.clip = editor.current().copy()
        self.stop = Event()
        self.points = self.clip.get("track")
        form = box(self, pad=18, gap=9)
        text(form, "Follow a subject in 9:16", "headline")
        text(
            form,
            "Click a distinct feature in the first frame. Choose a face, logo or player with a clear outline.",
            "sub",
            True,
        )
        self.frame = FocusFrame()
        form.addWidget(self.frame, 0, Qt.AlignmentFlag.AlignCenter)
        self.note = text(
            form,
            "Tracked cuts will follow their subjects. Other cuts use a center crop.",
            "small",
            True,
        )
        bar = row(form)
        self.clear = button(bar, "Remove track", self.remove, "compact")
        self.clear.setEnabled(bool(self.points))
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        self.go = button(bar, "Analyze", self.analyze, "compact", "bolt")
        self.go.setEnabled(False)
        self.apply = button(bar, "Apply 9:16", self.accept, "primary")
        self.apply.setEnabled(bool(self.points))
        self.frame.selected.connect(lambda: self.apply.setEnabled(False))
        self.timer = QTimer(self, interval=80)
        self.finished.connect(self.timer.stop)
        self.finished.connect(self.stop.set)
        self.timer.timeout.connect(self.poll)
        self.task = editor.app.executor.submit(first_frame, self.clip)
        self.loading = True
        self.timer.start()

    def remove(self):
        self.points = None
        self.accept()

    def analyze(self):
        if not self.frame.target:
            self.note.setText("Click the subject in the image first.")
            return
        self.loading = False
        self.go.setEnabled(False)
        self.apply.setEnabled(False)
        self.frame.setEnabled(False)
        self.note.setText("Following the subject locally…")
        self.task = self.editor.app.executor.submit(track, self.clip, self.frame.target, self.stop)
        self.timer.start()

    def poll(self):
        if not self.task.done():
            return
        self.timer.stop()
        self.frame.setEnabled(True)
        try:
            if self.loading:
                self.frame.display(self.task.result())
            else:
                self.points, held, count = self.task.result()
                self.note.setText(
                    f"Held position on {held} of {count} samples. Apply and use Preview to check the result."
                )
            self.go.setEnabled(True)
            self.apply.setEnabled(bool(self.points))
        except Exception as exc:
            self.note.setText(str(exc)[:175])
            self.go.setEnabled(not self.loading)
