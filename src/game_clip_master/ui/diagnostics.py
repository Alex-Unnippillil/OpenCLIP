"""Bounded, opt-in reporting. Never copy media metadata, messages or paths into a report."""

import json
import math
import sys
from collections import deque
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import qVersion
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QPlainTextEdit

from ..editor.encoding import CODECS, candidates_for
from .widgets import box, button, row, text

ENCODERS = tuple(encoder.name for codec in CODECS for encoder in candidates_for(codec, "auto"))
OPERATIONS = (
    "Manual",
    "Replay",
    "Auto",
    "Game session",
    "League setup",
    "Search",
    "Import",
    "Import videos",
    "Export",
    "Preview",
    "Demo",
    "Benchmark",
    "Checking",
    "Film",
    "Window check",
    "Find inputs",
    "Check input",
    "Inspect video",
)
NUMBERS = (
    "events",
    "scores",
    "captured_seconds",
    "repeated_frames",
    "skipped_samples",
    "stale_samples",
    "visual_delay_ms",
    "overloaded",
    "sessions",
    "review_error",
    "index_hits",
    "index_misses",
    "index_bypassed",
    "audio_warnings",
    "manual_marks",
    "samples",
    "analyzed_seconds",
    "shortcut_failed",
)


def safe_metrics(result):
    if not isinstance(result, dict):
        return {}
    metrics = {}
    for key in NUMBERS:
        n = result.get(key)
        if type(n) in (int, float, bool) and -1e12 < n < 1e12 and math.isfinite(n):
            metrics[key] = round(n, 3) if type(n) is float else n
    for key in ("encoder", "fallback_from"):
        if result.get(key) in ENCODERS:
            metrics[key] = result[key]
    if isinstance(result.get("suggestions"), list):
        metrics["selected"] = len(result["suggestions"])
    return metrics


def operation(name):
    return name if name in OPERATIONS else "Task"


class Diagnostics:
    def __init__(self, app):
        self.app = app
        self.history = deque(maxlen=40)
        self.started = perf_counter()
        self.process = None

    def record(self, task, result=None, error=None):
        entry = {"task": operation(task), "status": "ok", **safe_metrics(result)}
        if task != "Game session":
            entry["elapsed_s"] = round(perf_counter() - self.started, 3)
        if error:
            entry["status"] = "cancelled" if isinstance(error, InterruptedError) else "failed"
            entry["category"] = next(
                (
                    k.__name__
                    for k in (
                        InterruptedError,
                        FileNotFoundError,
                        PermissionError,
                        TimeoutError,
                        OSError,
                        ValueError,
                        RuntimeError,
                    )
                    if isinstance(error, k)
                ),
                "Error",
            )
        self.history.append(entry)

    def snapshot(self):
        app = self.app
        lib = app.library
        tr = lib.transport
        data = dict(
            task=operation(app.busy) if app.busy else "Idle",
            preview_pending=len(lib.pending),
            cached_stills=len(lib.stills),
            cache_hits=lib.cache_hits,
            cache_misses=lib.cache_misses,
            preview_frames=tr.frames_shown,
            preview_frames_limited=tr.frames_skipped,
        )
        if app.busy:
            data.update(
                safe_metrics(app.controls.metrics),
                elapsed_s=round(perf_counter() - self.started, 2),
            )
        try:
            import psutil
        except ImportError:
            return data
        try:
            if self.process is None:
                self.process = psutil.Process()
                self.process.cpu_percent()
            else:
                data["app_cpu_percent"] = round(
                    self.process.cpu_percent() / max(1, psutil.cpu_count() or 1), 1
                )
            data["app_ram_mib"] = round(self.process.memory_info().rss / 1048576)
        except (psutil.Error, OSError):
            self.process = None
        return data

    def report(self):
        return json.dumps(
            dict(
                version=self.app.version,
                platform=sys.platform,
                python=sys.version.split()[0],
                qt=qVersion(),
                current=self.snapshot(),
                recent=list(reversed(self.history)),
            ),
            indent=2,
            allow_nan=False,
        )

    def clear(self):
        self.history.clear()
        lib = self.app.library
        lib.cache_hits = lib.cache_misses = 0
        lib.transport.frames_shown = lib.transport.frames_skipped = 0


