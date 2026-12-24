"""Build a bounded native FFmpeg mix. Keep microphone and game synchronized across cuts."""

import json
from pathlib import Path

from ..media import LOCAL, local_path, run

SOUNDS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
EXTERNAL = ("music", "voice")
FORMAT = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
# Retain the center estimate. Attenuate side information, rumble, hiss and stationary noise.
ISOLATE = (
    ",dialoguenhance=original=1:enhance=1.6:voice=6,pan=stereo|c0=FC|c1=FC,"
    "highpass=f=90,lowpass=f=8800,afftdn=nr=11:nf=-38"
)


def validate_mix(mix):
    for name in EXTERNAL:
        if name in mix:
            path = local_path(mix[name]["source"])
            if path.suffix.lower() not in SOUNDS:
                raise ValueError("Select a local audio file.")
    if "mic" in mix and mix["mic"]["stream"] == mix["game"]["stream"] and mix["game"]["volume"]:
        raise ValueError("Choose a separate mic track or set game volume to zero.")


def resolve_mix(mix, directory):
    result = mix.copy()
    for name in EXTERNAL:
        if name in result:
            entry = result[name]
            path = local_path((Path(directory) / local_path(entry["source"])).resolve())
            if path.suffix.lower() not in SOUNDS:
                raise ValueError("Select a local audio file.")
            result[name] = entry | {"source": str(path)}
    return result


def check_audio(path):
    if not path.is_file():
        raise ValueError(f"Audio file missing: {path.name}. Choose another file in Audio.")
    data = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                *LOCAL,
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "json",
                str(path),
            ],
            20,
        )
    )
    if not data.get("streams"):
        raise ValueError(f"No audio stream in {path.name}.")


def source_tracks(mix, source, audio_index=0):
    """Produce one continuous PCM stream per recorded lane in the intermediate files."""
    result = []
    for name in ("game", "mic"):
        if name == "mic" and name not in mix:
            continue
        entry = mix.get(name, {"stream": 0, "volume": 100})
        index = entry["stream"]
        if entry["volume"] and source.audio:
            if index >= source.audio_count:
                raise ValueError(
                    f"{source.path.name} has no {name} audio track {index + 1}. Check Audio."
                )
            result.extend(["-map", f"{audio_index}:a:{index}"])
        else:
            result.extend(["-map", f"{audio_index + 1}:a:0"])
    return result


def mix_audio(mix, duration):
    """Return extra inputs and explicit output mapping. The caption input always goes last."""
    inputs = []
    graph = []
    beds = []
    voices = []
    separate = any(key in mix and mix[key]["volume"] for key in ("mic", "voice"))
    following = 1
    for name in ("game", "mic", "music", "voice"):
        if name not in mix or not mix[name]["volume"]:
            continue
        lane = mix[name]
        speech = name in {"mic", "voice"}
        if name in EXTERNAL:
            path = Path(lane["source"])
            check_audio(path)
            if name == "music" and mix.get("loop", True):
                inputs.extend(["-stream_loop", "-1"])
            inputs.extend([*LOCAL, "-t", str(duration), "-i", str(path)])
            origin = f"{following}:a:0"
            following += 1
        else:
            origin = "0:a:0" if name == "game" else "0:a:1"
        clean = mix.get("isolate", False) and (speech or (name == "game" and not separate))
        delay = lane.get("delay_ms", 0)
        chain = f"[{origin}]{FORMAT},asetpts=PTS-STARTPTS"
        if clean:
            chain += ISOLATE
        if delay:
            chain += f",adelay={delay}:all=1"
        chain += f",volume={lane['volume'] / 100:.3f},apad,atrim=duration={duration:.9f}[{name}]"
        graph.append(chain)
        (voices if speech else beds).append(name)

    def combine(names, label):
        if not names:
            return None
        if len(names) == 1:
            return names[0]
        lanes = "".join(f"[{name}]" for name in names)
        graph.append(f"{lanes}amix=inputs={len(names)}:normalize=0:duration=longest[{label}]")
        return label

    bed = combine(beds, "bed")
    voice = combine(voices, "talk")
    if bed and voice and mix.get("duck"):
        graph.append(f"[{voice}]asplit=2[side][spoken]")
        graph.append(
            f"[{bed}][side]sidechaincompress=threshold=0.025:ratio=8:attack=12:release=320[lowered]"
        )
        bed, voice = "lowered", "spoken"
    output = combine([lane for lane in [bed, voice] if lane], "combined")
    if not output:
        return [], ["-map", "0:v:0"], 1
    graph.append(f"[{output}]alimiter=limit=0.95:level=0:latency=1[final]")
    return (
        inputs,
        ["-filter_complex", ";".join(graph), "-map", "0:v:0", "-map", "[final]"],
        following,
    )
