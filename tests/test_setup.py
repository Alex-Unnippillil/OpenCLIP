import hashlib
import io
import json
import subprocess
import tomllib
import zipfile
from pathlib import Path

import pytest

from tools import setup_windows as setup


def test_setup_reuses_only_working_media_pair(monkeypatch, tmp_path):
    monkeypatch.setattr(setup.shutil, "which", lambda name: name.removesuffix(".exe"))
    assert setup.usable_media_tools()
    setup.install_ffmpeg(tmp_path)
    assert not list(tmp_path.iterdir())
    run = subprocess.run

    def broken(args, **kwargs):
        if args[0] == "ffprobe":
            raise subprocess.TimeoutExpired(args, 12)
        return run(args, **kwargs)

    monkeypatch.setattr(setup.subprocess, "run", broken)
    assert not setup.usable_media_tools()
    monkeypatch.setattr(
        setup.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            a, 0, stdout=b" V..... libx264rgb libx264 variant\n A..... aac AAC\n"
        ),
    )
    assert not setup.usable_media_tools()


def test_release_version_matches_installer_and_desktop():
    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    assert f"AppVersion={version} (" in (root / "tools/Windows.iss").read_text("utf-8")
    assert f'version = "{version}"' in (root / "src/game_clip_master/ui/main.py").read_text("utf-8")


@pytest.mark.parametrize("version", ("0.13.0", "0.13.1a1"))
def test_kit_selects_exact_application_even_for_review_builds(tmp_path, version):
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nversion = "{version}"\n', encoding="utf-8"
    )
    expected = f"game-clip-master[capture-win,inspect,openvino,desktop]=={version}"
    assert setup.application_requirement(tmp_path) == expected


def test_wheelset_missing_added_and_corrupt(tmp_path):
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    file = wheels / "a.whl"
    file.write_bytes(b"one")
    (tmp_path / "wheels.json").write_text(
        json.dumps([dict(Name=file.name, SHA256=setup.sha256(file).upper())]), encoding="utf-8-sig"
    )
    setup.verify(tmp_path)
    other = wheels / "b.whl"
    other.write_bytes(b"two")
    with pytest.raises(ValueError):
        setup.verify(tmp_path)
    other.unlink()
    file.write_bytes(b"two")
    with pytest.raises(ValueError):
        setup.verify(tmp_path)
    file.unlink()
    with pytest.raises(ValueError):
        setup.verify(tmp_path)


def test_media_tools_install_only_pinned_pair(monkeypatch, tmp_path):
    def download(url, timeout):
        assert url == setup.FFMPEG_URL
        buf = io.BytesIO(payload.getvalue())
        buf.geturl = lambda: url
        return buf

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        for name in ("ffmpeg", "ffprobe", "other"):
            archive.writestr(f"ffmpeg-9.1-full_build/bin/{name}.exe", name)
        archive.writestr("../oops", "unsafe")
    monkeypatch.setattr(setup.shutil, "which", lambda name: None)
    monkeypatch.setattr(setup.urllib.request, "urlopen", download)
    root = Path(__file__).resolve().parents[1]
    assert setup.FFMPEG_HASH.upper() in (root / ".github/workflows/ci.yml").read_text(
        encoding="utf-8"
    )
    with pytest.raises(ValueError, match="checksum"):
        setup.install_ffmpeg(tmp_path)
    assert not list((tmp_path / "bin").iterdir())
    (tmp_path / "bin").rmdir()
    monkeypatch.setattr(setup, "FFMPEG_HASH", hashlib.sha256(payload.getvalue()).hexdigest())
    setup.install_ffmpeg(tmp_path)
    assert {p.name for p in (tmp_path / "bin").iterdir()} == {"ffmpeg.exe", "ffprobe.exe"}
    assert not (tmp_path / "oops").exists()
