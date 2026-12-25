"""Normalize clips independently to keep decoder memory bounded on long timelines."""

import math
import os
import shutil
import subprocess
import time
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from ..media import FFMPEG, LOCAL, local_path, probe, run
from ..processes import start_tool
from ..styles import grade
from . import load
from .camera import pan
from .captions import sequence, write_subtitles
from .encoding import PORTRAIT, frame_size, reset_encoder_cache, select_encoder
from .mixer import mix_audio, resolve_mix, source_tracks

ENCODE_TIMEOUT = 3600


@cache
def separate_audio_input():
    """FFmpeg 8.0 can stall when two trim filters finish on one demuxer."""
    from ..doctor import version_pair

    return version_pair(run(["ffmpeg", "-version"], 10)) == (8, 0)


def seek_cut(clip):
    """Keep original timestamps until the trim, even on a coarse track time base."""
    # Unindexed transport streams can seek past the last decodable keyframe.
    # Decode a bounded lead-in. cut_clock and atrim still use the actual marks.
    preroll = 10 if Path(clip["source"]).suffix.lower() == ".ts" else 0
    seek = max(0, clip["start"] - preroll)
    return ["-copyts", "-start_at_zero", "-noaccurate_seek", "-ss", f"{seek:.9f}"]


def cut_clock(clip, fps):
    """Sample the frame displayed at In, including a cut inside the final frame."""
    # -noaccurate_seek retains the preceding keyframe and the picture active at In.
    # Trim before resampling so no frame starting at or after Out can be held.
    # Use microseconds for fractional ends. Offset one tick before rounding up
    # so e.g. 2/30 -> 66667 us still lands on output frame 2, not frame 3.
    end = f"trim=end_pts={round(clip['end'] * 1e6)}," if "end" in clip else ""
    origin = round(clip["start"] * 1e6) + 1
    return (
        f"settb=AVTB,{end}setpts=PTS-{origin},fps={fps}:start_time=0:round=up:eof_action=pass,"
        "tpad=stop_mode=clone:stop=2"
    )


def framing(ratio, short_side, portrait="crop", clip=None, *, still=False):
    if portrait not in PORTRAIT:
        raise ValueError("Invalid portrait framing")
    long_side = short_side * 16 // 9
    if ratio == "16:9":
        size = f"{long_side}:{short_side}"
        return f"scale={size}:force_original_aspect_ratio=decrease,pad={size}:(ow-iw)/2:(oh-ih)/2"
    size = f"{short_side}:{long_side}"
    if portrait == "fit":
        # Reduce the background before blurring so a 4K export stays affordable.
        return (
            "split[back][front];"
            "[back]scale=180:320:force_original_aspect_ratio=increase,crop=180:320,"
            f"gblur=sigma=8,eq=brightness=-0.17,scale={size},setsar=1[blur];"
            f"[front]scale={size}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            "setsar=1[game];[blur][game]overlay=(W-w)/2:(H-h)/2:shortest=1"
        )
    crop = f"scale={size}:force_original_aspect_ratio=increase,crop={size}"
    if portrait == "track" and clip and clip.get("track"):
        return f"setpts=PTS-STARTPTS,{crop}:x='(iw-ow)*({pan(clip, still)})'"
    return crop


def frame_counts(clips, fps):
    """Round the assembled playhead, never the duration of each cut in isolation."""
    previous = 0
    elapsed = 0.0
    for clip in clips:
        length = clip["end"] - clip["start"]
        if length < 1 / fps - 1e-7:
            raise ValueError("A clip must contain at least one output frame")
        elapsed += length
        boundary = math.floor(elapsed * fps + 0.5 + 1e-8)
        yield boundary - previous
        previous = boundary


