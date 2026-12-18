"""Windows desktop. The UI and CLI use the same engine and SQLite library."""

import json
import os
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from .cli import execute, parser
from .controls import Controls
from .editor.timeline import Timeline, preview
from .media import local_path
from .storage import Store


def row(parent):
    bar = ttk.Frame(parent)
    bar.pack(fill="x", pady=5)
    return bar


def button(parent, text, command, primary=False):
    widget = ttk.Button(
        parent, text=text, command=command, style="Action.TButton" if primary else "TButton"
    )
    widget.pack(side="left", padx=(0, 7))
    return widget


def label(parent, text, title=False):
    ttk.Label(parent, text=text, style="Heading.TLabel" if title else "TLabel").pack(
        side="left", padx=(0, 8)
    )


def table(parent, columns, height=7):
    box = ttk.Frame(parent)
    box.pack(fill="both", expand=True, pady=6)
    tree = ttk.Treeview(
        box, columns=list(columns), show="headings", selectmode="browse", height=height
    )
    for key, width in columns.items():
        tree.heading(key, text=key, anchor="w")
        tree.column(key, width=width, stretch=True, minwidth=45)
    scroll = ttk.Scrollbar(box, command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    tree.pack(fill="both", expand=True)
    return tree


class Desktop:
    def __init__(self, root, home):
        self.root, self.home = root, local_path(home)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.task = self.timeline = self.progress = None
        self.values = {}
        self.actions = []
        root.title("Game Clip Master")
        root.geometry("940x680")
        root.minsize(790, 585)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background="#f4f6fa", foreground="#19233a")
        style.configure("TNotebook.Tab", padding=(15, 8))
        style.map("TNotebook.Tab", background=[("selected", "#ffffff")])
        style.configure("TButton", padding=(10, 6))
        style.configure("Heading.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Treeview", rowheight=27, fieldbackground="white", background="white")
        style.configure("Action.TButton", background="#166253", foreground="white")
        style.map("Action.TButton", background=[("active", "#104a40"), ("disabled", "#758997")])
        head = tk.Frame(root, background="#152239", padx=20, pady=13)
        head.pack(fill="x")
        tk.Label(
            head, text="Game Clip Master", fg="#ffffff", bg="#152239", font=("Segoe UI", 16, "bold")
        ).pack(side="left")
        tk.Label(
            head, text="LOCAL WORKSPACE", fg="#88e3c0", bg="#152239", font=("Segoe UI", 9, "bold")
        ).pack(side="right")
        self.status = tk.StringVar(value="Ready. Choose a recording or start a live replay.")
        ttk.Label(root, textvariable=self.status, padding=(18, 10), wraplength=750).pack(
            side="bottom", fill="x"
        )
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        self.capture = self.tab("Capture")
        self.review = self.tab("Review & export")
        self.library = self.tab("Sessions")
        self.system = self.tab("System")
        self.capture_panel()
        self.review_panel()
        self.sessions_panel()
        self.system_panel()
        self.refresh()

    def tab(self, title):
        pane = ttk.Frame(self.tabs, padding=(15, 10))
        self.tabs.add(pane, text=title)
        return pane

    def field(self, parent, key, title, initial="", width=7, options=()):
        if title:
            label(parent, title)
        var = self.values[key] = tk.StringVar(value=str(initial))
        if options:
            widget = ttk.Combobox(
                parent, textvariable=var, width=width, values=options, state="readonly"
            )
        else:
            widget = ttk.Entry(parent, textvariable=var, width=width)
        widget.pack(
            side="left", padx=(0, 12), fill="x" if width > 35 else "none", expand=width > 35
        )
        return var

    def get(self, name):
        return self.values[name].get().strip()

    def action(self, parent, title, command, primary=False):
        self.actions.append(button(parent, title, command, primary))

    def capture_panel(self):
        pane = self.capture
        label(row(pane), "Detection", True)
        bar = row(pane)
        self.field(
            bar, "vision", "Vision", "motion", 12, ("motion", "openclip", "mobileclip2", "openvino")
        )
        self.field(bar, "device", "Torch", "cpu", 6, ("cpu", "cuda"))
        self.field(bar, "sample_fps", "Samples/s", 4, 4, tuple(range(2, 11)))
        self.field(bar, "threshold", "Threshold", 0.7)
        bar = row(pane)
        self.field(bar, "pre", "Before (s)", 8)
        self.field(bar, "post", "After (s)", 4)
        self.field(bar, "audio", "Audio score", "Off", 9, ("Off", "Energy", "CLAP"))
        self.field(bar, "hud", "HUD bounds", width=17)
        bar = row(pane)
        bundle = self.field(bar, "bundle", "OpenVINO folder", width=38)
        button(bar, "Browse", lambda: self.choose(bundle, filedialog.askdirectory))
        ttk.Separator(pane).pack(fill="x", pady=6)
        label(row(pane), "Scan a recording", True)
        bar = row(pane)
        source = self.field(bar, "source", "File", width=42)
        button(bar, "Browse", lambda: self.choose(source, filedialog.askopenfilename))
        bar = row(pane)
        self.field(bar, "marks", "Marks in seconds (optional, comma separated)", width=19)
        self.action(bar, "Scan recording", self.scan, True)
        ttk.Separator(pane).pack(fill="x", pady=6)
        label(row(pane), "Live replay", True)
        bar = row(pane)
        self.field(bar, "backend", "Capture", "dxcam", 16, ("dxcam", "windows-capture"))
        self.field(bar, "monitor", "Monitor", 0, 4)
        self.field(bar, "width", "Max width", 1920, 6, (1280, 1920, 2560, 3840))
        self.field(bar, "fps", "FPS", 30, 5, (24, 30, 60))
        bar = row(pane)
        self.field(
            bar,
            "encoder",
            "Encoder",
            "h264_nvenc",
            13,
            ("h264_nvenc", "hevc_nvenc", "av1_nvenc", "libx264"),
        )
        self.field(bar, "input", "Audio input ID", width=4)
        self.hotkey = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, variable=self.hotkey, text="Ctrl+Alt+F8 to mark").pack(side="left")
        label(
            row(pane),
            "Records the entire monitor. Leave the audio ID blank to keep live recording silent.",
        )
        bar = row(pane)
        self.action(bar, "Start replay", self.live, True)
        self.mark = button(bar, "Mark now", lambda: self.controls.mark.set())
        self.stop = button(bar, "Stop", self.stop_job)
        self.mark.configure(state="disabled")
        self.stop.configure(state="disabled")

    @staticmethod
    def choose(variable, dialog):
        selected = dialog()
        if selected:
            variable.set(selected)

    def review_panel(self):
        pane = self.review
        bar = row(pane)
        self.action(bar, "Open edit list", self.open_plan)
        self.action(bar, "Save a copy", self.save_plan)
        self.summary = tk.StringVar(value="Scan a video or open a saved session to begin.")
        ttk.Label(bar, textvariable=self.summary).pack(side="left")
        self.cuts = table(
            pane, {"Clip": 50, "Source": 340, "In (s)": 90, "Out (s)": 90, "Length": 90}, 4
        )
        self.cuts.bind("<<TreeviewSelect>>", self.select_cut)
        bar = row(pane)
        self.poster = ttk.Label(
            bar, text="Select a clip to preview its first frame.", anchor="center", width=40
        )
        self.poster.pack(side="right", padx=4)
        tools = ttk.Frame(bar)
        tools.pack(side="left", fill="both", expand=True)
        trim = row(tools)
        self.field(trim, "start", "In", width=8)
        self.field(trim, "end", "Out", width=8)
        self.action(trim, "Apply trim", self.trim)
        edit = row(tools)
        self.action(edit, "Move up", lambda: self.change(-1))
        self.action(edit, "Move down", lambda: self.change(1))
        self.action(edit, "Remove", lambda: self.change(0))
        self.action(row(tools), "Preview in point", self.show_frame)
        bar = row(pane)
        self.field(bar, "ratio", "Frame", "16:9", 6, ("16:9", "9:16"))
        self.field(bar, "output_fps", "FPS", 30, 5, (24, 25, 30, 50, 60))
        self.field(bar, "side", "Short side", 1080, 6, (720, 1080, 1440, 2160))
        self.action(bar, "Export MP4", self.export, True)

    def sessions_panel(self):
        label(row(self.library), "Recent sessions • UTC", True)
        self.sessions = table(
            self.library,
            {"Started": 155, "Status": 80, "Source": 230, "Events": 60, "Last export": 175},
        )
        self.sessions.bind("<Double-1>", lambda _event: self.restore())
        bar = row(self.library)
        self.action(bar, "Open session", self.restore, True)
        self.action(bar, "Refresh", self.refresh)
        if os.name == "nt":
            button(bar, "Open data folder", lambda: os.startfile(self.home))

    def system_panel(self):
        bar = row(self.system)
        self.action(bar, "Run doctor", lambda: self.info("doctor", "--probe-encoders"))
        self.action(bar, "Verify models", lambda: self.info("models", "--verify"))
        self.action(
            bar,
            "List audio inputs",
            lambda: self.submit("audio inputs", self.inputs, self.show_info),
        )
        self.log = tk.Text(
            self.system, wrap="word", font=("Consolas", 10), height=12, padx=10, pady=10
        )
        self.log.pack(fill="both", expand=True)
        self.log.insert(
            "1.0",
            "Motion works without model files. Use prepare-model to enable optional AI.\n"
            "A live audio ID selects a recording device. It may be a microphone.\n\n"
            f"Local folder   {self.home}\n",
        )
        self.log.configure(state="disabled")

    @staticmethod
    def inputs():
        import sounddevice as sd

        return {i: d["name"] for i, d in enumerate(sd.query_devices()) if d["max_input_channels"]}

    def info(self, *args):
        cmd = parser().parse_args([*args, "--home", str(self.home)])
        self.submit(args[0], lambda: execute(cmd), self.show_info)

    def show_info(self, result):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("1.0", json.dumps(result, indent=2, ensure_ascii=False))
        self.log.configure(state="disabled")

    def scan(self):
        if not self.get("source"):
            self.status.set("Choose a local recording first.")
            return
        self.start(False)

    def live(self):
        audio = self.get("input")
        notice = f"Capture all windows on monitor {self.get('monitor')}?"
        if audio:
            notice += f"\nAudio input {audio} will also be recorded."
        if messagebox.askokcancel("Start capture", notice, parent=self.root):
            self.start(True)

    def start(self, live):
        try:
            cmd = parser().parse_args(
                ["run-live"] if live else ["scan-file", "--", self.get("source")]
            )
            cmd.home = self.home
            cmd.vision, cmd.device = self.get("vision"), self.get("device")
            cmd.bundle = self.get("bundle") or None
            cmd.sample_fps = int(self.get("sample_fps"))
            cmd.pre, cmd.post, cmd.threshold = map(
                float, map(self.get, ("pre", "post", "threshold"))
            )
            cmd.clap = self.get("audio") == "CLAP"
            if self.get("hud"):
                cmd.hud_region = [float(v) for v in self.get("hud").split(",")]
                if len(cmd.hud_region) != 4:
                    raise ValueError("Enter HUD bounds as left,top,right,bottom from 0 to 1")
            if live:
                cmd.backend, cmd.encoder = self.get("backend"), self.get("encoder")
                cmd.monitor, cmd.width, cmd.fps = map(
                    int, map(self.get, ("monitor", "width", "fps"))
                )
                cmd.audio_device = int(self.get("input")) if self.get("input") else None
                cmd.hotkey = self.hotkey.get()
                if self.get("audio") != "Off" and cmd.audio_device is None:
                    raise ValueError("Enter a live audio input ID or turn audio scoring off.")
                if cmd.audio_device is not None and self.get("audio") == "Off":
                    cmd.weights = (0.65, 0, 0.15)
            else:
                cmd.audio = self.get("audio") != "Off"
                cmd.mark_at = [float(s) for s in self.get("marks").split(",") if s.strip()]
            self.controls = Controls(self.update_progress)
            self.submit(cmd.command, lambda: execute(cmd, self.controls), self.finished)
        except (ValueError, SystemExit) as exc:
            self.status.set(f"Check the capture values. {exc}")

    def update_progress(self, seconds, scores, events):
        self.progress = f"{seconds:.1f} s    •    {scores} samples    •    {events} events"

    def stop_job(self):
        self.controls.stop.set()
        self.stop.configure(state="disabled")
        self.mark.configure(state="disabled")
        self.status.set("Stopping and finalizing…")

    def submit(self, name, work, done):
        if self.task is not None:
            return
        self.progress = None
        self.status.set(f"Working on {name}…")
        for widget in self.actions:
            widget.configure(state="disabled")
        if name in ("run-live", "scan-file"):
            self.stop.configure(state="normal")
        if name == "run-live":
            self.mark.configure(state="normal")
        self.task = self.pool.submit(work)
        self.root.after(80, self.poll, done)

    def poll(self, done):
        if not self.task.done():
            if self.progress and not self.controls.stop.is_set():
                self.status.set(self.progress)
            self.root.after(100, self.poll, done)
            return
        task, self.task = self.task, None
        for widget in self.actions:
            widget.configure(state="normal")
        self.stop.configure(state="disabled")
        self.mark.configure(state="disabled")
        try:
            result = task.result()
            self.status.set("Done")
            done(result)
        except Exception as exc:
            self.status.set(str(exc)[:200])
            self.show_info({"error": str(exc)})

    def finished(self, result):
        self.show_info(result)
        self.refresh()
        if result["edl"]:
            self.open_plan(result["edl"])
            backend = result.get("encoder", result.get("device", result["vision"]))
            self.status.set(
                f"Captured {result['events']} clips with {backend}. Review before export."
            )
        else:
            self.status.set(
                "No events. Try a manual mark inside the recording or lower the threshold."
            )

    def refresh(self):
        with Store(self.home) as store:
            self.rows = store.history()
        self.sessions.delete(*self.sessions.get_children())
        for i, item in enumerate(self.rows):
            self.sessions.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    item["started_utc"],
                    item["status"],
                    Path(item["source"]).name,
                    item["events"],
                    Path(item["latest"]).name if item["latest"] else "—",
                ),
            )

    def restore(self):
        if self.task is not None or not self.sessions.selection():
            return
        row_data = self.rows[int(self.sessions.selection()[0])]
        edl = row_data["edl"]
        with Store(self.home) as store:
            self.show_info(store.details(row_data["session"]))
        if edl:
            self.open_plan(edl)
        else:
            self.status.set("This session has no saved edit list.")

    def open_plan(self, path=None):
        path = path or filedialog.askopenfilename(filetypes=[("Edit list", "*.json")])
        if not path:
            return
        try:
            self.timeline = Timeline(path)
            for key in ("aspect_ratio", "output_fps"):
                self.values["ratio" if key == "aspect_ratio" else key].set(self.timeline.plan[key])
            self.draw(0)
            self.tabs.select(self.review)
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))

    def draw(self, index):
        self.cuts.delete(*self.cuts.get_children())
        duration = 0.0
        for i, clip in enumerate(self.timeline.clips):
            length = clip["end"] - clip["start"]
            duration += length
            self.cuts.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    i + 1,
                    Path(clip["source"]).name,
                    clip["start"],
                    clip["end"],
                    f"{length:.2f} s",
                ),
            )
        self.summary.set(f"{len(self.timeline.clips)} clips   /   {duration:.2f} seconds")
        self.cuts.selection_set(str(index))
        self.cuts.see(str(index))
        self.select_cut()

    def selected(self):
        if self.cuts.selection():
            return int(self.cuts.selection()[0])
        self.status.set("Select a clip first.")
        return None

    def select_cut(self, event=None):
        if self.cuts.selection():
            clip = self.timeline.clips[self.selected()]
            self.poster.configure(image="", text="Preview the selected clip’s first frame.")
            for key in ("start", "end"):
                self.values[key].set(clip[key])

    def change(self, step):
        index = self.selected()
        if index is None:
            return
        try:
            if step:
                index = self.timeline.move(index, step)
            else:
                self.timeline.remove(index)
                index = min(index, len(self.timeline.clips) - 1)
            self.draw(index)
        except ValueError as exc:
            self.status.set(str(exc))

    def trim(self):
        index = self.selected()
        if index is not None:
            try:
                self.timeline.trim(index, self.get("start"), self.get("end"))
                self.draw(index)
            except ValueError as exc:
                self.status.set(str(exc))

    def show_frame(self):
        index = self.selected()
        if index is None:
            return
        clip = self.timeline.clips[index]

        def display(data):
            if index == self.selected():
                self.image = tk.PhotoImage(data=data)
                self.poster.configure(image=self.image, text="")

        self.submit("preview", lambda: preview(clip), display)

    def write_plan(self, path):
        self.timeline.write(path, self.get("ratio"), self.get("output_fps"))

    def save_plan(self):
        if not self.timeline:
            self.status.set("Open an edit list first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("Edit list", "*.json")]
        )
        if path:
            try:
                self.write_plan(path)
                self.status.set(f"Saved {path}")
            except (OSError, ValueError) as exc:
                self.status.set(str(exc))

    def export(self, path=None):
        if not self.timeline:
            self.status.set("Open an edit list first.")
            return
        path = path or filedialog.asksaveasfilename(
            defaultextension=".mp4", filetypes=[("MP4", "*.mp4")]
        )
        if not path:
            return
        try:
            folder = self.home / "edits"
            folder.mkdir(parents=True, exist_ok=True)
            plan = folder / f"{uuid4().hex}.edl.json"
            self.write_plan(plan)
            args = parser().parse_args(
                [
                    "render-edl",
                    str(plan),
                    str(path),
                    "--home",
                    str(self.home),
                    "--short-side",
                    self.get("side"),
                ]
            )
            self.submit("MP4 export", lambda: execute(args), self.exported)
        except (OSError, ValueError) as exc:
            self.status.set(str(exc))

    def exported(self, result):
        self.refresh()
        self.status.set(f"Exported {result['output']}")

    def close(self):
        if self.task is not None:
            self.status.set("Stop the recording or wait for the current task before closing.")
            return
        self.pool.shutdown(wait=False)
        self.root.destroy()


def launch(home):
    root = tk.Tk()
    Desktop(root, home)
    root.mainloop()
