"""Publish one reviewed set of files. Keep drafts, paths and original metadata private."""

from tempfile import TemporaryDirectory

from ..media import local_path
from . import load
from .captions import sequence, write_subtitles
from .finishing import save_thumbnail
from .render import render

VIDEO_NAME = "Highlight.mp4"


def export_package(edit, destination, cover, *, controls=None, on_encoder=None):
    destination = local_path(destination)
    parent = local_path(destination.parent.resolve(strict=True))
    folder = parent / destination.name
    if not parent.is_dir() or not destination.name or folder.exists() or folder.is_symlink():
        raise ValueError("Choose a new package folder on a local drive.")
    plan = load(edit)
    if controls and controls.stop.is_set():
        raise InterruptedError("Export cancelled")
    with TemporaryDirectory(dir=parent, prefix=".gcm-") as tmp:
        staged = local_path(tmp) / "ready"
        staged.mkdir()
        save_thumbnail(staged / "Thumbnail.png", cover)
        post = "\n\n".join(
            plan[k].strip() for k in ("title", "description") if plan.get(k, "").strip()
        )
        if post:
            (staged / "Post.txt").write_text(post + "\n", encoding="utf-8")
        if plan.get("include_captions", True) and any(sequence(plan["clips"])):
            write_subtitles(plan["clips"], staged / "Captions.srt")
        project = render(edit, staged / VIDEO_NAME, controls=controls, on_encoder=on_encoder)
        if controls and controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        if folder.exists() or folder.is_symlink():
            raise FileExistsError("That package name is already in use.")
        staged.rename(folder)
    return project
