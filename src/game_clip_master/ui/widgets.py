from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .art import MINT, icon

CSS = """
QWidget { color:#f2f5fc; font-size:13px; }
QMainWindow, QDialog, #body {background:#0e111a;}
QLabel {background:transparent;}
QFrame#rail {background:#121620; border-right:1px solid #242938;}
QFrame#panel {background:#171c28; border:1px solid #292f40; border-radius:14px;}
QFrame#divider {background:#2a3040;}
QProgressBar {background:#333c51; border:0; border-radius:3px;}
QProgressBar::chunk {background:#6be5cc; border-radius:3px;}
QLabel#display {font-size:29px; font-weight:700; letter-spacing:-1px;}
QLabel#timecode {color:#f2f5fc;font-size:14px;font-weight:600;letter-spacing:1px;}
QLabel#hero {font-size:25px; font-weight:700; letter-spacing:-0.6px;}
QLabel#headline {font-size:17px; font-weight:650;}
QLabel#strong {font-weight:600;}
QLabel#sub {color:#a8b3c9;}
QLabel#small {color:#99a6be;font-size:12px;}
QLabel#section {color:#828faa;font-size:10px;font-weight:700;letter-spacing:1.6px;}
QLabel#mint {color:#74e5cf;font-size:12px;font-weight:600;}
QLabel#watch {color:#fda5ac;font-size:12px;font-weight:600;}
QLabel#clock {font-size:26px;font-weight:600;letter-spacing:2px;}
QLabel#poster {background:#0d111c;border-radius:10px;color:#9ca9c3;}
QPushButton {background:#232a3b;color:#e1e7f6;border:1px solid #333c51;border-radius:8px;padding:9px 14px;font-weight:600;}
QPushButton:hover {background:#30384f;}
QPushButton:pressed {background:#434b67;}
QPushButton#primary {background:#6be5cc;color:#0f2328;border-color:#6be5cc;}
QPushButton#primary:hover {background:#96f6df;}
QPushButton#record {background:#382331;color:#ffa6b0;border-color:#663546;}
QPushButton#record:hover {background:#542e3b;}
QPushButton#compact {padding:7px 9px;}
QPushButton#ghost {background:transparent;border:1px solid transparent;color:#bec9dc;padding:6px 9px;}
QPushButton#ghost:hover {background:#293043;}
QPushButton#nav {text-align:left; padding:12px 12px; border-radius:9px;background:transparent;color:#aab5c9;border:1px solid transparent;}
QPushButton#nav:hover {background:#1c2331;color:white;}
QPushButton#compact:checked {background:#1e363a;color:#80eed8;border-color:#6be5cc;}
QPushButton#nav:checked {background:#1e363a;color:#80eed8;}
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#record:disabled {color:#747f97;background:#212735;border-color:#282e3b;}
QCheckBox {spacing:7px;color:#dce3f0;}
QCheckBox::indicator {width:16px;height:16px;}
QCheckBox::indicator:unchecked {border:1px solid #65718a;border-radius:5px;background:#101520;}
QCheckBox::indicator:checked {background:#6be5cc;border:1px solid #6be5cc;border-radius:5px;}
QCheckBox:disabled {color:#848fa5;}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QListWidget {
 background:#101520; border:1px solid #353d50; padding:8px 10px; border-radius:7px;selection-background-color:#39645f;}
QComboBox {padding-right:22px;}
QComboBox::drop-down {border:none; width:20px;}
QComboBox::down-arrow {image:none; width:0; height:0;}
QComboBox QAbstractItemView { background:#1d2435;selection-background-color:#30514f; outline:none; padding:4px;}
QListWidget {padding:3px;}
QListWidget::item:hover {background:#1c2c3a;}
QListWidget::item {padding:8px 5px;border-radius:5px;}
QListWidget::item:selected {background:#274749;}
QSlider::groove:horizontal {height:5px;background:#353e55;border-radius:2px;}
QSlider::sub-page:horizontal {background:#6be5cc;border-radius:2px;}
QSlider::handle:horizontal {width:12px;margin:-4px 0;background:#f3fffc;border-radius:6px;}
QScrollArea {background:transparent;border:0;}
QScrollBar:vertical {background:transparent;width:9px;margin:2px;}
QScrollBar::handle:vertical {background:#374057;min-height:32px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QToolTip {background:#2b3445;border:1px solid #536079;color:#fff;padding:4px;}
QMessageBox {background:#161b29;}
QPushButton:focus, QPushButton#record:focus, QPushButton#ghost:focus,
QPushButton#compact:focus, QPushButton#nav:focus, QComboBox:focus, QLineEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QListWidget:focus {
 border:1px solid #fff; outline:2px solid #ffcd76; outline-offset:1px;}
QPushButton#primary:focus {border-color:#0f2328;outline:2px solid white;outline-offset:1px;}
QCheckBox:focus {outline:2px solid #ffcd76;outline-offset:1px;}
QSlider:focus::handle:horizontal {background:#ffcd76;border:2px solid white;}
"""


def box(parent=None, *, horizontal=False, pad=0, gap=10):
    layout = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    layout.setContentsMargins(pad, pad, pad, pad)
    layout.setSpacing(gap)
    return layout


def row(layout, gap=10):
    h = box(horizontal=True, gap=gap)
    layout.addLayout(h)
    return h


def panel(layout, pad=18, gap=12):
    w = QFrame()
    w.setObjectName("panel")
    layout.addWidget(w)
    return box(w, pad=pad, gap=gap)


def text(layout, value, kind="", wrap=False):
    w = QLabel(value)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(kind)
    w.setWordWrap(wrap)
    layout.addWidget(w)
    return w


def glyph(layout, name, color=MINT, size=20):
    w = QLabel()
    w.setPixmap(icon(name, color, size).pixmap(size, size))
    w.setFixedSize(size, size)
    layout.addWidget(w)
    return w


def button(layout, title, callback, kind="", symbol=None):
    b = QPushButton(title)
    b.setObjectName(kind)
    if symbol:
        color = {"primary": "#102932", "record": "#ff8f9e"}.get(kind, "#c7d2e7")
        b.setIcon(icon(symbol, color))
        b.setIconSize(QSize(17, 17))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(lambda: callback())
    layout.addWidget(b)
    return b


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            icon("down", size=16).paint(
                painter, self.width() - 23, (self.height() - 16) // 2, 16, 16
            )

    def wheelEvent(self, event):
        event.ignore()


def choice(layout, values, selected, change=None, *, name=None):
    c = Choice()
    if name:
        c.setAccessibleName(name)
    for val, title in values.items() if isinstance(values, dict) else ((i, str(i)) for i in values):
        c.addItem(title, val)
    c.setCurrentIndex(max(0, c.findData(selected)))
    if change:
        c.currentIndexChanged.connect(lambda _i: change(c.currentData()))
    layout.addWidget(c)
    return c


class Check(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            with QPainter(self) as painter:
                icon("check", "#0c2630", 14).paint(painter, 2, (self.height() - 14) // 2, 14, 14)


def check(layout, title, value, changed=None):
    b = Check(title)
    b.setChecked(value)
    if changed:
        b.toggled.connect(changed)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    layout.addWidget(b)
    return b


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def page():
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    content = QWidget()
    content.setObjectName("body")
    layout = box(content, gap=16)
    layout.setContentsMargins(0, 0, 7, 8)
    scroll.setWidget(content)
    return scroll, layout
