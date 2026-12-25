"""Continuous, bounded-duration manual recording. Keep video if audio muxing fails."""

import os
import subprocess
import wave
from contextlib import ExitStack, closing
from itertools import chain
from tempfile import TemporaryFile

import numpy as np

from .buffer.encoder import negotiate
from .capture import resize
from .capture.audio import AudioTrack, check_input
from .capture.windows import Live
from .editor import save
from .highlights import Detector, select
from .media import FFMPEG, LOCAL, local_path, probe, run
from .processes import run_tool, start_tool


def inspect_recordings(paths, controls):
    """Probe each distinct local file once before publishing any of the selection."""
    if not paths:
        raise ValueError("Choose at least one recording.")
    clips = []
    durations = {}
    for index, path in enumerate(paths, 1):
        if controls.stop.is_set():
            raise InterruptedError("Import cancelled")
        source = local_path(path)
        try:
            source = local_path(source.resolve(strict=True))
            if source not in durations:
                durations[source] = probe(source).duration
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            raise ValueError(f"Cannot import {source.name}. {exc}") from exc
        clips.append(dict(source=str(source), start=0, end=durations[source]))
        controls.report(index, len(paths), index)
    if controls.stop.is_set():
        raise InterruptedError("Import cancelled")
    return clips


def publish_recordings(store, clips):
    """Keep a whole selection as a single, reopenable edit without invented event markers."""
    store.start(clips[0]["source"] if len(clips) == 1 else f"{len(clips)} recordings")
    path = store.folder / "highlights.edl.json"
    save(path, dict(project=store.session, clips=clips, aspect_ratio="16:9", output_fps=30))
    store.import_clips(c | dict(moment=0, label="Imported", score=1.0) for c in clips)
    return path


def add_media(store, path, label, source=None, fps=30, *, seconds_after=None):
    media = probe(path)
    if not store.session:
        store.start(source or media.path)
    clip = {"source": str(media.path), "start": 0, "end": media.duration}
    if seconds_after is not None and 0 <= seconds_after < media.duration:
        # OBS gives us the file, not a game clock. Approximate the marker
        # relative to the save request without trimming either end.
        moment = max(0, media.duration - max(seconds_after, 1 / fps))
        clip.update(label=label, moment=moment, score=1.0)
    elif seconds_after is not None:
        label = "OBS Replay"
    key = store.event(clip.get("moment", 0), label, 1.0)
    store.attach(key, 0, media.duration, media.path)
    plan = store.folder / "highlights.edl.json"
    save(
        plan,
        {
            "project": store.session,
            "aspect_ratio": "16:9",
            "output_fps": fps,
            "clips": [clip],
        },
    )
    result = {"session": store.session, "edl": str(plan), "events": 1, "output": str(media.path)}
    if "moment" in clip:
        result["event_label"] = label + "   ·   "
    return result


def inspect_capture(path, expected, stop):
    """Decode the disposable recording. Never retain screen pixels in diagnostics."""
    if stop.is_set():
        raise InterruptedError("Capture test cancelled")
    # 64 x 36 x 240 frames is at most 540 KiB at the highest supported test rate.
    result = run_tool(
        [
            *FFMPEG,
            "-xerror",
            *LOCAL,
            "-i",
            str(path),
            "-map",
            "0:V:0",
            "-vf",
            "scale=64:36:flags=area,format=gray",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(expected),
            "-f",
            "rawvideo",
            "-threads:v",
            "1",
            "pipe:1",
        ],
        capture_output=True,
        timeout=25,
    )
    if stop.is_set():
        raise InterruptedError("Capture test cancelled")
    if result.returncode or len(result.stdout) != 64 * 36 * expected:
        raise RuntimeError(
            "Could not decode the complete capture test. Try another capture method."
        )
    samples = np.frombuffer(result.stdout, dtype=np.uint8).reshape(expected, -1)
    # A static desktop and a stalled adapter can look identical. Report only
    # what was visible in the clip, without treating pixel changes as game FPS.
    if samples.max() <= 8:
        return "dark"
    changes = np.ptp(samples, axis=0)
    return "changing" if np.count_nonzero(changes >= 12) >= 8 else "static"


