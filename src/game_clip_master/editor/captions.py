"""Plain-text subtitle cues live on the source clock, independently for each cut."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from ..media import local_path


@dataclass(frozen=True)
class Cue:
    cut: int
    index: int
    start: float
    end: float
    text: str


def at(clip, time):
    lines = clip.get("captions", [])
    i = bisect_right(lines, time, key=lambda c: c["start"]) - 1
    return lines[i]["text"] if i >= 0 and time < lines[i]["end"] else ""


def sequence(clips):
    """Intersect cues with the trim and project into the assembled timeline."""
    offset = 0.0
    for i, clip in enumerate(clips):
        for j, line in enumerate(clip.get("captions", [])):
            start = max(clip["start"], line["start"]) - clip["start"]
            end = min(clip["end"], line["end"]) - clip["start"]
            if end > start:
                yield Cue(i, j, offset + start, offset + end, line["text"])
        offset += clip["end"] - clip["start"]


def replace_line(clip, index=None, line=None):
    """Add, change or remove one line without mutating anything in undo history."""
    lines = list(clip.get("captions", []))
    if index is not None:
        del lines[index]
    if line:
        if not clip["start"] <= line["start"] < line["end"] <= clip["end"]:
            raise ValueError("Keep the caption within the cut and place Out after In.")
        value = " ".join(line["text"].split())
        if not 1 <= len(value) <= 240:
            raise ValueError("Enter between 1 and 240 characters.")
        if any(line["start"] < c["end"] and c["start"] < line["end"] for c in lines):
            raise ValueError("This caption overlaps another line. Adjust its timing.")
        lines.append(line | {"text": value})
        lines.sort(key=lambda c: c["start"])
    return clip | {"captions": lines}


def from_markers(clips):
    results = []
    for c in clips:
        label = " ".join(c.get("label", "").split())
        if not label or any(sequence([c])):
            results.append(c)
            continue
        t = c.get("moment", c["start"])
        if not c["start"] <= t < c["end"]:
            t = c["start"]
        start = max(c["start"], min(t - 0.5, c["end"] - 2))
        results.append(
            replace_line(c, line=dict(start=start, end=min(c["end"], start + 2), text=label))
        )
    return results


def match_reel(clips, query, fps):
    """Retain one second around each matching line. Merge windows within one cut."""
    query = query.strip().casefold()
    if not query:
        return []
    result = []
    for clip in clips:
        captions = clip.get("captions", [])
        windows = []
        for line in captions:
            start = max(clip["start"], line["start"])
            end = min(clip["end"], line["end"])
            if start >= end or query not in line["text"].casefold():
                continue
            left = max(clip["start"], start - 1)
            right = min(clip["end"], end + 1)
            if windows and left <= windows[-1][1]:
                windows[-1][1] = right
            else:
                windows.append([left, right, start])
        for left, right, moment in windows:
            if right - left < 1 / fps - 1e-7:
                raise ValueError("A matching cut is shorter than one output frame.")
            # Do not duplicate the whole transcript in each excerpt of a long recording.
            first = bisect_right(captions, left, key=lambda line: line["end"])
            last = bisect_left(captions, right, key=lambda line: line["start"])
            part = clip | {
                "start": left,
                "end": right,
                "moment": moment,
                "label": f"Caption match {len(result) + 1}",
                "captions": captions[first:last],
            }
            part.pop("score", None)
            result.append(part)
    return result


def timestamp(ticks, ass):
    seconds, part = divmod(ticks, 100 if ass else 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if ass:
        return f"{hours}:{minutes:02}:{seconds:02}.{part:02}"
    return f"{hours:02}:{minutes:02}:{seconds:02},{part:03}"


# Raw tags, override commands and line separators in imported labels are never interpreted.
PLAIN = str.maketrans({"<": "＜", ">": "＞", "{": "｛", "}": "｝", "\\": "＼", "\0": " "})


def write_subtitles(clips, path, ratio="16:9"):
    path = local_path(path)
    ext = path.suffix.lower()
    if ext not in {".srt", ".ass"}:
        raise ValueError("Choose a new .srt or .ass subtitle file.")
    ass = ext == ".ass"
    rate = 100 if ass else 1000
    lines = []
    if ass:
        width, height = (1080, 1920) if ratio == "9:16" else (1920, 1080)
        lines.extend(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                f"PlayResX: {width}",
                f"PlayResY: {height}",
                "ScaledBorderAndShadow: yes",
                "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                f"Style: Default,Arial,54,&H00FFFFFF,&H00FFFFFF,&H00111111,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,65,65,{height // 10},1",
                "",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            ]
        )
    count = 0
    for cue in sequence(clips):
        first, last = round(cue.start * rate), round(cue.end * rate)
        value = " ".join(cue.text.translate(PLAIN).split())
        if first >= last or not value:
            continue
        count += 1
        start, end = timestamp(first, ass), timestamp(last, ass)
        if ass:
            lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{value}")
        else:
            lines.extend([str(count), f"{start} --> {end}", value, ""])
    if not count:
        raise ValueError("No captions in the selected cuts. Add a line or adjust the trim.")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")
    return count
