"""Exercise the actual export paths on a short local synthetic replay."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .controls import Controls
from .editor import save
from .editor.encoding import DEVICES, frame_size, select_encoder
from .editor.render import encode, remux, render
from .media import FFMPEG, probe


def benchmark(controls, *, short_side=1080, fps=60, seconds=4):
    """Time finished files, after encoder capability checks. Run one job at a time."""
    if (
        short_side not in (90, 720, 1080, 1440, 2160)
        or fps not in (30, 60)
        or seconds not in (1, 4)
    ):
        raise ValueError("Unsupported speed test format")
    size = frame_size("16:9", short_side)
    width, height = size
    tests = ["copy", "nvenc", "qsv", "amf", "cpu"]
    output = []
    # Do not replace the progress display with the nested encoder's timeline.
    job = Controls()
    job.stop = controls.stop
    with TemporaryDirectory(prefix="clip-speed-") as tmp:
        folder = Path(tmp)
        source = folder / "replay.mkv"
        plan = folder / "test.json"
        controls.report(0, len(tests) + 1, 0)
        encode(
            [
                *FFMPEG,
                "-f",
                "lavfi",
                "-i",
                f"testsrc2=size={width}x{height}:rate={fps}",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000",
                "-t",
                str(seconds),
                "-c:v",
                "libx264",
                "-g",
                str(fps),
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(source),
            ],
            job,
            0,
            seconds,
            folder / "generate.log",
        )
        save(
            plan,
            dict(
                project="Benchmark",
                aspect_ratio="16:9",
                output_fps=fps,
                clips=[dict(source=str(source), start=0, end=seconds)],
            ),
        )
        for i, device in enumerate(tests, 1):
            if controls.stop.is_set():
                raise InterruptedError("Speed test cancelled")
            controls.report(i, len(tests) + 1, 0)
            path = folder / f"{device}.mp4"
            try:
                if device == "copy":
                    name = "Original MP4 copy"
                else:
                    name = select_encoder("h264", device, size, fps).name
                start = perf_counter()
                if device == "copy":
                    remux(source, path, job)
                else:
                    render(plan, path, short_side, controls=job, device=device)
                elapsed = perf_counter() - start
                media = probe(path)
                if (
                    media.frames != seconds * fps
                    or not media.audio
                    or (media.width, media.height) != size
                ):
                    raise RuntimeError("Export verification failed.")
                output.append(
                    dict(
                        device=device,
                        encoder=name,
                        seconds=elapsed,
                        fps=media.frames / elapsed,
                        bytes=path.stat().st_size,
                    )
                )
            except RuntimeError as exc:
                output.append(dict(device=device, error=str(exc)[:360]))
            finally:
                path.unlink(missing_ok=True)
    if controls.stop.is_set():
        raise InterruptedError("Speed test cancelled")
    return dict(width=width, height=height, fps=fps, duration=seconds, results=output)


def describe(report):
    rows = [
        f"Export speed    ·    {report['width']} × {report['height']}   /   {report['fps']} fps   /   H.264",
        f"{report['duration']} s synthetic replay with audio. Times exclude encoder preflight.",
        "",
    ]
    valid = []
    for result in report["results"]:
        device = result["device"]
        name = DEVICES.get(device, "Original MP4 copy")
        if "error" in result:
            rows.append(f"{name}    ·    Unavailable or test failed")
            continue
        if device == "copy":
            rows.append(f"{name}    ·    {result['seconds']:.2f} s    ·    no re-encoding")
        else:
            valid.append(result)
            rows.append(
                f"{name}    ·    {result['seconds']:.2f} s    ·    {result['fps']:.1f} fps    ·    {result['bytes'] / 1048576:.1f} MiB"
            )
    if valid:
        fastest = min(valid, key=lambda r: r["seconds"])
        rows.extend(
            [
                "",
                f"Fastest tested encoder    ·    {DEVICES[fastest['device']]} ({fastest['encoder']})",
                "Choose the encoder in Editor → MP4 settings. Your preferences are unchanged.",
            ]
        )
    rows.extend(
        ["", "These are export measurements. Game performance and visual quality can differ."]
    )
    for result in report["results"]:
        if "error" in result:
            rows.extend(["", DEVICES.get(result["device"], "Original MP4 copy"), result["error"]])
    return "\n".join(rows)
