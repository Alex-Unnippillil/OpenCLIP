"""Draft media and frame-clock handoff. Never edit original files."""

import csv
import json
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

from ..controls import Controls
from ..media import FFMPEG, LOCAL, local_path, probe, run
from . import save, validate
from .camera import pan
from .captions import sequence, write_subtitles
from .encoding import frame_size, select_encoder
from .render import encode, frame_counts

CORNERS = {"tl": "Top left", "tr": "Top right", "bl": "Bottom left", "br": "Bottom right"}


def edge(media, at, before):
    """Seek near a requested boundary. Read packet flags in bounded windows."""
    if before and at <= 0:
        return 0.0
    if not before and at >= media.duration:
        return media.duration
    base = ["ffprobe", "-v", "error", *LOCAL]
    zero = run(
        [*base, "-show_entries", "format=start_time", "-of", "csv=p=0", str(media.path)], 30
    ).strip()
    zero = 0 if zero in ("", "N/A") else float(zero)
    for radius in (4, 30, 120):
        left, right = max(0, at - radius), min(media.duration, at + radius)
        rows = run(
            [
                *base,
                "-select_streams",
                "V:0",
                "-read_intervals",
                f"{left + zero:.6f}%{right + zero + 0.001:.6f}",
                "-show_packets",
                "-show_entries",
                "packet=pts_time,flags",
                "-of",
                "csv=p=0",
                str(media.path),
            ],
            60,
        )
        keys = []
        for row in rows.splitlines():
            pts, _, flags = row.partition(",")
            if pts and pts != "N/A" and "K" in flags.split(",")[0]:
                key = round(float(pts) - zero, 6)
                if 0 <= key <= media.duration:
                    keys.append(key)
        if before:
            valid = [k for k in keys if k <= at + 1e-6]
            if valid or left == 0:
                return max(valid, default=0.0)
        else:
            valid = [k for k in keys if k >= at - 1e-6]
            if valid or right == media.duration:
                return min(valid, default=media.duration)
    raise ValueError("No nearby keyframe. Try the regular frame-accurate export.")


def stack(clip, corner, width, height, share):
    if corner not in CORNERS or not (
        10 <= width <= 60 and 10 <= height <= 60 and 30 <= share <= 45
    ):
        raise ValueError("Check the facecam rectangle and screen share.")
    x = "iw-ow" if corner.endswith("r") else "0"
    y = "ih-oh" if corner.startswith("b") else "0"
    top = 2 * round(1280 * share / 200)
    bottom = 1280 - top
    return (
        f"[0:V:0]setpts=PTS-STARTPTS,split=2[face][game];"
        f"[face]crop=trunc(iw*{width}/200)*2:trunc(ih*{height}/200)*2:{x}:{y},"
        f"scale=720:{top}:force_original_aspect_ratio=increase,crop=720:{top},setsar=1[cam];"
        f"[game]scale=720:{bottom}:force_original_aspect_ratio=increase,"
        f"crop=720:{bottom}:'(iw-ow)*({pan(clip)})':(ih-oh)/2,setsar=1[play];"
        "[cam][play]vstack=inputs=2[out]"
    )


def clean(label):
    return " ".join("".join(c if c.isprintable() else " " for c in label).split())


def handoff(plan, sources, dest):
    save(dest / "original.edl.json", plan)
    fps, clips = plan["output_fps"], plan["clips"]
    counts = list(frame_counts(clips, fps))

    def tc(frame):
        s, f = divmod(frame, fps)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02}:{m:02}:{s:02}:{f:02}"

    def stamp(frame):
        return f"{frame}/{fps}s" if frame else "0s"

    w, h = frame_size(plan["aspect_ratio"], plan.get("short_side", 1080))
    name = clean(plan.get("title") or plan["project"])
    root = ET.Element("fcpxml", version="1.10")
    resources = ET.SubElement(root, "resources")
    ET.SubElement(resources, "format", id="r1", frameDuration=stamp(1), width=str(w), height=str(h))
    ids = {}
    for i, (path, m) in enumerate(sources.items(), 2):
        ids[path] = f"r{i}"
        asset = ET.SubElement(
            resources,
            "asset",
            id=ids[path],
            name=clean(m.path.name),
            duration=stamp(math.ceil(m.duration * fps)),
            start="0s",
            hasVideo="1",
        )
        if m.audio:
            asset.set("hasAudio", "1")
            asset.set("audioSources", str(m.audio_count))
        ET.SubElement(asset, "media-rep", kind="original-media", src=m.path.as_uri())
    event = ET.SubElement(ET.SubElement(root, "library"), "event", name="Game Clip Master")
    project = ET.SubElement(event, "project", name=name)
    seq = ET.SubElement(
        project, "sequence", format="r1", duration=stamp(sum(counts)), tcFormat="NDF"
    )
    spine = ET.SubElement(seq, "spine")
    offset = 0
    edl = [f"TITLE: {name}", "FCM: NON-DROP FRAME", ""]
    chapters = []
    with (dest / "cuts.csv").open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "cut",
                "source",
                "in_seconds",
                "out_seconds",
                "record_in_frame",
                "record_out_frame",
                "label",
                "source_marker_seconds",
                "audio_tracks",
            ]
        )
        for i, (clip, length) in enumerate(zip(clips, counts, strict=True), 1):
            path = clip["source"]
            m = sources[path]
            label = clean(clip.get("label", f"Cut {i}"))
            start = min(
                math.floor(clip["start"] * fps + 0.5), max(0, math.ceil(m.duration * fps) - length)
            )
            cut = ET.SubElement(
                spine,
                "asset-clip",
                ref=ids[path],
                name=label,
                start=stamp(start),
                duration=stamp(length),
                offset=stamp(offset),
            )
            marker = clip.get("moment", clip["start"])
            at = round(marker * fps) if clip["start"] <= marker < clip["end"] else start
            ET.SubElement(
                cut,
                "marker",
                start=stamp(max(start, min(at, start + length - 1))),
                duration=stamp(1),
                value=label,
            )
            clocks = " ".join(tc(t) for t in (start, start + length, offset, offset + length))
            edl.extend(
                [
                    f"{i:03}  AX       V     C        {clocks}",
                    f"* FROM CLIP NAME: {clean(m.path.name)}",
                    "",
                ]
            )
            chapters.append(f"{tc(offset).rsplit(':', 1)[0]} {label}")
            writer.writerow(
                [
                    i,
                    clean(str(m.path)),
                    clip["start"],
                    clip["end"],
                    offset,
                    offset + length,
                    "'" + label if label.startswith(("=", "+", "-", "@")) else label,
                    clip.get("moment", ""),
                    m.audio_count,
                ]
            )
            if any(sequence([clip])):
                write_subtitles([clip], dest / f"cut-{i:03}.srt")
                write_subtitles([clip | dict(start=0)], dest / f"source-time-{i:03}.srt")
            offset += length
    ET.indent(root)
    (dest / "timeline.fcpxml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'
        + ET.tostring(root, encoding="unicode"),
        encoding="utf8",
    )
    if (
        fps in (24, 25, 30)
        and len(clips) <= 999
        and max(sum(counts) / fps, max(c["end"] for c in clips)) < 86400
    ):
        (dest / "timeline.edl").write_text("\n".join(edl), encoding="utf8")
    (dest / "chapters.txt").write_text("\n".join(chapters) + "\n", encoding="utf8")
    if any(sequence(clips)):
        for ext in ("srt", "ass"):
            write_subtitles(clips, dest / f"timeline.{ext}", plan["aspect_ratio"])