def transitions(clips, counts, i, fps):
    """Pair outgoing and incoming effects without changing the edit clock."""
    filters = []
    for incoming, join in ((True, i), (False, i + 1)):
        if not 0 < join < len(clips):
            continue
        kind = clips[join].get("transition", "cut")
        span = min(max(2, round(fps * 0.16)), counts[join - 1] // 3, counts[join] // 3)
        if kind == "cut" or span < 2:
            continue
        if kind == "blur":
            # Progressively defocus across the seam. Limit work to the affected frames.
            for offset, sigma in ((0, 8), (span // 2, 3)):
                a, b = offset, (span // 2 if not offset else span) - 1
                if not incoming:
                    a, b = counts[i] - 1 - b, counts[i] - 1 - a
                filters.append(f"gblur=sigma={sigma}:enable='between(n,{a},{b})'")
        else:
            color = {"dip": "black", "teal": "0x135456"}[kind]
            start = 0 if incoming else counts[i] - 1 - span
            action = "in" if incoming else "out"
            filters.append(f"fade=t={action}:s={start}:n={span}:c={color}")
    return "".join("," + part for part in filters)


def encode(args, controls, elapsed, total, log):
    if controls is None:
        run(args, ENCODE_TIMEOUT)
        return
    if controls.stop.is_set():
        raise InterruptedError("Export cancelled")
    # A progress file avoids blocking on a pipe while the encoder is busy.
    deadline = time.monotonic() + ENCODE_TIMEOUT
    with start_tool(
        [*args[:-1], "-progress", str(log), args[-1]],
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    ) as process:
        try:
            position = 0
            while True:
                if controls.stop.is_set():
                    raise InterruptedError("Export cancelled")
                if time.monotonic() > deadline:
                    raise TimeoutError("Encoder timed out")
                try:
                    _, errors = process.communicate(timeout=0.25)
                    if process.returncode:
                        raise RuntimeError(errors[-1800:] or "Video encoding failed.")
                    return
                except subprocess.TimeoutExpired:
                    if log.exists():
                        with log.open(encoding="utf-8", errors="replace") as stream:
                            stream.seek(position)
                            for line in stream:
                                key, _, value = line.strip().partition("=")
                                if key == "out_time_us" and value.isdigit():
                                    controls.report(elapsed + int(value) / 1e6, total, 0)
                            position = stream.tell()
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()


class HardwareEncodeError(RuntimeError):
    """An encoder failed on real frames after its synthetic probe succeeded."""


def storage_error(details):
    return any(
        issue in details
        for issue in (
            "no space left",
            "permission denied",
            "disk full",
            "disk is full",
            "not enough space on the disk",
            "read-only file system",
            "disk quota exceeded",
        )
    )


def encode_part(encoder, args, controls, elapsed, total, log):
    try:
        encode(args, controls, elapsed, total, log)
    except RuntimeError as exc:
        details = str(exc).lower()
        if controls and controls.stop.is_set():
            raise InterruptedError("Export cancelled") from exc
        if not encoder.hardware or storage_error(details):
            raise
        # Only retry errors attributed to video encoding. A failed input, audio
        # track or full disk should not trigger a second complete render.
        if not any(
            marker in details
            for marker in (
                encoder.name,
                "nvenc",
                "mfxvideo",
                "amf failed",
                "error opening encoder for output stream #0:0",
                "error while opening encoder",
                "device lost",
                "device removed",
            )
        ):
            raise
        reset_encoder_cache()
        raise HardwareEncodeError(encoder.name) from exc


def render(
    edl_path,
    output,
    short_side=None,
    style=None,
    *,
    controls=None,
    codec=None,
    device=None,
    portrait=None,
    on_encoder=None,
):
    edl_path = local_path(local_path(edl_path).resolve())
    output = local_path(local_path(output).resolve())
    edl = load(edl_path)
    device = edl.get("encode_on", "auto") if device is None else device
    codec = edl.get("video_codec", "h264") if codec is None else codec
    options = (edl, edl_path, output, short_side, style, controls, codec, portrait)
    if controls:
        controls.metrics.pop("encoder", None)
        controls.metrics.pop("fallback_from", None)
    try:
        name = _render_once(*options, device)
    except HardwareEncodeError as exc:
        if device != "auto":
            raise RuntimeError(
                f"{exc} failed during export. Try Auto or CPU in MP4 settings. {exc.__cause__}"
            ) from exc
        if controls:
            if controls.stop.is_set():
                raise InterruptedError("Export cancelled") from exc
            controls.metrics.pop("encoder", None)
            controls.metrics["fallback_from"] = str(exc)
            controls.report(0, 1, 0)
        # All parts from the failed attempt are gone. Never splice segments
        # made by two encoders or substitute a different codec.
        name = _render_once(*options, "cpu")
    if on_encoder:
        on_encoder(name)
    return edl["project"]


def _render_once(edl, edl_path, output, short_side, style, controls, codec, portrait, device):
    filters = grade(style if style is not None else edl.get("style", "Auto"))
    if short_side is None:
        short_side = edl.get("short_side", 1080)
    elapsed = 0.0
    if output.suffix.lower() != ".mp4" or output.exists():
        raise ValueError("Supply a new .mp4 output path")
    if short_side % 18 or not 18 <= short_side <= 2160:
        raise ValueError("Short side must be a multiple of 18 between 18 and 2160")
    sources = {}
    for clip in edl["clips"]:
        if controls and controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        source = edl_path.parent / clip["source"]
        if source not in sources:
            sources[source] = probe(source)
        if clip["end"] > sources[source].duration + 0.001:
            raise ValueError(f"End exceeds video duration for {source}")
    mix = resolve_mix(edl.get("mix", {}), edl_path.parent)
    audio = any(m.audio for m in sources.values())
    if mix:
        audio = any(mix.get(lane, {}).get("volume", 0) for lane in ("music", "voice")) or (
            audio and any(mix.get(lane, {}).get("volume", 0) for lane in ("game", "mic"))
        )
    fps = int(edl["output_fps"])
    counts = list(frame_counts(edl["clips"], fps))
    expected = sum(counts) / fps
    direct = len(counts) == 1 and not mix
    separate = audio and separate_audio_input()
    # Subtitles follow both source handles on a direct export, but only
    # the concat input on the final pass of a montage with default audio.
    sub_index = 2 if direct and separate else 1
    inputs, maps = [], ["-map", "0:V:0", "-map", "0:a:0?"]
    if mix and audio:
        inputs, maps, sub_index = mix_audio(mix, expected)
    portrait = edl.get("portrait_fit", "crop") if portrait is None else portrait
    size = frame_size(edl["aspect_ratio"], short_side)
    encoder = select_encoder(codec, device, size, fps)
    if controls:
        controls.metrics["encoder"] = encoder.name
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as work:
        folder = Path(work)
        completed = folder / "finished.mp4"
        subtitles = []
        if edl.get("include_captions", True) and any(sequence(edl["clips"])):
            track = folder / "captions.srt"
            write_subtitles(edl["clips"], track)
            inputs.extend(["-f", "srt", "-i", str(track)])
            subtitles = [
                "-map",
                f"{sub_index}:s:0",
                "-c:s",
                "mov_text",
                "-metadata:s:s:0",
                "handler_name=Captions",
                "-disposition:s:0",
                "default",
            ]
        mp4_options = [
            # Share only metadata explicitly set in the editor. A direct cut
            # otherwise inherits the source title, device details and chapters.
            "-map_metadata",
            "-1",
            "-map_metadata:s",
            "-1",
            "-map_chapters",
            "-1",
            "-video_track_timescale",
            str(fps),
            *(["-tag:v", "hvc1"] if codec == "hevc" else []),
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            *[
                arg
                for field in ("title", "description")
                if edl.get(field)
                for arg in ("-metadata", f"{field}={edl[field]}")
            ],
        ]
        # One source cut with the default audio needs no intermediate MKV,
        # PCM pass or second FFmpeg process. Keep the staged montage path for
        # distinct input formats, multiple cuts and custom audio graphs.
        names = []
        for i, clip in enumerate(edl["clips"]):
            fit = framing(edl["aspect_ratio"], short_side, portrait, clip)
            source = sources[edl_path.parent / clip["source"]]
            clock = cut_clock(clip, fps)
            start, end = f"{clip['start']:.9f}", f"{clip['end']:.9f}"
            length = counts[i] / fps
            effects = transitions(edl["clips"], counts, i, fps)
            part = folder / f"part-{i}.mkv"
            # When a cut rounds up, hold its last frame and pad audio instead of
            # leaking footage or speech past the user's Out point.
            split_input = separate and source.audio
            args = [*FFMPEG, *LOCAL, *seek_cut(clip)]
            if split_input:
                # Keep video pre-roll for exact first-frame selection. Give
                # audio a separate, duration-limited reader in the same process.
                args += ["-an", "-threads:v", "1"]
            args += ["-i", str(source.path)]
            if split_input:
                args += [
                    *LOCAL,
                    "-vn",
                    "-ss",
                    start,
                    "-t",
                    f"{clip['end'] - clip['start']:.9f}",
                    "-i",
                    str(source.path),
                ]
            audio_index = 1 if split_input else 0
            audio_maps = source_tracks(mix, source, audio_index) if audio else []
            if f"{audio_index + 1}:a:0" in audio_maps:
                # Keep synthetic tracks finite even when the muxer waits on a
                # different stream before it can apply the output time limit.
                args += [
                    "-itsoffset",
                    start,
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=r=48000:cl=stereo:d={length:.9f}",
                ]
            if direct:
                args.extend(inputs)
            video_start = len(args)
            args += [
                "-map",
                "0:V:0",
                "-vf",
                f"{clock},{fit},setsar=1{filters}{effects}",
                *encoder.args(),
            ]
            video_end = len(args)
            if audio:
                args += [
                    *audio_maps,
                    "-af",
                    f"atrim=start={start}:end={end},asetpts=PTS-{start}/TB,"
                    f"aresample=async=1:first_pts=0,apad=whole_dur={length:.9f}",
                    "-ac",
                    "2",
                    "-ar",
                    "48000",
                    *([] if direct else ["-c:a", "pcm_s16le"]),
                ]
            if direct:
                args += [*subtitles, "-t", str(length), *mp4_options, str(completed)]
            else:
                args += ["-t", str(length), str(part)]
            log = folder / f"part-{i}.log"
            # Keep decoded surfaces in GPU memory when no CPU image effect
            # or crop is needed. Decode support varies independently of NVENC.
            if (
                direct
                and encoder.name.endswith("_nvenc")
                and not filters
                and edl["aspect_ratio"] == "16:9"
                and source.width * 9 == source.height * 16
                and source.codec in ("h264", "hevc", "av1")
            ):
                width, height = size
                cuda = [
                    *FFMPEG,
                    "-hwaccel",
                    "cuda",
                    "-hwaccel_output_format",
                    "cuda",
                    *args[len(FFMPEG) : video_start],
                    "-map",
                    "0:V:0",
                    "-vf",
                    f"{clock},scale_cuda={width}:{height}:format=nv12,setsar=1",
                    "-c:v",
                    encoder.name,
                    "-bf",
                    "0",
                    *encoder.flags,
                    *args[video_end:],
                ]
                try:
                    encode(cuda, controls, elapsed, expected, log)
                except RuntimeError as exc:
                    if controls and controls.stop.is_set():
                        raise InterruptedError("Export cancelled") from None
                    if storage_error(str(exc).lower()):
                        raise
                    completed.unlink(missing_ok=True)
                    encode_part(encoder, args, controls, elapsed, expected, folder / "retry.log")
            else:
                encode_part(encoder, args, controls, elapsed, expected, log)
            elapsed += length
            if controls:
                controls.report(elapsed, expected, i + 1)
            # Pin the next cut to the edit clock instead of accumulating container rounding.
            names.append(f"file '{part.name}'\nduration {length:.9f}\n")
        if not direct:
            manifest = folder / "parts.txt"
            manifest.write_text("".join(names), encoding="ascii")
            encode(
                [
                    *FFMPEG,
                    "-f",
                    "concat",
                    "-safe",
                    "1",
                    "-i",
                    str(manifest),
                    *inputs,
                    *maps,
                    *subtitles,
                    "-c:v",
                    "copy",
                    *mp4_options,
                    str(completed),
                ],
                controls,
                expected,
                expected,
                folder / "finish.log",
            )
        result = probe(completed)
        if controls and controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        if result.codec != codec or (result.width, result.height) != size or result.audio != audio:
            raise RuntimeError(
                "Rendered codec, dimensions or audio differ from the requested output"
            )
        if result.frames != sum(counts) or abs(result.duration - expected) > 0.5 / fps + 0.001:
            raise RuntimeError("Rendered frame count or duration differs from the edit list")
        publish(completed, output)
    return encoder.name


def publish(completed, output):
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


def remux(source, output, controls=None):
    """Package a whole saved replay, retaining every audio track, without decoding."""
    output = local_path(local_path(output).resolve())
    if output.suffix.lower() != ".mp4" or output.exists():
        raise ValueError("Supply a new .mp4 output path")
    media = probe(source)
    if media.codec not in ("h264", "hevc", "av1"):
        raise ValueError("Use the editor to convert this video codec.")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as work:
        temp = Path(work) / "ready.mp4"
        try:
            encode(
                [
                    *FFMPEG,
                    *LOCAL,
                    "-i",
                    str(media.path),
                    "-map",
                    "0:V:0",
                    "-map",
                    "0:a?",
                    "-map_metadata",
                    "-1",
                    "-map_metadata:s",
                    "-1",
                    "-map_chapters",
                    "-1",
                    "-c",
                    "copy",
                    *(["-tag:v", "hvc1"] if media.codec == "hevc" else []),
                    "-movflags",
                    "+faststart",
                    str(temp),
                ],
                controls,
                0,
                media.duration,
                Path(work) / "remux.log",
            )
        except RuntimeError as exc:
            raise RuntimeError(
                "Could not copy all tracks into MP4. Try the normal editor export."
            ) from exc
        check = probe(temp)
        if controls and controls.stop.is_set():
            raise InterruptedError("Export cancelled")
        if (
            check.audio_count != media.audio_count
            or check.codec != media.codec
            or (check.width, check.height) != (media.width, media.height)
            or abs(check.duration - media.duration) > 0.15
            or (media.frames and check.frames != media.frames)
        ):
            raise RuntimeError("Source and MP4 do not match. Try the normal editor export.")
        publish(temp, output)