def check_capture(source, controls, width, fps, encoder):
    """Use the real recording pipeline in a disposable library with audio disabled."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .storage import Store

    with TemporaryDirectory(prefix="gcm-test-") as tmp:
        with Store(Path(tmp)) as store:
            result = record(
                store,
                source,
                controls,
                width,
                fps,
                2,
                None,
                preferences={"capture_encoder": encoder},
            )
        if controls.stop.is_set():
            raise InterruptedError("Capture test cancelled")
        media = probe(result["output"])
        count = round(result["captured_seconds"] * fps)
        # A late callback can skip the last tick before the two-second cutoff.
        if media.audio or not 1.8 * fps <= count <= 2 * fps:
            raise RuntimeError("Capture test incomplete. Try 720p at 30 fps.")
        picture = inspect_capture(media.path, count, controls.stop)
        return {
            key: result[key] for key in ("captured_seconds", "encoder", "repeated_frames")
        } | dict(width=media.width, height=media.height, picture=picture)


def record(store, source, controls, width, fps, max_seconds, device=None, *, preferences=None):
    if not (0 < max_seconds <= 7200 and 1 <= fps <= 120 and width >= 2):
        raise ValueError("Check recording duration and quality")
    if device is not None and device < 0:
        raise ValueError("Select an explicit input device")
    if isinstance(source, Live):
        source.prepare(controls.stop, width)
    store.start("Manual recording")
    video = store.folder / "recording.mkv"
    sound = store.folder / "input.wav"
    options = preferences or {}
    detector = Detector(options["sensitivity"]) if options.get("auto_moments") else None
    repeated = 0
    count = 0
    track = None
    with ExitStack() as stack:
        frames = stack.enter_context(closing(source.frames()))
        first = next(frames, None)
        if first is None or controls.stop.is_set():
            raise InterruptedError("No frames recorded")
        h, w = first.rgb.shape[:2]
        width = min(w, width) // 2 * 2
        height = max(2, round(h * width / w / 2) * 2)
        codec, flags = negotiate(options.get("capture_encoder", "auto"), width, height, fps)
        pressed, shortcut_failed = controls.open_shortcut(
            stack, bool(detector and options.get("hotkey"))
        )
        errors = stack.enter_context(TemporaryFile())
        args = [
            *FFMPEG,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-video_size",
            f"{width}x{height}",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
            "-an",
            *flags,
            str(video),
        ]
        proc = start_tool(
            args,
            stdin=subprocess.PIPE,
            stderr=errors,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            start_new_session=os.name != "nt",
        )
        try:
            if device is not None:
                if preferences is not None:
                    check_input(device, preferences.get("input_label"))
                writer = stack.enter_context(wave.open(str(sound), "wb"))
                writer.setparams((1, 2, AudioTrack.rate, 0, "NONE", "not compressed"))
                track = stack.enter_context(AudioTrack(device, 6))
                audio_pos = 0
            previous = None
            try:
                for frame in chain([first], frames):
                    if frame.time >= max_seconds or controls.stop.is_set():
                        break
                    index = round(frame.time * fps)
                    if index < count:
                        continue
                    if index - count > fps * 2:
                        raise RuntimeError("Encoding fell behind. Reduce manual quality.")
                    rgb = frame.rgb
                    rgb = resize(rgb, (width, height))
                    current = memoryview(np.ascontiguousarray(rgb)).cast("B")
                    while count < index:
                        proc.stdin.write(previous if previous is not None else current)
                        count += 1
                        repeated += 1
                    proc.stdin.write(current)
                    previous = current
                    count += 1
                    if detector:
                        if pressed() or controls.mark.is_set():
                            controls.mark.clear()
                            detector.mark(index / fps)
                        if index / fps + 1e-7 >= detector.due:
                            detector.sample(
                                index / fps, rgb, track.take_peak() if track else frame.audio
                            )
                    if track and track.count - audio_pos >= track.rate:
                        end = track.count
                        writer.writeframesraw(track.samples(audio_pos, end))
                        audio_pos = end
                    if count == 1 or count % max(1, fps // 4) == 0:
                        controls.metrics = dict(
                            encoder=codec,
                            captured_seconds=count / fps,
                            repeated_frames=repeated,
                            audio_warnings=track.overflows if track else 0,
                            samples=detector.samples if detector else 0,
                            manual_marks=len(detector.marks) if detector else 0,
                            shortcut_failed=shortcut_failed,
                        )
                        controls.report(
                            count / fps,
                            detector.samples if detector else 0,
                            len(detector.marks) if detector else 0,
                        )
            except KeyboardInterrupt:
                pass
            if track:
                writer.writeframesraw(track.samples(audio_pos, track.count))
            proc.stdin.close()
            if proc.wait(timeout=45):
                errors.seek(0)
                raise RuntimeError(errors.read().decode(errors="replace")[-1000:])
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if not proc.stdin.closed:
                proc.stdin.close()
    if not count:
        raise InterruptedError("No frames recorded")
    if track and track.count:
        muxed = store.folder / "recording-audio.mkv"
        run(
            [
                *FFMPEG,
                "-i",
                str(video),
                "-i",
                str(sound),
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-af",
                "apad",
                "-shortest",
                str(muxed),
            ],
            3600,
        )
        probe(muxed)
        muxed.replace(video)
    if track:
        sound.unlink()
    result = add_media(store, video, "Recording", fps=fps)
    store.exported(store.session, video)
    if detector:
        result.update(
            suggestions=select(
                [(detector, video.resolve(), count / fps)],
                options["moment_length"],
                options["moment_count"],
            ),
            samples=detector.samples,
            manual_marks=len(detector.marks),
        )
    return result | {
        "shortcut_failed": shortcut_failed,
        "repeated_frames": repeated,
        "encoder": codec,
        "captured_seconds": count / fps,
        "audio_warnings": track.overflows if track else 0,
    }
