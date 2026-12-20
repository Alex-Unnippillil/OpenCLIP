"""Private, optional range index for repeated local text-to-video queries."""

import hashlib
import json
import math
import os
import re
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from ..media import local_path

DIM = 512
BLOCK = 256
ROW = np.dtype([("ms", "<i8"), ("vector", "<f2", (DIM,))])
VERSION = "rgb480-noautorotate-2fps-v1"


def directory(home):
    base = local_path(home).resolve()
    root = base / "search-v1"
    if root.resolve() != root or root.is_symlink():
        raise ValueError("Use a local search cache directory.")
    return root


def trim(home, limit=0):
    root = directory(home)
    items = []
    for path in root.glob("*.f16"):
        if (
            re.fullmatch(r"[a-f0-9]{64}\.f16", path.name)
            and not path.is_symlink()
            and path.is_file()
        ):
            stat = path.stat()
            items.append((stat.st_mtime_ns, stat.st_size, path))
    total = sum(size for _, size, _ in items)
    removed = 0
    for _, size, path in sorted(items):
        if total <= limit:
            break
        path.unlink(missing_ok=True)
        total -= size
        removed += 1
    return removed


class FrameIndex:
    def __init__(self, home, model, precision, controls, limit_mb):
        self.home = home
        self.model, self.precision = model, precision
        self.controls = controls
        self.limit = limit_mb * 1024 * 1024
        self.files = {}
        self.stats = dict(index_hits=0, index_misses=0, index_bypassed=0)
        controls.metrics.update(self.stats)

    def check(self):
        if self.controls.stop.is_set():
            raise InterruptedError("Search cancelled")

    def key(self, source, start, end):
        stat = source.stat()
        stamp = source, stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns
        if stamp not in self.files:
            digest = hashlib.sha256()
            with source.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    self.check()
                    digest.update(chunk)
            self.files[stamp] = digest.hexdigest()
        # Each range holds rows indexed by absolute frame timestamp in ms.
        scope = (
            self.files[stamp],
            "full",
            self.model,
            self.precision,
            VERSION,
            float(start).hex(),
            float(end).hex(),
        )
        return hashlib.sha256(json.dumps(scope).encode()).hexdigest(), stamp

    def read(self, path, key, start, end, text):
        if path.is_symlink() or not path.is_file():
            return
        size = path.stat().st_size
        if (
            not 32 < size <= min(self.limit, 32 + math.ceil((end - start) * 2) * ROW.itemsize)
            or (size - 32) % ROW.itemsize
        ):
            return
        hits = []
        check = hashlib.sha256(key.encode())
        with path.open("rb") as stream:
            expected = stream.read(32)
            while data := stream.read(ROW.itemsize * BLOCK):
                self.check()
                check.update(data)
                records = np.frombuffer(data, dtype=ROW)
                times = np.rint((start + (np.arange(len(records)) + len(hits)) / 2) * 1000)
                if not np.array_equal(records["ms"], times):
                    return
                vectors = records["vector"].astype(np.float32)
                norms = np.linalg.norm(vectors, axis=1, keepdims=True)
                if not np.isfinite(norms).all() or np.any(abs(norms - 1) > 0.002):
                    return
                hits.extend(similarities(vectors / norms, text))
        if check.digest() == expected and hits:
            if os.utime in os.supports_follow_symlinks:
                os.utime(path, None, follow_symlinks=False)
            elif not path.is_symlink():
                os.utime(path, None)
            return hits

    def scores(self, video, scorer, start, end):
        self.check()
        source = video.media.path
        key, stamp = self.key(source, start, end)
        text = np.asarray(scorer.text, dtype=np.float32)
        if text.shape != (3, DIM) or video.fps != 2:
            raise ValueError("Expected two frames per second and three 512-D text vectors.")
        path = directory(self.home) / (key + ".f16")
        try:
            hits = self.read(path, key, start, end, text)
        except InterruptedError:
            raise
        except (OSError, ValueError):
            hits = None
        if hits:
            self.stats["index_hits"] += len(hits)
            self.controls.metrics.update(self.stats)
            return hits
        size = 32 + math.ceil((end - start) * 2) * ROW.itemsize
        pending = None
        temp = None
        digest = hashlib.sha256(key.encode())
        try:
            if size <= self.limit:
                try:
                    path.parent.mkdir(exist_ok=True, parents=True)
                    pending = NamedTemporaryFile(dir=path.parent, delete=False)
                    temp = Path(pending.name)
                    pending.write(bytes(32))
                except OSError:
                    if pending:
                        pending.close()
                    pending = None
            hits = []
            block = np.empty(BLOCK, dtype=ROW)

            def flush(data):
                nonlocal pending
                if pending:
                    try:
                        digest.update(data)
                        pending.write(data)
                    except OSError:
                        pending.close()
                        pending = None
                vectors = data["vector"].astype(np.float32)
                hits.extend(
                    similarities(vectors / np.linalg.norm(vectors, axis=1, keepdims=True), text)
                )

            n = 0
            with closing(video.frames(start=start, end=end)) as frames:
                for i, frame in enumerate(frames):
                    self.check()
                    if i % 8 == 0:
                        self.controls.report(frame.time, i + 1, 0)
                    vector = np.asarray(scorer.encode_image(frame.rgb), dtype=np.float32).reshape(
                        -1
                    )
                    norm = np.linalg.norm(vector)
                    if len(vector) != DIM or not np.isfinite(norm) or norm <= 0:
                        raise ValueError("Invalid visual embedding")
                    block[n] = (round(frame.time * 1000), vector / norm)
                    n += 1
                    if n == BLOCK:
                        flush(block)
                        n = 0
                if n:
                    flush(block[:n])
            self.check()
            if self.key(source, start, end)[1] != stamp:
                raise ValueError(
                    "Recording changed during indexing. Try again once recording stops."
                )
            self.stats["index_misses"] += len(hits)
            if pending and hits:
                try:
                    pending.seek(0)
                    pending.write(digest.digest())
                    pending.close()
                    trim(self.home, self.limit - size)
                    temp.replace(path)
                except OSError:
                    self.stats["index_bypassed"] += 1
            else:
                self.stats["index_bypassed"] += 1
            self.controls.metrics.update(self.stats)
            return hits
        finally:
            if pending:
                pending.close()
            if temp:
                temp.unlink(missing_ok=True)


def similarities(vectors, text):
    scores = vectors @ text.T
    margin = scores[:, 0] - scores[:, 1:].max(axis=1)
    return (1 / (1 + np.exp(-12 * margin))).tolist()
