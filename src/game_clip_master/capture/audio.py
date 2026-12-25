"""Optional explicitly selected Windows input. Retain a bounded history of mono PCM."""

import math
import threading
import wave
from collections import deque

import numpy as np


def input_devices():
    """Include the audio host so duplicate Windows endpoints can be distinguished."""
    import sounddevice as sd

    hosts = sd.query_hostapis()
    return {
        index: f"{device['name']} ({hosts[device['hostapi']]['name']})"
        for index, device in enumerate(sd.query_devices())
        if device["max_input_channels"] > 0
    }


def check_input(device, expected):
    """Revalidate a saved selection without starting an audio stream."""
    import sounddevice as sd

    if not expected or input_devices().get(device) != expected:
        raise ValueError(
            "Audio input changed. In Settings, use Find inputs and choose it again or turn audio off."
        )
    try:
        sd.check_input_settings(
            device=device, channels=1, samplerate=AudioTrack.rate, dtype="int16"
        )
    except (sd.PortAudioError, ValueError) as exc:
        raise ValueError(
            "This input could not confirm 48 kHz mono. Choose another input or turn audio off."
        ) from exc


class AudioTrack:
    rate = 48000

    def __init__(self, device, history):
        self.device = device
        self.history = math.ceil(history * self.rate)
        self.blocks = deque()
        self.lock = threading.Lock()
        self.count = self.overflows = 0
        self.energy = self.peak = None

    def __enter__(self):
        import sounddevice as sd

        self.stream = sd.InputStream(
            device=self.device,
            channels=1,
            samplerate=self.rate,
            dtype="int16",
            blocksize=960,
            callback=self.callback,
        )
        try:
            self.stream.start()
        except BaseException:
            self.stream.close()
            raise
        return self

    def __exit__(self, *args):
        self.stream.close()

    def callback(self, data, frames, timing, status):
        block = data.tobytes()
        energy = float(np.sqrt(np.mean(np.square(data.astype(np.float32) / 32768))))
        with self.lock:
            if status:
                self.overflows += 1
            self.energy = min(1.0, 5 * energy)
            self.peak = max(self.peak or 0, self.energy)
            self.blocks.append((self.count, block))
            self.count += frames
            while (
                self.blocks
                and self.blocks[0][0] + len(self.blocks[0][1]) // 2 <= self.count - self.history
            ):
                self.blocks.popleft()

    def take_peak(self):
        with self.lock:
            result, self.peak = self.peak, None
            return result

    def samples(self, first, last):
        with self.lock:
            blocks = list(self.blocks)
        pcm = bytearray((last - first) * 2)
        for pos, block in blocks:
            a, b = max(first, pos), min(last, pos + len(block) // 2)
            if a < b:
                pcm[2 * (a - first) : 2 * (b - first)] = block[2 * (a - pos) : 2 * (b - pos)]
        return pcm

    def recent(self, seconds):
        with self.lock:
            last = self.count
        if not last:
            return None
        pcm = self.samples(max(0, last - round(seconds * self.rate)), last)
        return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768

    def save(self, path, start, end):
        pcm = self.samples(round(start * self.rate), round(end * self.rate))
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, self.rate, 0, "NONE", "not compressed"))
            out.writeframes(pcm)
