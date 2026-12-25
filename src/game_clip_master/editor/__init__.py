"""Validate structure independently of file existence. Times are [start,end) in seconds."""

import json
import math
from contextlib import suppress
from functools import cache
from importlib.resources import files

from ..media import local_path
from .camera import validate_track
from .mixer import validate_mix

SCHEMA = json.loads(files(__package__).joinpath("edl.schema.json").read_text(encoding="utf-8"))


@cache
def validator():
    from jsonschema import Draft202012Validator

    return Draft202012Validator(SCHEMA)


def validate(edl):
    error = next(validator().iter_errors(edl), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message}")
    if "mix" in edl:
        validate_mix(edl["mix"])
    for index, clip in enumerate(edl["clips"]):
        start, end = clip["start"], clip["end"]
        if not (0 <= start < end <= (2**63 - 1) / 1e6):
            raise ValueError(f"Invalid time range for clip {index}")
        if not 0 <= clip.get("moment", 0) <= (2**63 - 1) / 1e6 or not math.isfinite(
            clip.get("score", 0)
        ):
            raise ValueError("Event times and scores must be finite")
        previous = 0
        for line in clip.get("captions", []):
            if not previous <= line["start"] < line["end"] < math.inf:
                raise ValueError(f"Captions on cut {index + 1} must be ordered and not overlap.")
            previous = line["end"]
        local_path(clip["source"])
        validate_track(clip.get("track", []))
    return edl


def load(path):
    try:
        return validate(json.loads(local_path(path).read_text(encoding="utf-8-sig")))
    except (RecursionError, OverflowError) as exc:
        raise ValueError("This edit list contains unsupported nesting or numbers.") from exc


def save(path, edl):
    payload = json.dumps(validate(edl), indent=2, allow_nan=False)
    target = local_path(path)
    out = target.open("x", encoding="utf-8")
    try:
        with out:
            out.write(payload)
    except BaseException:
        with suppress(OSError):
            target.unlink(missing_ok=True)
        raise
