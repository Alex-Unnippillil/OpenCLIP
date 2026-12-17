"""Validate structure independently of file existence. Times are [start,end) in seconds."""

import json
import math
import re
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads(files(__package__).joinpath("edl.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


def validate(edl):
    error = next(VALIDATOR.iter_errors(edl), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message}")
    for index, clip in enumerate(edl["clips"]):
        start, end = clip["start"], clip["end"]
        if not (math.isfinite(start) and math.isfinite(end) and start < end):
            raise ValueError(f"Invalid time range for clip {index}")
        source = clip["source"]
        if (
            re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+:", source)
            or source.replace(chr(92), "/").startswith("//")
            or "\x00" in source
        ):
            raise ValueError("Use local video paths only")
    return edl


def load(path):
    return validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def save(path, edl):
    with Path(path).open("x", encoding="utf-8") as out:
        json.dump(validate(edl), out, indent=2, allow_nan=False)
