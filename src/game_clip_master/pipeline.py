"""Offline scans use original media. Live detection retains only compressed windows."""

import math
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from dataclasses import dataclass
from itertools import chain

from .buffer import SegmentRing
from .capture import Frame, FrameCapturer, resize
from .capture.audio import AudioTrack, check_input
from .capture.windows import Live
from .controls import Controls, shortcut
from .editor import save


@dataclass(frozen=True)
class Settings:
    pre: float = 8.0
    post: float = 4.0
    sample_fps: int = 4
    output_fps: int = 30
    ratio: str = "16:9"
    marks: tuple[float, ...] = ()

    def __post_init__(self):
        if not 2 <= self.sample_fps <= 10 or not 1 <= self.output_fps <= 120:
            raise ValueError("Use 2–10 samples/s and 1–120 output FPS")
        if (
            not all(math.isfinite(x) and x >= 0 for x in (self.pre, self.post, *self.marks))
            or not self.post
        ):
            raise ValueError("Check pre, post and mark times. Post must be positive.")


class Session:
    def __init__(self, store, scorer, config, controls=None, *, keep_events=False):
        self.store, self.scorer, self.config = store, scorer, config
        self.marks = deque(sorted(set(config.marks)))
        self.scores = 0
        self.clips = []
        self.events = {} if keep_events else None
        self.controls = controls or Controls()

    def decisions(self, result):
        sample, label = result
        decision = self.scorer.update(sample, label)
        self.store.score(sample, label, decision)
        self.scores += 1
        if self.scores % 20 == 0:
            self.store.db.commit()
        if decision.triggered:
            key = self.store.event(sample.time, label, decision.score)
            if self.events is not None:
                self.events[key] = (sample.time, label, float(decision.score))
            yield key, sample.time

    def manual(self, until):
        while self.marks and self.marks[0] < until:
            time = self.marks.popleft()
            key = self.store.event(time, "manual", 1.0)
            if self.events is not None:
                self.events[key] = (time, "manual", 1.0)
            yield key, time

    def record(self, key, source, start, end, live=False):
        self.store.attach(key, start, end, source)
        clip = {"source": str(source), "start": start, "end": end}
        if live:
            clip.update(source=source.name, start=0, end=round(end - start, 8))
            self.store.exported(self.store.session, source)
        if self.events is not None and key in self.events:
            moment, label, score = self.events.pop(key)
            if start <= moment < end:
                clip.update(
                    label=label, moment=round(moment - start, 8) if live else moment, score=score
                )
        self.clips.append((start, clip))

    def finish(self):
        path = self.store.folder / "highlights.edl.json"
        if self.clips:
            save(
                path,
                {
                    "project": self.store.session,
                    "aspect_ratio": self.config.ratio,
                    "output_fps": self.config.output_fps,
                    "clips": [c for _, c in sorted(self.clips, key=lambda pair: pair[0])],
                },
            )
        return {
            "session": self.store.session,
            "scores": self.scores,
            "events": len(self.clips),
            "edl": str(path) if self.clips else None,
            "unused_marks": list(self.marks),
        }

    def scan(self, source, analyzer):
        media = source.media
        self.store.start(media.path)
        with closing(source.frames()) as frames:
            for frame in frames:
                if self.controls.stop.is_set():
                    raise InterruptedError("Scan cancelled")
                for key, time in self.decisions(analyzer.sample(frame)):
                    self.record(
                        key,
                        media.path,
                        max(0, time - self.config.pre),
                        min(media.duration, time + self.config.post),
                    )
                self.controls.report(frame.time, self.scores, len(self.clips))
        for key, time in self.manual(media.duration):
            self.record(
                key,
                media.path,
                max(0, time - self.config.pre),
                min(media.duration, time + self.config.post),
            )
        return self.finish()

    def live(
        self,
        source: FrameCapturer,
        analyzer,
        fps=30,
        encoder="h264_nvenc",
        duration=None,
        max_width=1920,
        audio_device=None,
        hotkey=False,
        replay=False,
        suggestions=None,
        low_impact=False,
        visual_delay=None,
        audio_label=None,
    ):
        if duration is not None and (not math.isfinite(duration) or duration <= 0):
            raise ValueError("Duration must be positive")
        if max_width < 2 or fps < self.config.sample_fps:
            raise ValueError("Capture FPS must cover the sampling rate and width must be >= 2")
        if isinstance(source, Live):
            source.prepare(self.controls.stop, max_width)
        self.store.start(getattr(source, "title", type(source).__name__))
        skipped = repeated = stale = 0
        overloaded = False
        pending = None
        next_sample = 0.0
        with ExitStack() as stack:
            capture = stack.enter_context(ExitStack())
            if replay:
                pressed, shortcut_failed = self.controls.open_shortcut(capture, hotkey)
            else:
                pressed = capture.enter_context(shortcut(hotkey))
                shortcut_failed = False
            stream = capture.enter_context(closing(source.frames()))
            first = next(stream, None)
            if first is None:
                if self.controls.stop.is_set():
                    raise InterruptedError("Capture stopped before the first frame")
                raise RuntimeError("No frames captured")
            h, w = first.rgb.shape[:2]
            width = min(w, max_width) // 2 * 2
            size = width, max(2, round(h * width / w / 2) * 2)
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
            ring = SegmentRing(
                self.store.folder,
                size,
                fps,
                self.config.pre,
                self.config.post,
                encoder,
                replay=replay,
                low_impact=low_impact,
            )
            track = None
            stack.enter_context(ring)
            if audio_device is not None:
                if audio_device < 0:
                    raise ValueError("Select an explicit non-negative input device")
                if audio_label is not None:
                    check_input(audio_device, audio_label)
                track = capture.enter_context(AudioTrack(audio_device, ring.limit + ring.lag + 5))
                ring.audio = track

            previous = first.rgb

            latest_label = ""

            def mark(key, when):
                nonlocal latest_label
                ring.mark(key, when)
                if self.events is not None:
                    latest_label = self.events[key][1]
                if suggestions:
                    suggestions.confirmed(when)

            def suggest(peak):
                nonlocal latest_label
                if peak is None or peak.time < ring.duration - ring.lag:
                    return
                key = self.store.event(peak.time, peak.label, peak.score)
                if self.events is not None:
                    self.events[key] = (peak.time, peak.label, peak.score)
                ring.mark(key, peak.time)
                latest_label = peak.label

            def consume(future):
                nonlocal stale
                sample, label = future.result()
                if sample.time < ring.duration - ring.lag:
                    stale += 1
                    return
                for key, when in self.decisions((sample, label)):
                    mark(key, when)

            try:
                for frame in chain([first], stream):
                    if self.controls.stop.is_set() or (
                        duration is not None and frame.time >= duration
                    ):
                        break
                    if self.controls.guard and not self.controls.guard():
                        break
                    index = round(frame.time * fps)
                    if index < ring.frames:
                        continue
                    if index - ring.frames > fps * 2:
                        if replay and self.controls.guard:
                            # A stalled game or encoder must not destroy plays
                            # already in the ring. Do not flood it with duplicates.
                            overloaded = True
                            break
                        raise RuntimeError(
                            "Encoder fell behind by over two seconds. Lower width or FPS."
                        )
                    rgb = frame.rgb
                    rgb = resize(rgb, size)
                    if not ring.frames:
                        previous = rgb
                    # A late read fills missed CFR slots with the last visible frame.
                    while ring.frames < index:
                        ring.push(previous)
                        repeated += 1
                    ring.push(rgb)
                    previous = rgb
                    for key, when in self.manual(ring.duration):
                        mark(key, when)
                    if pressed() or self.controls.mark.is_set():
                        self.controls.mark.clear()
                        key = self.store.event(frame.time, "manual", 1.0)
                        if self.events is not None:
                            self.events[key] = (frame.time, "manual", 1.0)
                        mark(key, frame.time)
                    if pending is not None and pending.done():
                        consume(pending)
                        pending = None
                    if frame.time + 1e-8 >= next_sample:
                        next_sample = (
                            math.floor(frame.time * self.config.sample_fps + 1e-8) + 1
                        ) / self.config.sample_fps
                        audio = frame.audio
                        if track and (suggestions or pending is None):
                            audio = track.take_peak()
                        if suggestions:
                            suggest(suggestions.sample(frame.time, rgb, audio))
                        if analyzer is not None and pending is None:
                            waveform, rate = frame.pcm, frame.rate
                            if track and analyzer.audio_hook:
                                waveform, rate = track.recent(2), track.rate
                            pending = pool.submit(
                                analyzer.sample, Frame(frame.time, rgb, audio, waveform, rate)
                            )
                        elif pending is not None:
                            skipped += 1
                        self.controls.metrics = dict(
                            encoder=ring.encoder,
                            latest_label=latest_label,
                            visual_delay_ms=round(visual_delay() * 1000) if visual_delay else 0,
                            shortcut_failed=shortcut_failed,
                            captured_seconds=ring.duration,
                            repeated_frames=repeated,
                            skipped_samples=skipped,
                            stale_samples=stale,
                            audio_warnings=track.overflows if track else 0,
                            scores=self.scores,
                        )
                        self.controls.report(
                            ring.duration, self.scores, len(ring.pending) + len(ring.saved)
                        )
            except KeyboardInterrupt:
                # Finalize partial post-roll on a normal Ctrl+C.
                pass
            # Release the display, shortcut and input before waiting on inference or encoding.
            capture.close()
            if pending is not None:
                consume(pending)
            if suggestions:
                suggest(suggestions.flush())
            ring.finish()
            for key, (path, start, end) in ring.exports.items():
                # SQLite retains each trigger. The editor sees one cut for
                # the union, anchored on the strongest (usually manual) mark.
                keys = (key, *ring.saved[key])
                for other in ring.saved[key]:
                    self.store.attach(other, start, end, path)
                if self.events is not None and len(keys) > 1:
                    points = [self.events.pop(k) for k in keys]
                    moment, _, score = max(points, key=lambda p: (p[2], p[1] == "manual"))
                    labels = " + ".join(dict.fromkeys(p[1] for p in points))
                    self.events[key] = (moment, labels[:200], score)
                self.record(key, path, start, end, live=True)
        return self.finish() | {
            "encoder": ring.encoder,
            "overloaded": overloaded,
            "shortcut_failed": shortcut_failed,
            "captured_seconds": ring.duration,
            "repeated_frames": repeated,
            "skipped_samples": skipped,
            "stale_samples": stale,
            "audio_warnings": track.overflows if track else 0,
        }
