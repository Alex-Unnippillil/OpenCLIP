"""Exercise a new Windows install without opening a real camera, display or microphone."""

import json
import time
from types import SimpleNamespace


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
    lib = window.library
    if not lib.load(rec["edl"]):
        raise RuntimeError(window.status.text())
    tools = CutTools(lib)
    tools.show()
    app.processEvents()
    if not tools.isVisible():
        raise RuntimeError("Cut tools did not open")
    tools.close()
    lib.timeline.trim(0, 0.25, 1.75)
    lib.timeline.plan["encode_on"] = "cpu"
    lib.rebuild(0)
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
        recorded=rec["captured_seconds"],
        samples=rec["samples"],
        export_seconds=media.duration,
        codec=media.codec,
    )
    window.close()
    app.processEvents()
    return json.dumps(result)