class DebugPanel(QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.data = app.diagnostics
        self.setWindowTitle("Diagnostics")
        self.resize(650, 540)
        layout = box(self, pad=18)
        text(layout, "Performance and diagnostics", "hero")
        text(
            layout,
            "Last 40 tasks on this launch, newest first. No file names, media, prompts or error messages. Reports stay here until you copy or save one.",
            "sub",
            True,
        )
        self.tip = text(layout, "", "mint", True)
        self.content = QPlainTextEdit()
        self.content.setReadOnly(True)
        layout.addWidget(self.content, 1)
        self.note = text(
            layout,
            "CPU and RAM cover the app process. External encoders and model servers are separate.",
            "small",
            True,
        )
        bar = row(layout, 6)
        button(bar, "Refresh", self.refresh, "compact")
        button(bar, "Clear history", self.clear, "compact")
        button(bar, "Clear previews", self.purge, "compact")
        bar.addStretch()
        button(bar, "Copy", self.copy, "compact")
        button(bar, "Save JSON", self.save, "primary")
        button(bar, "Close", self.accept, "compact")
        self.refresh()

    def refresh(self):
        report = self.data.report()
        self.content.setPlainText(report)
        current = json.loads(report)["current"]
        last = next((r for r in reversed(self.data.history) if "repeated_frames" in r), {})
        stats = current if "repeated_frames" in current else last
        if current["task"] in ("Export", "Preview"):
            tip = f"{current['task']} in progress."
            if encoder := current.get("encoder"):
                tip += f" Video encoder · {encoder}."
            if failed := current.get("fallback_from"):
                tip += f" Restarting the full edit on CPU after {failed} failed."
        elif stats.get("repeated_frames"):
            tip = "Repeated frames can look like stutter. Try reducing recording resolution or FPS, then compare a second capture."
        elif stats.get("audio_warnings"):
            tip = (
                "Audio delivery was interrupted. Check the input device and reduce recording load."
            )
        elif stats.get("skipped_samples") or stats.get("stale_samples"):
            tip = "Analysis fell behind. Try motion detection or use manual marks while gaming."
        elif stats.get("shortcut_failed"):
            tip = "The mark shortcut was unavailable. Use Mark moment or close the other shortcut owner."
        elif stats:
            tip = f"Capture used {stats.get('encoder', 'the selected encoder')}. No repeated frames or analysis delays reported."
        else:
            tip = (
                "Run a short test recording, then refresh to check the encoder and frame delivery."
            )
        self.tip.setText(tip)

    def clear(self):
        self.data.clear()
        self.refresh()
        self.note.setText("Task history and preview counters cleared.")

    def purge(self):
        lib = self.data.app.library
        lib.stills.clear()
        lib.thumbs.clear()
        for task, target in list(lib.pending.items()):
            if isinstance(target, tuple):
                task.cancel()
                del lib.pending[task]
        for i in range(lib.list.count()):
            lib.list.item(i).setIcon(QIcon())
        if not self.data.app.busy and lib.current() and not lib.transport.playing:
            lib.request_frame()
            lib.reload_thumbs.start()
        self.refresh()
        self.note.setText("Preview cache cleared. Visible cuts reload as needed.")

    def copy(self):
        QApplication.clipboard().setText(self.content.toPlainText())
        self.note.setText("Displayed report copied to the clipboard.")

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save diagnostics", "clip-master-debug.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with Path(path).open("x", encoding="utf8") as dest:
                dest.write(self.content.toPlainText())
        except FileExistsError:
            self.note.setText("Choose a new name. The existing file was kept.")
        except OSError as exc:
            self.note.setText(str(exc))
        else:
            self.note.setText("Report saved.")
