"""Windows kit acceptance. Exercise real staging, cold launch and restore in CI's disposable install."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


def verify(root):
    py = root / ".venv-gcm" / "Scripts" / "python.exe"
    launcher = root / "tools" / "launch_windows.py"
    source = Path(__file__).resolve().parents[1]
    state = root / "active.json"
    flag = root / "automatic"
    # Build-Setup creates an unused test folder. Never touch a user's installed selection.
    if (
        root.parent.name != "managed install"
        or not root.parent.parent.name.startswith("gcm-setup-")
        or state.exists()
        or flag.exists()
    ):
        raise ValueError("Expected a disposable Windows smoke install.")
    sha = "f" * 40
    target = root / "versions" / sha
    target.mkdir(parents=True, exist_ok=False)
    shutil.copytree(
        source / "src" / "game_clip_master",
        target / "src" / "game_clip_master",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (target / "tools").mkdir()
    shutil.copy2(source / "tools" / "studio_bridge.py", target / "tools")
    shutil.copytree(root / "studio", target / "studio")

    def check(*args):
        subprocess.run([py, "-I", launcher, "--check", *args], check=True, cwd=root, timeout=90)

    check(target)
    state.write_text(json.dumps({"sha": sha}), encoding="utf-8")
    flag.touch()
    check()
    # Force an import error in the disposable update. Recovery must start the original wheel.
    (target / "src" / "game_clip_master" / "__init__.py").write_text(
        'raise ImportError("test update")', encoding="utf-8"
    )
    check("--restore")
    if state.exists() or flag.exists():
        raise RuntimeError("Restore did not reset update state.")
    print("Managed update, activation and recovery verified.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
