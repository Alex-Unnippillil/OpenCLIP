"""Exercise a new Windows install without opening a real camera, display or microphone."""

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace


def check_console():
    """Ask a real console child of the installed pythonw process about its window."""
    if sys.platform != "win32":
        return None
    from game_clip_master.processes import run_tool

    result = run_tool(
        [
            Path(sys.base_prefix) / "python.exe",
            "-I",
            "-c",
            "import ctypes as c; k=c.windll.kernel32; k.GetConsoleWindow.restype=c.c_void_p; "
            "print(c.windll.user32.IsWindowVisible(c.c_void_p(k.GetConsoleWindow())))",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.stdout.strip() != "0":
        raise RuntimeError("Background child opened a visible console")
    return False


def exercise(app, window, folder, startup):
    import numpy as np

    from game_clip_master.capture import Frame
    from game_clip_master.controls import Controls
    from game_clip_master.media import probe
    from game_clip_master.recording import record
    from game_clip_master.storage import Store
    from game_clip_master.ui.cut_tools import CutTools

    app.processEvents()
    if not window.isVisible():
        raise RuntimeError("Desktop did not become visible")
    shown = time.perf_counter() - startup
    console_visible = check_console()

    def frames():
        pixels = np.zeros((180, 320, 3), np.uint8)
        for i in range(48):
            pixels[:, i * 3 : i * 3 + 16, 1] = 250
            yield Frame(i / 24, pixels.copy())

    with Store(folder) as store:
        rec = record(
            store,
            SimpleNamespace(frames=frames),
            Controls(),
            320,
            24,
            2,
            None,
            preferences={
                "capture_encoder": "libx264",
                "auto_moments": True,
                "sensitivity": "Balanced",
                "moment_length": 8,
                "moment_count": 5,
            },
        )
    # Exercise the installed background path and stream-copy save. Use a
    # synthetic source and a manual mark, never the runner's desktop.
    from game_clip_master.editor import load
    from game_clip_master.highlights import Suggestions
    from game_clip_master.pipeline import Session, Settings

    def match_frames():
        for i in range(48):
            color = 30 if i < 16 else (50 + (i // 8 % 2) * 110)
            yield Frame(i / 24, np.full((180, 320, 3), color, np.uint8))

    with Store(folder) as store:
        match = Session(store, None, Settings(7, 3, 3, 24), Controls(), keep_events=True)
        detected = match.live(
            SimpleNamespace(frames=match_frames),
            None,
            24,
            "libx264",
            replay=True,
            suggestions=Suggestions("Balanced", 10),
            low_impact=True,
        )
    saved = load(detected["edl"])["clips"]
    if (
        len(saved) != 1
        or not saved[0]["label"].startswith("Suggested")
        or probe(Path(detected["edl"]).parent / saved[0]["source"]).duration < 1.9
    ):
        raise RuntimeError("Unmarked action was not retained on match close")

    def replay():
        with Store(folder) as store:
            session = Session(
                store,
                None,
                Settings(1, 0.25, 3, 24, marks=(1.5,)),
                window.controls,
                keep_events=True,
            )
            return session.live(SimpleNamespace(frames=frames), None, 24, "libx264", replay=True)

    window.run("Replay", replay, window.ready)
    limit = time.monotonic() + 30
    while window.task:
        app.processEvents()
        if time.monotonic() > limit:
            raise TimeoutError("Replay did not finish")
        time.sleep(0.025)
    if window.isVisible() and not window.isMinimized():
        raise RuntimeError("Replay restored the desktop without user input")
    if not window.pending_review or window.pending_review["events"] != 1:
        raise RuntimeError(window.status.text())
    window.tray.open_action.trigger()
    app.processEvents()
    lib = window.library
    if window.pending_review or not lib.timeline:
        raise RuntimeError("Tray could not restore the saved replay")
    if not lib.load(rec["edl"]):
        raise RuntimeError(window.status.text())
    tools = CutTools(lib)
    tools.show()
    app.processEvents()
    if not tools.isVisible():
        raise RuntimeError("Cut tools did not open")
    tools.close()
    # Use the visible inputs and export directly, as a first-time user might.
    lib.fields[0].setValue(0.25)
    lib.fields[1].setValue(1.75)
    lib.timeline.plan["encode_on"] = "cpu"
    output = folder / "test export.mp4"
    lib.export(str(output))
    deadline = time.monotonic() + 70
    while window.task or lib.pending:
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError("Desktop stalled during export")
        time.sleep(0.025)
    app.processEvents()
    if not output.is_file():
        raise RuntimeError(window.status.text())
    media = probe(output)
    if abs(media.duration - 1.5) > 0.09 or media.codec != "h264":
        raise RuntimeError("Export duration or codec mismatch")
    result = dict(
        startup_seconds=round(shown, 3),
        console_visible=console_visible,
        background_replay=True,
        unmarked_action=True,
        recorded=rec["captured_seconds"],
        samples=rec["samples"],
        export_seconds=media.duration,
        codec=media.codec,
    )
    window.close()
    app.processEvents()
    return json.dumps(result)
