"""Local, validated workspace preferences independent of project and recording settings."""

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence
from PySide6.QtWidgets import QDialog

from ..workbench import WORKSPACE
from .art import MINT, icon
from .widgets import CSS, box, button, check, choice, panel, row, text

COLORS = dict(
    Mint=MINT, Sky="#79caff", Orchid="#c1a6ff", Amber="#ffd078", Coral="#ff9e9e", Lime="#baea77"
)
PRESETS = {
    "Midnight": {},
    "Graphite": {
        "#0e111a": "#18191c",
        "#121620": "#202126",
        "#171c28": "#28292f",
        "#101520": "#191a1c",
        "#232a3b": "#33363d",
        "#333c51": "#545762",
        "#292f40": "#41444b",
    },
    "High contrast": {
        "#0e111a": "#000000",
        "#121620": "#000000",
        "#171c28": "#090b10",
        "#101520": "#000000",
        "#333c51": "#aab6ce",
        "#353d50": "#aab6ce",
        "#292f40": "#79869d",
        "#99a6be": "#e5ecff",
        "#a8b3c9": "#ffffff",
        "#828faa": "#dee6fa",
        "#747f97": "#9fabc1",
    },
}


def stylesheet(values):
    css = CSS
    for key, value in PRESETS[values["theme"]].items():
        css = css.replace(key, value)
    accent = COLORS[values["accent"]]
    for key in (MINT, "#74e5cf", "#80eed8"):
        css = css.replace(key, accent)
    css = css.replace("#96f6df", QColor(accent).lighter(115).name())
    for key in ("#1e363a", "#274749", "#30514f", "#39645f"):
        css = css.replace(key, QColor(accent).darker(320 if key == "#1e363a" else 265).name())
    size = values["text_size"]
    css = (
        css.replace("font-size:12px", "font-size:SMALLpx")
        .replace("font-size:13px", f"font-size:{size}px")
        .replace("SMALL", str(max(11, size - 1)))
    )
    if values["density"] == "Compact":
        for a, b in (
            ("9px 14px", "5px 9px"),
            ("7px 9px", "4px 7px"),
            ("12px 12px", "8px 10px"),
            ("8px 10px", "5px 7px"),
            ("8px 5px", "3px 4px"),
        ):
            css = css.replace("padding:" + a, "padding:" + b)
    if values["sidebar"] == "Icons":
        css += "QPushButton#nav {text-align:center;padding:11px 2px;}"
    return css


def apply_workspace(app, initialize=False):
    values = app.values
    app.accent = COLORS[values["accent"]]
    app.setStyleSheet(stylesheet(values))
    labels = values["sidebar"] == "Labels"
    app.strip.setFixedWidth(202 if labels else 75)
    for label in app.rail_labels:
        label.setVisible(labels)
    for number, (key, b) in enumerate(app.nav.items(), 1):
        b.setText("  " + key if labels else "")
        b.setShortcut(QKeySequence(f"Alt+{number}"))
        b.setToolTip(f"{key} (Alt+{number})")
        b.setAccessibleName(key)
        b.setIcon(icon(key, app.accent if b.isChecked() else "#9eacc4"))
    app.style_panel.setVisible(values["show_styles"])
    for tile in app.tiles.values():
        tile.accent = app.accent
        tile.update()
    lib = app.library
    lib.transport.scrub.accent = app.accent
    if initialize and values["mute_start"]:
        lib.transport.mute()
    a, b = {"Balanced": (2, 3), "Larger preview": (1, 3), "Wider list": (1, 1)}[
        values["workspace_layout"]
    ]
    lib.columns.setStretch(0, a)
    lib.columns.setStretch(1, b)
    if not values["show_thumbs"]:
        for i in range(lib.list.count()):
            lib.list.item(i).setIcon(QIcon())
    else:
        lib.reload_thumbs.start()
    lib.show_timeline()
    lib.sequence.update()
    app.stats.setVisible(values["show_stats"])
    if values["show_stats"]:
        app.stats_timer.start()
        app.show_stats()
    else:
        app.stats_timer.stop()
    app.centralWidget().layout().activate()
    app.reflow()
    QTimer.singleShot(0, app.reflow)


class Customize(QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("Customize workspace")
        layout = box(self, pad=18, gap=12)
        text(layout, "Customize workspace", "hero")
        text(
            layout,
            "These settings apply to this computer. Recording and export quality stay unchanged.",
            "sub",
            True,
        )
        columns = row(layout, 12)
        self.fields = {}
        for title, entries in [
            (
                "Appearance",
                [
                    ("theme", "Theme"),
                    ("accent", "Accent"),
                    ("text_size", "Text size"),
                    ("density", "Spacing"),
                    ("sidebar", "Sidebar"),
                    ("startup", "Open on launch"),
                    ("show_styles", "Show style tiles on Capture"),
                ],
            ),
            (
                "Playback and editing",
                [
                    ("workspace_layout", "Editor layout"),
                    ("timeline_view", "Timeline"),
                    ("preview_fps", "Preview limit"),
                    ("snap_frames", "Trim in frame increments"),
                    ("show_thumbs", "Show cut thumbnails"),
                    ("mute_start", "Start playback muted"),
                    ("show_stats", "Show live performance bar"),
                ],
            ),
        ]:
            card = panel(columns, 15, 10)
            text(card, title, "headline")
            for key, label in entries:
                value = app.values[key]
                if isinstance(value, bool):
                    field = check(card, label, value)
                else:
                    bar = row(card)
                    text(bar, label, "sub")
                    bar.addStretch()
                    options = WORKSPACE[key]
                    if key == "text_size":
                        options = {k: f"{k} px" for k in sorted(options)}
                    elif key == "preview_fps":
                        options = {k: f"{k} fps" if k else "Source" for k in sorted(options)}
                    field = choice(bar, options, value)
                    field.setAccessibleName(label)
                    field.setMinimumWidth(156)
                self.fields[key] = field
            card.addStretch()
        self.note = text(
            layout,
            "Auto hides the timeline below 730 px window height. Choose Always for small screens.",
            "small",
            True,
        )
        bar = row(layout)
        button(bar, "Restore defaults", self.reset, "compact")
        bar.addStretch()
        button(bar, "Cancel", self.reject)
        button(bar, "Apply changes", self.save, "primary")

    def reset(self):
        for key, field in self.fields.items():
            value = WORKSPACE[key][0]
            if isinstance(value, bool):
                field.setChecked(value)
            else:
                field.setCurrentIndex(field.findData(value))

    def save(self):
        changes = {
            k: f.isChecked() if isinstance(WORKSPACE[k][0], bool) else f.currentData()
            for k, f in self.fields.items()
        }
        try:
            self.app.pref.save(changes)
        except (OSError, ValueError) as exc:
            self.note.setText(str(exc))
            return
        apply_workspace(self.app)
        self.accept()
