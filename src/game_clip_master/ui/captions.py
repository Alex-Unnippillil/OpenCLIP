"""Review the assembled subtitle track and edit individual source-timed lines."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
)

from ..editor import validate
from ..editor.captions import from_markers, match_reel, replace_line, sequence, write_subtitles
from .playback import timecode
from .widgets import box, button, panel, row, text


def clock(seconds):
    return timecode(round(seconds * 1000))


class EditLine(QDialog):
    def __init__(self, parent, cut, line, position):
        super().__init__(parent)
        self.setWindowTitle("Edit caption" if line is not None else "Add caption")
        self.setFixedWidth(535)
        self.clip = clip = parent.clips[cut]
        self.index = line
        duration = clip["end"] - clip["start"]
        current = clip["captions"][line] if line is not None else None
        start = max(0, (current["start"] if current else position) - clip["start"])
        following = min(
            (c["start"] for c in clip.get("captions", []) if c["start"] > position),
            default=clip["end"],
        )
        end = current["end"] if current else min(position + 2, following)
        layout = box(self, pad=19, gap=12)
        text(layout, self.windowTitle(), "headline")
        text(
            layout,
            f"Cut {cut + 1:02}   ·   {duration:.3f} seconds   ·   Times from the start of this cut",
            "sub",
            True,
        )
        fields = row(layout)
        self.fields = []
        for label, initial in (("In", start), ("Out", end - clip["start"])):
            text(fields, label, "strong")
            spin = QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setRange(0, duration)
            spin.setSingleStep(0.1)
            spin.setValue(initial)
            spin.setAccessibleName(label + " in seconds")
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            fields.addWidget(spin, 1)
            self.fields.append(spin)
        self.value = QLineEdit(current["text"] if current else "")
        self.value.setPlaceholderText("Enter a line of dialogue or an event title")
        self.value.setAccessibleName("Caption text")
        self.value.setMaxLength(240)
        layout.addWidget(self.value)
        self.note = text(layout, "", "watch", True)
        bar = row(layout)
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        button(bar, "Save line", self.save, "primary").setDefault(True)
        self.value.setFocus()

    def save(self):
        start, end = [min(self.clip["end"], self.clip["start"] + f.value()) for f in self.fields]
        try:
            self.updated = replace_line(
                self.clip, self.index, dict(start=start, end=end, text=self.value.text())
            )
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.accept()


class Captions(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.clips = list(editor.timeline.clips)
        self.selected = editor.list.currentRow()
        self.position = editor.transport.scrub.value()
        self.setWindowTitle("Captions")
        self.resize(742, 530)
        form = box(self, pad=18, gap=12)
        heading = row(form)
        text(heading, "Captions", "headline")
        heading.addStretch()
        self.labels = button(heading, "Use event labels", self.use_labels, "compact")
        self.labels.setToolTip("Add a short title to each labeled cut without a visible caption")
        self.speech = button(heading, "Transcribe", self.transcribe, "compact", "bolt")
        self.speech.setToolTip("Recognize English audio locally with Whisper")
        self.wording = button(heading, "AI review", self.review_wording, "compact")
        self.wording.setToolTip("Shorten, punctuate or translate visible lines with a local model")
        find = row(form, 7)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Find words in captions")
        self.search.setAccessibleName("Search captions")
        find.addWidget(self.search, 1)
        self.reel = button(find, "Cut to matches", self.make_reel, "compact")
        self.reel.setToolTip(
            "Keep matching moments and one second of context on each side. Ctrl+Z restores the timeline."
        )
        self.search.textChanged.connect(lambda: self.rebuild())
        self.summary = text(form, "", "mint", True)
        self.lines = QListWidget()
        self.lines.setAccessibleName("Subtitles in export order")
        self.lines.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.lines.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lines.itemDoubleClicked.connect(lambda *_: self.edit())
        form.addWidget(self.lines, 1)
        actions = row(form, 7)
        self.add = button(actions, "Add at playhead", lambda: self.edit(True), "compact", "plus")
        self.update_line = button(actions, "Edit", self.edit, "compact")
        self.remove = button(actions, "Remove", self.delete, "compact")
        actions.addStretch()
        self.seek = button(actions, "Apply and jump", lambda: self.commit(True), "compact")
        self.seek.setToolTip("Apply all changes, then jump to the selected caption")
        self.note = text(form, "", "small", True)
        bar = row(panel(form, 11, 8), 7)
        self.srt = button(bar, "Save SRT", lambda: self.export("srt"), "compact")
        self.ass = button(bar, "Save ASS", lambda: self.export("ass"), "compact")
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        button(bar, "Apply captions", self.commit, "primary").setDefault(True)
        self.rebuild()

    def rebuild(self, index=0):
        self.lines.clear()
        query = self.search.text().strip().casefold()
        all_lines = list(sequence(self.clips))
        self.cues = [line for line in all_lines if query in line.text.casefold()]
        for cue in self.cues:
            entry = QListWidgetItem(
                f"{clock(cue.start)}  –  {clock(cue.end)}     /     Cut {cue.cut + 1:02}     ·     {cue.text}"
            )
            entry.setToolTip(cue.text)
            self.lines.addItem(entry)
        active = bool(self.cues)
        if active:
            self.lines.setCurrentRow(min(index, len(self.cues) - 1))
        else:
            item = QListWidgetItem(
                "No matching captions."
                if query
                else "Transcribe speech, add text at the playhead or use the event labels."
            )
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.lines.addItem(item)
        self.labels.setEnabled(any(c.get("label") and not any(sequence([c])) for c in self.clips))
        for widget in (self.srt, self.ass):
            widget.setEnabled(bool(all_lines))
        self.reel.setEnabled(bool(query) and active)
        for widget in (self.remove, self.update_line, self.seek, self.wording):
            widget.setEnabled(active)
        position = self.position / 1000 - self.clips[self.selected]["start"]
        self.summary.setText(
            f"{len(self.cues)} lines in export order     ·     Playhead on cut {self.selected + 1:02} at {max(0, position):.3f} s"
        )
        enabled = self.editor.timeline.plan.get("include_captions", True)
        self.note.setText(
            (
                "Export includes selectable captions."
                if enabled
                else "MP4 captions are off in export settings."
            )
            + " Save SRT or ASS to create a separate file. Apply to keep edits in this project."
        )

        if query:
            self.summary.setText(f"{len(self.cues)} of {len(all_lines)} lines match")
            self.note.setText(
                "Cut to matches keeps one second on each side and merges overlaps. Undo restores the timeline. Save SRT or ASS always writes the complete track."
            )

    def transcribe(self):
        from .speech import SpeechDialog

        dialog = SpeechDialog(self)
        if dialog.exec():
            self.clips = dialog.clips
            self.search.clear()
            self.rebuild()
            self.note.setText(
                f"Whisper drafted {dialog.count} lines. Check the wording and timestamps, then apply captions to keep them."
            )
        dialog.deleteLater()

    def review_wording(self):
        from .wording import WordingDialog

        if not self.cues:
            return
        dialog = WordingDialog(self)
        if dialog.exec():
            self.clips = dialog.clips
            self.search.clear()
            self.rebuild()
            self.note.setText(
                "Drafts updated. Choose Apply captions to keep the edits or Cancel to discard them."
            )
        dialog.deleteLater()

    def make_reel(self):
        timeline = self.editor.timeline
        try:
            clips = match_reel(self.clips, self.search.text(), self.editor.fps.currentData())
            if not clips:
                return
            validate(timeline.plan | {"clips": clips})
            # Keep the transcript available when undoing the new reel.
            timeline.set_captions(self.selected, self.clips)
        except ValueError as exc:
            self.note.setText(str(exc)[:150])
            return
        timeline.record(self.selected)
        timeline.plan["clips"] = clips
        self.editor.rebuild(0)
        self.editor.app.status.setText(
            f"Kept {len(clips)} matching cuts. Press Ctrl+Z to restore the previous sequence."
        )
        self.accept()

    def edit(self, add=False):
        if add:
            cut = self.selected
            position = max(self.position / 1000, self.clips[cut]["start"])
            line = next(
                (
                    n
                    for n, c in enumerate(self.clips[cut].get("captions", []))
                    if c["start"] <= position < c["end"]
                ),
                None,
            )
        elif self.cues:
            cue = self.cues[self.lines.currentRow()]
            cut, line = cue.cut, cue.index
            position = self.clips[cut]["captions"][line]["start"]
        else:
            return
        dialog = EditLine(self, cut, line, position)
        if dialog.exec():
            self.clips[cut] = dialog.updated
            self.search.clear()
            self.rebuild(max(0, self.lines.currentRow()))
            if add:
                self.lines.setCurrentRow(
                    next(
                        (
                            i
                            for i, c in enumerate(self.cues)
                            if c.cut == cut
                            and self.clips[cut]["captions"][c.index]["start"]
                            <= position
                            < self.clips[cut]["captions"][c.index]["end"]
                        ),
                        self.lines.currentRow(),
                    )
                )
        dialog.deleteLater()

    def delete(self):
        current = self.lines.currentRow()
        cue = self.cues[current]
        self.clips[cue.cut] = replace_line(self.clips[cue.cut], cue.index)
        self.rebuild(current)

    def use_labels(self):
        self.search.clear()
        self.clips = from_markers(self.clips)
        self.rebuild()

    def export(self, ext):
        file, _ = QFileDialog.getSaveFileName(
            self,
            "Save subtitles",
            str(Path(self.editor.folder) / f"Highlights.{ext}"),
            f"{ext.upper()} (*.{ext})",
        )
        if file:
            try:
                count = write_subtitles(self.clips, file, self.editor.ratio.currentText())
                self.note.setText(f"Saved {count} captions in {Path(file).name}.")
            except (ValueError, OSError) as exc:
                self.note.setText(str(exc)[:130])

    def commit(self, jump=False):
        cut, position = self.selected, self.position
        if jump:
            cue = self.cues[self.lines.currentRow()]
            cut = cue.cut
            position = round(self.clips[cut]["captions"][cue.index]["start"] * 1000)
        try:
            self.editor.timeline.set_captions(self.selected, self.clips)
        except ValueError as exc:
            self.note.setText(str(exc)[:135])
            return
        self.editor.rebuild(cut, position)
        count = sum(1 for _ in sequence(self.clips))
        self.editor.app.status.setText(
            f"Caption track applied   ·   {count} line{'s' if count != 1 else ''}"
        )
        self.accept()
