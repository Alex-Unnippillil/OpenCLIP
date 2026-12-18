"""Opt-in source updates, staged beside the installed Windows environment.

Trust the official repository and two main workflows. Never install dependencies,
run archive-supplied build hooks, or use a download location from a project file.
"""

import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from uuid import uuid4

REPO = "Alex-Unnippillil/OpenCLIP"
API = "https://api.github.com/repos/" + REPO
REPO_ID = 1500052429
WORKFLOWS = {457401710, 457356548}
FILES = {
    "pyproject.toml",
    "src/game_clip_master/editor/edl.schema.json",
    "tools/studio_bridge.py",
    "studio/core.py",
    "studio/cinematic.py",
    "studio/director.py",
    "studio/profiles.py",
    "studio/vision_companion.py",
}
REQUIRED = FILES | {
    "src/game_clip_master/__init__.py",
    "src/game_clip_master/cli.py",
    "src/game_clip_master/updates.py",
    "src/game_clip_master/ui/main.py",
}
MIB = 1024 * 1024


def installation():
    value = os.environ.get("GCM_MANAGED_HOME")
    if value:
        root = Path(value)
        if root.is_absolute() and (root / "installed.json").is_file():
            return root
    return None


def commit(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{40}", value):
        raise ValueError("This installation needs a fresh official Windows kit.")
    return value


def selected(root):
    path = root / "active.json"
    if not path.exists():
        path = root / "installed.json"
    return commit(json.loads(path.read_text("utf-8-sig"))["sha"])


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected update redirect.")


def fetch(url, limit):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Game-Clip-Master-Desktop",
            "Accept": "application/vnd.github+json" if url.startswith(API + "/") else "*/*",
        },
    )
    with urllib.request.build_opener(Direct()).open(req, timeout=15) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected download location.")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Unexpected update size.")
        return data


def api(route):
    return json.loads(fetch(API + route, 4 * MIB))


def head():
    ref = api("/git/ref/heads/main")
    if ref.get("ref") != "refs/heads/main" or ref["object"]["type"] != "commit":
        raise ValueError("Unexpected main branch reference.")
    return commit(ref["object"]["sha"])


def passed(sha):
    data = api(f"/actions/runs?event=push&branch=main&head_sha={sha}&per_page=50")
    checks = {}
    for run in data["workflow_runs"]:
        if (
            run.get("event") == "push"
            and run.get("head_branch") == "main"
            and run.get("head_sha") == sha
            and (run.get("repository") or {}).get("id") == REPO_ID
            and (run.get("head_repository") or {}).get("id") == REPO_ID
            and run.get("workflow_id") in WORKFLOWS
        ):
            checks.setdefault(
                run["workflow_id"],
                run.get("status") == "completed" and run.get("conclusion") == "success",
            )
    return checks.keys() == WORKFLOWS and all(checks.values())


def manifest(sha):
    info = api(f"/git/commits/{sha}")
    if info["sha"] != sha:
        raise ValueError("Commit identity mismatch.")
    tree_id = commit(info["tree"]["sha"])
    tree = api(f"/git/trees/{tree_id}?recursive=1")
    if tree["truncated"] or tree["sha"] != tree_id:
        raise ValueError("Incomplete Git tree.")
    blobs = {}
    size = 0
    for item in tree["tree"]:
        name = item["path"]
        if name not in FILES and not re.fullmatch(
            r"src/game_clip_master/(?:[a-z0-9_]+/)*[a-z0-9_]+\.py", name
        ):
            continue
        if (
            item["type"] != "blob"
            or item["mode"] != "100644"
            or name in blobs
            or re.search(r"/(?:con|nul|aux|prn|com[0-9]|lpt[0-9])(?:/|\.)", name)
            or not 0 <= item["size"] <= 2 * MIB
        ):
            raise ValueError("Unsafe update entry.")
        size += item["size"]
        blobs[name] = (commit(item["sha"]), item["size"])
    if not REQUIRED <= blobs.keys() or size > 12 * MIB or len(blobs) > 512:
        raise ValueError("Incomplete or oversized update.")
    return blobs


def download(sha, dest):
    blobs = manifest(sha)
    payload = fetch(f"https://codeload.github.com/{REPO}/zip/{sha}", 32 * MIB)
    prefix = f"OpenCLIP-{sha}/"
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        # Materialize only validated Git paths. Ignore all other archive members.
        for name, (oid, size) in blobs.items():
            entry = archive.getinfo(prefix + name)
            if entry.file_size != size:
                raise ValueError("Unexpected update file size.")
            body = archive.read(entry)
            digest = hashlib.sha1(
                f"blob {size}\0".encode() + body, usedforsecurity=False
            ).hexdigest()
            if len(body) != size or digest != oid:
                raise ValueError("Git blob integrity check failed.")
            file = dest / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as stream:
                stream.write(body)


def requirements(folder):
    project = tomllib.loads((folder / "pyproject.toml").read_text("utf-8"))["project"]
    return [
        project["requires-python"],
        project["dependencies"],
        *[
            project["optional-dependencies"][k]
            for k in ("desktop", "capture-win", "openvino", "inspect")
        ],
    ]


def smoke(root, candidate):
    subprocess.run(
        [
            root / ".venv-gcm" / "Scripts" / "python.exe",
            "-I",
            root / "tools" / "launch_windows.py",
            "--check",
            candidate,
        ],
        cwd=root,
        timeout=90,
        check=True,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def update(root, *, automatic=False):
    base = selected(root)
    sha = head()
    if sha == base:
        return f"Up to date on {sha[:8]}."
    if not passed(sha):
        return "Waiting for both main workflows to pass. Your current build is unchanged."
    comparison = api(f"/compare/{base}...{sha}?per_page=1")
    if comparison["status"] != "ahead" or comparison["merge_base_commit"]["sha"] != base:
        raise ValueError("This build does not follow the installed commit. Use a fresh kit.")
    versions = root / "versions"
    versions.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=versions) as work:
        dest = Path(work) / "candidate"
        download(sha, dest)
        if requirements(dest) != requirements(root):
            return "Dependencies changed. Install the latest complete Windows kit."
        smoke(root, dest)
        if (
            head() != sha
            or selected(root) != base
            or (automatic and not (root / "automatic").is_file())
        ):
            return "Update cancelled or a newer build arrived. Check again later."
        target = versions / sha
        if target.exists():
            # Restore original can leave a previous copy. Avoid trusting or deleting it.
            target.rename(versions / f"{sha}-old-{uuid4().hex[:8]}")
        dest.rename(target)
        state = Path(work) / "active.json"
        state.write_text(json.dumps({"sha": sha}), encoding="utf-8")
        state.replace(root / "active.json")
    return f"Build {sha[:8]} is ready. Close and open Clip Master from Start to use it."