def export(
    plan,
    destination,
    mode,
    *,
    controls=None,
    corner="tl",
    width=25,
    height=25,
    share=35,
    device="auto",
):
    validate(plan)
    controls = controls or Controls()
    dest = local_path(local_path(destination).resolve())
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new folder.")
    if mode not in ("copy", "stack", "proxy", "handoff"):
        raise ValueError("Choose a draft format.")
    clips = plan["clips"]
    sources = {}
    for clip in clips:
        if controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        path = clip["source"]
        if path not in sources:
            sources[path] = probe(path)
        if clip["end"] > sources[path].duration + 0.001:
            raise ValueError("A cut extends past its source.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = sum(c["end"] - c["start"] for c in clips)
    elapsed = 0
    rows = []
    with TemporaryDirectory(dir=dest.parent) as temp:
        folder = Path(temp) / "ready"
        folder.mkdir()
        if mode == "handoff":
            handoff(plan, sources, folder)
        else:
            for i, c in enumerate(clips, 1):
                if controls.stop.is_set():
                    raise InterruptedError("Export cancelled")
                m = sources[c["source"]]
                a, b = c["start"], c["end"]
                if mode == "copy":
                    a, b = edge(m, a, True), edge(m, b, False)
                out = folder / f"{mode}-{i:03}.{'mkv' if mode == 'copy' else 'mp4'}"
                args = [
                    *FFMPEG,
                    *LOCAL,
                    "-ss",
                    f"{a:.6f}",
                    "-i",
                    str(m.path),
                    "-t",
                    f"{b - a:.6f}",
                    "-map_metadata",
                    "-1",
                    "-map_metadata:s",
                    "-1",
                    "-map_chapters",
                    "-1",
                ]
                if mode == "copy":
                    args += [
                        "-map",
                        "0:V:0",
                        "-map",
                        "0:a?",
                        "-c:v",
                        "copy",
                        "-c:a",
                        "copy",
                        "-avoid_negative_ts",
                        "make_zero",
                    ]
                else:
                    fps = min(30, plan["output_fps"])
                    if mode == "stack":
                        args += [
                            "-filter_complex",
                            stack(c, corner, width, height, share),
                            "-map",
                            "[out]",
                        ]
                        size = (720, 1280)
                    else:
                        size = (640, 360)
                        args += [
                            "-map",
                            "0:V:0",
                            "-vf",
                            "scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1",
                            "-g",
                            str(fps),
                        ]
                    encoder = select_encoder("h264", device, size, fps)
                    args += [
                        "-r",
                        str(fps),
                        *encoder.args(),
                        "-map",
                        "0:a?",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "160k",
                        "-movflags",
                        "+faststart",
                    ]
                args.append(str(out))
                encode(args, controls, elapsed, total, Path(temp) / f"progress-{i}.txt")
                info = probe(out)
                if info.audio_count != m.audio_count or info.duration + 0.25 < b - a:
                    raise RuntimeError("Incomplete draft. Use the main export.")
                if mode == "copy" and info.codec != m.codec:
                    raise RuntimeError("Copy changed the codec.")
                if mode != "copy" and (info.width, info.height) != size:
                    raise RuntimeError("Unexpected draft dimensions.")
                rows.append(
                    dict(
                        file=out.name,
                        requested=[c["start"], c["end"]],
                        selected=[a, b],
                        duration=info.duration,
                        audio_tracks=info.audio_count,
                        argv=[*args[:-1], str(dest / out.name)],
                    )
                )
                elapsed += c["end"] - c["start"]
                controls.report(elapsed, total, i)
            (folder / "commands.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
        if controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        if dest.exists():
            raise FileExistsError("Folder already exists.")
        os.rename(folder, dest)
    return dest
