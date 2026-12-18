import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from game_clip_master import updates as u

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40


@pytest.fixture
def official(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[1]
    (tmp_path / "installed.json").write_text(json.dumps({"sha": BASE}), encoding="utf-8-sig")
    (tmp_path / "pyproject.toml").write_bytes((source / "pyproject.toml").read_bytes())
    runs = [
        dict(
            workflow_id=wid,
            repository={"id": u.REPO_ID},
            head_repository={"id": u.REPO_ID},
            event="push",
            head_sha=HEAD,
            head_branch="main",
            status="completed",
            conclusion="success",
        )
        for wid in u.WORKFLOWS
    ]
    tree = []
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as archive:
        for name in u.REQUIRED:
            body = (source / name).read_bytes()
            oid = hashlib.sha1(
                f"blob {len(body)}\0".encode() + body, usedforsecurity=False
            ).hexdigest()
            tree.append(dict(path=name, type="blob", mode="100644", sha=oid, size=len(body)))
            archive.writestr(f"OpenCLIP-{HEAD}/{name}", body)
        archive.writestr(f"OpenCLIP-{HEAD}/../../untrusted.exe", b"extra")
    responses = {
        "/git/ref/heads/main": dict(ref="refs/heads/main", object=dict(sha=HEAD, type="commit")),
        f"/actions/runs?event=push&branch=main&head_sha={HEAD}&per_page=50": dict(
            workflow_runs=runs
        ),
        f"/compare/{BASE}...{HEAD}?per_page=1": dict(
            status="ahead", merge_base_commit={"sha": BASE}
        ),
        f"/git/commits/{HEAD}": dict(sha=HEAD, tree=dict(sha=TREE)),
        f"/git/trees/{TREE}?recursive=1": dict(sha=TREE, truncated=False, tree=tree),
    }

    def transport(url, limit):
        if url.startswith(u.API + "/"):
            return json.dumps(responses[url[len(u.API) :]]).encode()
        assert url == f"https://codeload.github.com/{u.REPO}/zip/{HEAD}"
        return result.getvalue()

    monkeypatch.setattr(u, "fetch", transport)
    return runs, tree, responses


def test_verified_update_preserves_base_and_checks_staged_code(tmp_path, monkeypatch, official):
    def check(root, folder):
        assert u.selected(root) == BASE and (folder / "src/game_clip_master/updates.py").exists()
        assert not (tmp_path / "untrusted.exe").exists()

    monkeypatch.setattr(u, "smoke", check)
    assert "cancelled" in u.update(tmp_path, automatic=True)
    assert u.selected(tmp_path) == BASE
    (tmp_path / "automatic").touch()
    assert HEAD[:8] in u.update(tmp_path, automatic=True)
    assert u.selected(tmp_path) == HEAD
    assert "Up to date" in u.update(tmp_path)
    assert json.loads((tmp_path / "installed.json").read_text("utf-8-sig")) == {"sha": BASE}
    assert not list(tmp_path.rglob("*.exe"))


def test_untrusted_sources_never_activate(tmp_path, official, monkeypatch):
    runs, tree, responses = official
    run = runs[0].copy()
    for change in (
        dict(head_branch="other"),
        dict(head_repository={"id": 0}),
        dict(conclusion="failure"),
        dict(event="pull_request"),
        dict(status="queued"),
    ):
        runs[0] = run | change
        assert "Waiting" in u.update(tmp_path)
    runs[0] = run
    comparison = responses[f"/compare/{BASE}...{HEAD}?per_page=1"]
    comparison["status"] = "behind"
    with pytest.raises(ValueError, match="does not follow"):
        u.update(tmp_path)
    comparison["status"] = "ahead"
    orig = tree[0].copy()
    for change in (
        dict(mode="120000"),
        dict(sha="1" * 40),
        dict(path="../../outside"),
        dict(size=0),
    ):
        tree[0] = orig | change
        with pytest.raises(ValueError):
            u.update(tmp_path)
    tree[0] = orig

    def fail(*args):
        raise RuntimeError("Unhealthy")

    monkeypatch.setattr(u, "smoke", fail)
    with pytest.raises(RuntimeError, match="Unhealthy"):
        u.update(tmp_path)
    project = tmp_path / "pyproject.toml"
    project.write_text(
        project.read_text("utf-8").replace("numpy>=", "different>="), encoding="utf-8"
    )
    assert "Dependencies changed" in u.update(tmp_path)
    assert u.selected(tmp_path) == BASE
    assert not list((tmp_path / "versions").iterdir())


def test_no_network_before_opt_in(tmp_path, monkeypatch, official):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window

    monkeypatch.setenv("GCM_MANAGED_HOME", str(tmp_path))
    calls = []

    def run(root, *, automatic):
        calls.append(automatic)
        return "Checked"

    monkeypatch.setattr(u, "update", run)
    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path / "data")
    try:
        window.show()
        window.show_page("Settings")
        card = window.updates
        assert not card.auto.isChecked() and not calls
        card.auto.click()
        QTest.qWait(550)
        assert calls == [True] and card.flag.is_file()
        card.auto.click()
        assert not card.flag.exists()
        card.action.click()
        QTest.qWait(550)
        assert calls == [True, False] and card.note.text() == "Checked"
    finally:
        window.close()
        app.processEvents()


def test_restore_original_removes_only_activation_state(tmp_path, monkeypatch):
    import sys

    from tools import launch_windows as launcher

    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["launch_windows.py", "--restore"])
    monkeypatch.setattr(launcher.os, "environ", dict(os.environ))
    from game_clip_master import cli

    monkeypatch.setattr(cli, "main", lambda args: args)
    (tmp_path / "active.json").write_text("bad json", encoding="utf-8")
    (tmp_path / "automatic").touch()
    (tmp_path / "installed.json").write_text(json.dumps({"sha": BASE}), encoding="utf-8-sig")
    assert launcher.boot() == ["desktop"]
    assert not (tmp_path / "automatic").exists()
    assert not (tmp_path / "active.json").exists()
    assert u.selected(tmp_path) == BASE
