"""Local tap-to-track reframing. OpenCV runs optical flow, matching and smoothing in C++."""

import math
from bisect import bisect_right

import numpy as np

from ..media import LOCAL, decoded, probe

RATE = 10
WIDTH = 480
MAX_SECONDS = 180
MAX_KEYS = 96


def frames(clip, *, first=False):
    media = probe(clip["source"])
    height = round(WIDTH * media.height / media.width)
    if not 48 <= height < WIDTH * 16 / 9:
        raise ValueError("Choose a landscape or square source wider than 9:16.")
    length = clip["end"] - clip["start"]
    if not first and length > MAX_SECONDS:
        raise ValueError("Trim or split this cut to three minutes or less before tracking.")
    args = [
        *LOCAL,
        "-ss",
        str(clip["start"]),
        "-t",
        str(length),
        "-i",
        str(media.path),
        "-map",
        "0:V:0",
        "-vf",
        f"fps={RATE}:start_time=0:round=up,scale={WIDTH}:{height}",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
    ]
    if first:
        args.extend(["-frames:v", "1"])
    size = WIDTH * height * 3
    with decoded(args) as stream:
        while data := stream.read(size):
            if len(data) != size:
                raise ValueError("Incomplete video frame.")
            yield np.frombuffer(data, np.uint8).reshape(height, WIDTH, 3)


def first_frame(clip):
    frame = next(iter(frames(clip, first=True)), None)
    if frame is None:
        raise ValueError("No video frame at this in point.")
    return frame


def patch(gray, x, y, radius):
    """Keep the reference patch inside the image even for edge clicks."""
    left = min(max(round(x) - radius, 0), gray.shape[1] - radius * 2)
    top = min(max(round(y) - radius, 0), gray.shape[0] - radius * 2)
    return gray[top : top + radius * 2, left : left + radius * 2], (left, top)


class Tracker:
    def __init__(self, cv, gray, target):
        self.cv = cv
        self.pos = np.array(target) * [gray.shape[1] - 1, gray.shape[0] - 1]
        self.radius = min(32, max(10, round(gray.shape[0] * 0.075)))
        self.reference, corner = patch(gray, *self.pos, self.radius)
        if self.reference.std() < 5:
            raise ValueError("Select a distinct edge or textured part of the subject.")
        self.offset = self.pos - corner
        self.previous = gray
        self.lost = 0

    def flow(self, gray):
        cv = self.cv
        box, corner = patch(self.previous, *self.pos, self.radius)
        points = cv.goodFeaturesToTrack(box, 45, 0.02, 3)
        if points is None or len(points) < 4:
            return None
        points += np.float32(corner)
        dest, ok, err = cv.calcOpticalFlowPyrLK(
            self.previous, gray, points, None, winSize=(19, 19), maxLevel=3
        )
        back, valid, _ = cv.calcOpticalFlowPyrLK(
            gray, self.previous, dest, None, winSize=(19, 19), maxLevel=3
        )
        keep = (
            (ok[:, 0] > 0)
            & (valid[:, 0] > 0)
            & (err[:, 0] < 25)
            & (np.linalg.norm((back - points)[:, 0], axis=1) < 1.5)
        )
        if keep.sum() < max(3, len(points) // 3):
            return None
        delta = (dest - points)[keep, 0]
        motion = np.median(delta, axis=0)
        if (
            np.linalg.norm(motion) > WIDTH * 0.2
            or (np.linalg.norm(delta - motion, axis=1) < 3).mean() < 0.55
        ):
            return None
        return self.pos + motion

    def step(self, gray):
        cv = self.cv
        prediction = None if self.lost else self.flow(gray)
        center = self.pos if prediction is None else prediction
        # Gradually expand the search on loss. Only the original appearance can reacquire.
        r = self.radius + (30 if prediction is not None else min(WIDTH, 78 + 20 * self.lost))
        x, y = np.rint(center).astype(int)
        left, top = max(0, x - r), max(0, y - r)
        area = gray[top : y + r, left : x + r]
        if min(area.shape) >= 2 * self.radius:
            match = cv.matchTemplate(area, self.reference, cv.TM_CCOEFF_NORMED)
            _, confidence, _, location = cv.minMaxLoc(match)
            if confidence >= (0.8 if self.lost else 0.65):
                prediction = self.offset + location + [left, top]
        if prediction is not None and 0 <= prediction[0] < WIDTH and 0 <= prediction[1] < len(gray):
            self.pos = prediction
            self.lost = 0
        else:
            self.lost += 1
        self.previous = gray
        return self.pos[0]


def track(clip, target, stop=None):
    import cv2

    if len(target) != 2 or not all(0 <= v <= 1 for v in target):
        raise ValueError("Choose a point inside the video.")
    offsets = []
    held = 0
    tracker = None
    for frame in frames(clip):
        if stop and stop.is_set():
            raise InterruptedError("Tracking cancelled.")
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        if tracker is None:
            tracker = Tracker(cv2, gray, target)
            x = tracker.pos[0]
        else:
            x = tracker.step(gray)
        held += int(tracker.lost > 0)
        view = len(gray) * 9 / 16
        offsets.append(min(1, max(0, (x - view / 2) / (WIDTH - view))))
    if not offsets:
        raise ValueError("No video frames in this cut.")
    smooth = cv2.GaussianBlur(np.float32([offsets]), (9, 1), 1.55, borderType=cv2.BORDER_REPLICATE)[
        0
    ]
    # Simplify in sample/pixel space and bound the size of the eventual FFmpeg command.
    path = np.column_stack([np.arange(len(smooth)), smooth * WIDTH]).astype(np.float32)
    tolerance = 2.0
    while len(keys := cv2.approxPolyDP(path, tolerance, False)) > MAX_KEYS:
        tolerance *= 1.4
    points = [
        [round(clip["start"] + float(i) / RATE, 6), round(float(v) / WIDTH, 6)]
        for i, v in keys[:, 0]
    ]
    return points, held, len(offsets)


def position(points, second):
    i = bisect_right([p[0] for p in points], second)
    if i == 0 or i == len(points):
        return points[0 if i == 0 else -1][1]
    a, x = points[i - 1]
    b, y = points[i]
    return x + (y - x) * (second - a) / (b - a)


def pan(clip, still=False):
    """Sum linear ramps in cut time, including interpolated boundaries after trims."""
    points = clip.get("track")
    if not points:
        return "0.5"
    start, end = clip["start"], clip["end"]
    x = position(points, start)
    result = f"{x:.6f}"
    if still:
        return result
    last = start
    for t, y in [*points, [end, position(points, end)]]:
        if not start < t <= end or t <= last:
            continue
        if abs(y - x) > 1e-6:
            result += f"{y - x:+.6f}*clip((t-{last - start:.8f})/{max(1e-8, t - last):.8f},0,1)"
        last, x = t, y
    return result


def validate_track(points):
    previous = -1
    for t, x in points:
        if not previous < t < math.inf or not 0 <= x <= 1:
            raise ValueError("Invalid tracking keyframes.")
        previous = t
