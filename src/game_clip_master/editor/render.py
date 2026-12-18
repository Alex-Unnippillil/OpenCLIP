"""Normalize clips independently to keep decoder memory bounded on long timelines."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from ..media import FFMPEG, LOCAL, local_path, probe, run
from ..styles import grade
from . import load


def render(edl_path, output, short_side=1080, style="Auto"):
    filters = grade(style)
    edl_path = local_path(local_path(edl_path).resolve())
    output = local_path(local_path(output).resolve())
    edl = load(edl_path)
    if output.suffix.lower() != ".mp4" or output.exists():
        raise ValueError("Supply a new .mp4 output path")
    if short_side % 18 or not 18 <= short_side <= 2160:
        raise ValueError("Short side must be a multiple of 18 between 18 and 2160")
    sources = {}
    for clip in edl["clips"]:
        source = edl_path.parent / clip["source"]
        if source not in sources:
            sources[source] = probe(source)
        if clip["end"] > sources[source].duration + 0.001:
            raise ValueError(f"End exceeds video duration for {source}")
    audio = any(m.audio for m in sources.values())
    fps = int(edl["output_fps"])
    long_side = short_side * 16 // 9
    if edl["aspect_ratio"] == "16:9":
        size = f"{long_side}:{short_side}"
        fit = f"scale={size}:force_original_aspect_ratio=decrease,pad={size}:(ow-iw)/2:(oh-ih)/2"
    else:
        size = f"{short_side}:{long_side}"
        fit = f"scale={size}:force_original_aspect_ratio=increase,crop={size}"
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as work:
        folder = Path(work)
        names = []
        for i, clip in enumerate(edl["clips"]):
            source = sources[edl_path.parent / clip["source"]]
            length = clip["end"] - clip["start"]
            if length < 1 / fps - 1e-7:
                raise ValueError("A clip must contain at least one output frame")
            part = folder / f"part-{i}.mkv"
            args = [*FFMPEG, *LOCAL, "-ss", str(clip["start"]), "-i", str(source.path)]
            if audio and not source.audio:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            args += [
                "-map",
                "0:v:0",
                "-vf",
                f"{fit},setsar=1,fps={fps}{filters}",
                "-c:v",
                "libx264",
                "-bf",
                "0",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
            ]
            if audio:
                args += [
                    "-map",
                    "0:a:0" if source.audio else "1:a:0",
                    "-af",
                    "apad",
                    "-ac",
                    "2",
                    "-ar",
                    "48000",
                    "-c:a",
                    "pcm_s16le",
                ]
            run([*args, "-t", str(length), str(part)], 3600)
            names.append(f"file '{part.name}'\n")
        manifest = folder / "parts.txt"
        manifest.write_text("".join(names), encoding="ascii")
        completed = folder / "finished.mp4"
        run(
            [
                *FFMPEG,
                "-f",
                "concat",
                "-safe",
                "1",
                "-i",
                str(manifest),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(completed),
            ],
            3600,
        )
        result = probe(completed)
        expected = sum(c["end"] - c["start"] for c in edl["clips"])
        if abs(result.duration - expected) > len(edl["clips"]) / fps + 0.05:
            raise RuntimeError("Rendered duration differs from the edit list")
        # Publish only a complete export, without a race that could overwrite a file.
        try:
            os.link(completed, output)
        except FileExistsError:
            raise
        except OSError:
            # exFAT has no hard links. Exclusive creation still protects existing files.
            with completed.open("rb") as src, output.open("xb") as dst:
                try:
                    shutil.copyfileobj(src, dst)
                except BaseException:
                    dst.close()
                    output.unlink(missing_ok=True)
                    raise
    return edl["project"]
