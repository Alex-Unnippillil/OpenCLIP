"""Opt-in Whisper on local audio. Only prepare() may contact the model host."""

import hashlib
import math
from importlib.util import find_spec

import numpy as np

from ..doctor import require_single_runtime
from ..media import FFMPEG, LOCAL, local_path, probe
from ..processes import run_tool
from .captions import sequence

REPOSITORY = "Systran/faster-whisper-tiny.en"
REVISION = "0d3d19a32d3338f10357c0889762bd8d64bbdeba"
FILES = {
    "config.json": (2317, "14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5"),
    "model.bin": (75537502, "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"),
    "tokenizer.json": (2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
    "vocabulary.txt": (422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
}
SETUP = r".\tools\Enable-Captions.ps1"
CHUNK = 26.0


def folder(home):
    return local_path(home) / "models" / "whisper-tiny.en"


def available(home):
    try:
        return find_spec("faster_whisper") is not None and all(
            (folder(home) / name).stat().st_size == size for name, (size, _) in FILES.items()
        )
    except (ValueError, OSError):
        return False


def verified_files(home):
    files = {}
    for name, (size, sha) in FILES.items():
        path = local_path((folder(home) / name).resolve())
        if not path.is_file() or path.stat().st_size != size:
            raise ValueError(f"Missing or incomplete Whisper file {name}. Run {SETUP}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(
                f"Whisper fingerprint mismatch for {name}. Check the files before reinstalling."
            )
        files[name] = data
    # No unverified preprocessing config and no fallback tokenizer download.
    files["preprocessor_config.json"] = b"{}"
    return files


def load_model(home):
    require_single_runtime()
    files = verified_files(home)
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(f"Install the English speech engine with {SETUP}") from exc
    return WhisperModel(
        "tiny.en",
        files=files,
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )


def prepare(home):
    from huggingface_hub import snapshot_download

    snapshot_download(
        REPOSITORY, revision=REVISION, allow_patterns=list(FILES), local_dir=folder(home)
    )
    model = load_model(home)
    # Force iteration so the decoder runs even when provisioning on a new machine.
    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="en", beam_size=1)
    list(segments)
    return {
        "model": REPOSITORY,
        "revision": REVISION,
        "sha256": FILES["model.bin"][1],
        "device": "cpu",
        "verified": True,
    }


def samples(path, start, length):
    """Decode only the included interval. At most 28 seconds of mono PCM per request."""
    result = run_tool(
        [
            *FFMPEG,
            *LOCAL,
            "-ss",
            f"{start:.7f}",
            "-i",
            str(path),
            "-t",
            f"{length:.7f}",
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "f32le",
            "pipe:1",
        ],
        capture_output=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-500:] or "Cannot decode audio.")
    return np.frombuffer(result.stdout, dtype="<f4")


def phrases(words):
    """Keep short English lines together, splitting on pauses and punctuation."""
    cue = None
    for start, end, word in words:
        word = " ".join(word.split())[:240]
        if not word or not math.isfinite(start) or not math.isfinite(end) or end <= start:
            continue
        if cue and (
            start - cue["end"] > 0.65
            or end - cue["start"] > 3.5
            or len(cue["text"]) + len(word) + 1 > 42
            or cue["text"].endswith((".", "!", "?"))
            or (len(cue["text"]) >= 16 and cue["text"].endswith((",", ":", ";")))
        ):
            yield cue
            cue = None
        if cue:
            cue = cue | {"end": end, "text": cue["text"] + " " + word}
        else:
            cue = dict(start=start, end=end, text=word)
    if cue:
        yield cue


def check_cancelled(controls):
    if controls and controls.stop.is_set():
        raise InterruptedError("Transcription stopped. Your caption track is unchanged.")


def recognize(model, clip, path, controls, offset, total):
    start, end = clip["start"], clip["end"]
    last = start
    while start < end:
        check_cancelled(controls)
        stop = min(start + CHUNK, end)
        # Share one second of context across chunk boundaries. Assign words by midpoint.
        left = max(clip["start"], start - 1)
        right = min(end, stop + 1)
        audio = samples(path, left, right - left)
        check_cancelled(controls)
        if audio.size:
            segments, _ = model.transcribe(
                audio,
                language="en",
                word_timestamps=True,
                vad_filter=True,
                beam_size=3,
                condition_on_previous_text=False,
            )
            for segment in segments:
                check_cancelled(controls)
                for word in segment.words or ():
                    middle = left + (word.start + word.end) / 2
                    if not start <= middle < stop:
                        continue
                    begin = max(last, float(left + word.start))
                    finish = min(end, float(left + word.end))
                    if finish - begin >= 0.001:
                        yield begin, finish, word.word
                        last = finish
        start = stop
        if controls:
            controls.report(offset + stop - clip["start"], total, 0)


def transcribe(clips, home, controls=None, *, selected=None):
    """Fill blank cuts, or explicitly replace the current cut on a successful result."""
    eligible = [
        i
        for i, c in enumerate(clips)
        if (i == selected if selected is not None else not any(sequence([c])))
    ]
    if not eligible:
        raise ValueError("No empty cuts. Choose the current cut to replace existing text.")
    total = sum(clips[i]["end"] - clips[i]["start"] for i in eligible)
    output = clips.copy()
    sources = {}
    model = None
    elapsed, count = 0.0, 0
    for i in eligible:
        check_cancelled(controls)
        clip = clips[i]
        path = clip["source"]
        if path not in sources:
            sources[path] = probe(path)
        media = sources[path]
        if clip["end"] > media.duration + 0.001:
            raise ValueError(f"Cut {i + 1} ends beyond the recording.")
        if media.audio:
            if model is None:
                model = load_model(home)
            lines = list(phrases(recognize(model, clip, media.path, controls, elapsed, total)))
            if lines:
                hidden = [
                    c
                    for c in clip.get("captions", [])
                    if c["end"] <= clip["start"] or c["start"] >= clip["end"]
                ]
                output[i] = clip | {"captions": sorted(hidden + lines, key=lambda c: c["start"])}
                count += len(lines)
        elapsed += clip["end"] - clip["start"]
    check_cancelled(controls)
    if not count:
        if model is None:
            raise ValueError("These cuts have no audio stream. Use event labels or add a caption.")
        raise ValueError("No speech detected. Existing text has been kept.")
    return output, count
