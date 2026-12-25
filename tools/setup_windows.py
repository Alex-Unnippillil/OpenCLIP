"""Install an extracted official kit without elevated rights or a package index."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

FFMPEG_URL = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-full_build.zip"
FFMPEG_HASH = "f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48"
KIT = Path(__file__).resolve().parent.parent


def application_requirement(kit):
    """Resolve the exact bundled version, including review builds on older pip."""
    with (kit / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    return f"game-clip-master[capture-win,inspect,openvino,desktop]=={version}"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(kit):
    records = json.loads((kit / "wheels.json").read_text("utf-8-sig"))
    wheels = list((kit / "wheels").iterdir())
    expected = {r["Name"]: r["SHA256"].lower() for r in records}
    if not wheels or len(wheels) != len(expected) or len(expected) != len(records):
        raise ValueError("Incomplete wheel set. Download a fresh kit.")
    for wheel in wheels:
        if (
            wheel.suffix != ".whl"
            or wheel.is_symlink()
            or not wheel.is_file()
            or expected.get(wheel.name) != sha256(wheel)
        ):
            raise ValueError(f"Unexpected or damaged file: {wheel.name}")


def usable_media_tools():
    """Ignore partial installs and incompatible builds without changing the user's PATH."""
    encoder = shutil.which("ffmpeg.exe")
    probe = shutil.which("ffprobe.exe")
    if not encoder or not probe:
        return False
    options = dict(
        check=True,
        timeout=12,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        listing = subprocess.run([encoder, "-hide_banner", "-encoders"], **options).stdout
        if not all(
            re.search(rb"(?m)^\s*\S{6}\s+" + name + rb"\s", listing)
            for name in (b"libx264", b"aac")
        ):
            return False
        return subprocess.run([probe, "-version"], **options).stdout.startswith(b"ffprobe version ")
    except (OSError, subprocess.SubprocessError):
        return False


def install_ffmpeg(root):
    names = ("ffmpeg.exe", "ffprobe.exe")
    if usable_media_tools():
        return
    print("Downloading FFmpeg 9.1 from Gyan and verifying its SHA-256...", flush=True)
    folder = root / "bin"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "ffmpeg.zip"
        with urllib.request.urlopen(FFMPEG_URL, timeout=60) as response, path.open("xb") as stream:
            if not response.geturl().startswith("https://"):
                raise ValueError("FFmpeg download requires HTTPS")
            for block in iter(lambda: response.read(1024 * 1024), b""):
                if stream.tell() + len(block) > 400 * 1024 * 1024:
                    raise ValueError("Unexpected FFmpeg download size")
                stream.write(block)
        if sha256(path) != FFMPEG_HASH:
            raise ValueError("FFmpeg checksum mismatch. Install FFmpeg separately and retry.")
        with zipfile.ZipFile(path) as archive:
            for name in names:
                with (
                    archive.open(f"ffmpeg-9.1-full_build/bin/{name}") as src,
                    (Path(tmp) / name).open("xb") as dest,
                ):
                    shutil.copyfileobj(src, dest)
            for name in names:
                (Path(tmp) / name).replace(folder / name)


def install(root):
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise ValueError("Setup needs 64-bit Python 3.12.")
    os.chdir(KIT)
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    py = root / ".venv-gcm" / "Scripts" / "python.exe"
    launch = root / "tools" / "launch_windows.py"
    if (root / "installed.json").is_file():
        subprocess.run([py, "-I", launch, "--check"], check=True, cwd=root)
        return
    print("Checking the offline wheel set...", flush=True)
    verify(KIT)
    root.mkdir(parents=True, exist_ok=False)
    try:
        for name in ("tools", "studio", "docs"):
            shutil.copytree(KIT / name, root / name)
        for name in (
            "README.md",
            "LICENSE",
            "NOTICE",
            "THIRD_PARTY_NOTICES.txt",
            "pyproject.toml",
            "build.json",
        ):
            shutil.copy2(KIT / name, root / name)
        install_ffmpeg(root)
        print(
            "Creating an isolated environment and installing verified local packages...", flush=True
        )
        subprocess.run([sys.executable, "-I", "-m", "venv", root / ".venv-gcm"], check=True)
        subprocess.run(
            [
                py,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-cache-dir",
                "--no-index",
                "--find-links",
                KIT / "wheels",
                application_requirement(KIT),
            ],
            check=True,
        )
        subprocess.run([py, "-I", "-m", "pip", "check"], check=True)
        subprocess.run([py, "-I", launch, "--check"], check=True, cwd=root)
        shutil.copy2(root / "build.json", root / "installed.json")
    except BaseException:
        # Only this invocation's newly created program directory is eligible for cleanup.
        shutil.rmtree(root, ignore_errors=True)
        raise


if __name__ == "__main__":
    install(Path(sys.argv[1]).resolve())
