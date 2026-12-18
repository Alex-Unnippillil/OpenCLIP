import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from tools import setup_windows as setup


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
