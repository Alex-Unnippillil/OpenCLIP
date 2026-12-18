"""Stable managed entry point. Activate verified app updates only on a fresh launch."""

import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def boot():
    os.environ["PATH"] = str(ROOT / "bin") + os.pathsep + os.environ["PATH"]
    os.environ["GCM_MANAGED_HOME"] = str(ROOT)
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    state = ROOT / "active.json"
    checking = "--check" in sys.argv
    if "--restore" in sys.argv:
        (ROOT / "automatic").unlink(missing_ok=True)
        state.unlink(missing_ok=True)
    active = None
    if checking and len(sys.argv) == 3 and "--restore" not in sys.argv:
        active = Path(sys.argv[2]).resolve()
    elif state.is_file():
        sha = json.loads(state.read_text("utf-8"))["sha"]
        if not re.fullmatch("[0-9a-f]{40}", sha):
            raise ValueError("Invalid update selection.")
        active = ROOT / "versions" / sha
    if active:
        package = active / "src" / "game_clip_master" / "__init__.py"
        if not package.is_file():
            raise ValueError("Update incomplete.")
        sys.path.insert(0, str(active / "src"))
    import game_clip_master

    if active and Path(game_clip_master.__file__).resolve() != package:
        raise ValueError("Could not load the selected build.")
    if checking:
        import importlib

        for module in (
            "tkinter",
            "cv2",
            "onnx",
            "winrt.windows.media.ocr",
            "game_clip_master.ui.main",
            "game_clip_master.ui.audio",
            "game_clip_master.ui.tracking",
            "game_clip_master.ui.review",
            "game_clip_master.ui.titles",
            "game_clip_master.ui.updates",
            "game_clip_master.updates",
        ):
            importlib.import_module(module)
        from game_clip_master.cinema import bridge_path

        if not bridge_path().is_file():
            raise ValueError("Missing Studio helper.")
        for name in ("ffmpeg", "ffprobe"):
            subprocess.run([name, "-version"], stdout=subprocess.DEVNULL, check=True, timeout=20)
        print("Managed desktop, audio mixer, OpenCV, Studio bridge and media tools verified.")
        return 0
    from game_clip_master.cli import main

    return main(["desktop"])


if __name__ == "__main__":
    try:
        raise SystemExit(boot())
    except Exception as exc:
        if "--check" in sys.argv:
            raise
        ctypes.windll.user32.MessageBoxW(
            None,
            f"{exc}\nOpen Game Clip Master - Restore original from Start to recover.",
            "Game Clip Master",
            16,
        )
        raise SystemExit(1) from exc
