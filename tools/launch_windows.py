"""Stable managed entry point. Activate verified app updates only on a fresh launch."""

import ctypes
import json
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent


def desktop():
    start = time.perf_counter()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel

    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Game Clip Master")
    splash = QLabel("Game Clip Master     /     Opening your workspace…")
    splash.setWindowFlags(Qt.WindowType.SplashScreen)
    splash.setStyleSheet("background:#111927;color:#74e5cf;font-size:16px;padding:32px;")
    splash.show()
    app.processEvents()
    from game_clip_master.cli import HOME
    from game_clip_master.ui.main import Window

    safe = "--safe" in sys.argv
    if "--smoke" in sys.argv:
        import runpy

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            window = Window(folder, safe=safe)
            window.show()
            splash.close()
            check = runpy.run_path(str(ROOT / "tools" / "windows_check.py"))["exercise"]
            result = check(app, window, folder, start)
            (ROOT / "smoke.json").write_text(result, encoding="utf8")
            return 0
    window = Window(HOME / "Recovery" if safe else HOME, safe=safe)
    if safe:
        window.status.setText(
            "Safe mode uses a separate library and software capture. Open an existing video to edit it."
        )
    window.show()
    splash.close()
    return app.exec()


def boot():
    os.environ["PATH"] = str(ROOT / "bin") + os.pathsep + os.environ["PATH"]
    os.environ["GCM_MANAGED_HOME"] = str(ROOT)
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    safe = "--safe" in sys.argv
    if safe:
        os.environ.pop("GCM_MANAGED_HOME", None)
        os.environ["QT_OPENGL"] = "software"
        os.environ["QT_QUICK_BACKEND"] = "software"
    for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        os.environ.pop(key, None)
    state = ROOT / "active.json"
    checking = "--check" in sys.argv
    if "--restore" in sys.argv:
        (ROOT / "automatic").unlink(missing_ok=True)
        state.unlink(missing_ok=True)
    active = None
    if checking and len(sys.argv) == 3 and "--restore" not in sys.argv:
        active = Path(sys.argv[2]).resolve()
    elif not safe and state.is_file():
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
            subprocess.run(
                [name, "-version"],
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        print("Managed desktop, audio mixer, OpenCV, Studio bridge and media tools verified.")
        return 0
    # Avoid the CLI error handler. A Start menu process has no visible console.
    return desktop()


def main():
    log = ROOT / "startup.log"
    checking = "--check" in sys.argv or "--smoke" in sys.argv
    try:
        if sys.stderr is None:
            import faulthandler

            sys.stderr = log.open("w", encoding="utf-8", buffering=1)
            faulthandler.enable(sys.stderr)
        if sys.stdout is None:
            sys.stdout = sys.stderr
        return boot()
    except Exception as exc:
        if checking:
            raise
        try:
            with log.open("a", encoding="utf8") as output:
                traceback.print_exc(file=output)
        except OSError:
            pass
        ctypes.windll.user32.MessageBoxW(
            None,
            f"{exc}\n\nOpen Game Clip Master - Safe mode from Start or reinstall.\nStartup details are in {log}",
            "Game Clip Master",
            16,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
