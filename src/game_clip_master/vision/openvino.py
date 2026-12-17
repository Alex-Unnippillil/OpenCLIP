"""Optional fixed-shape ViT-B/32 image encoder and cached text vectors.

Run native plugins out of process. A bad driver, timeout or compilation failure
retires that device for the session instead of taking the recorder down.
"""

import json
import multiprocessing as mp
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ..drivers import intel_npu_driver
from . import similarity


def export_bundle(clip, destination):
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    import openvino as ov

    if (clip.name, clip.weights, clip.device, clip.naflex) != ("ViT-B-32", "openai", "cpu", False):
        raise ValueError("Export requires a CPU OpenAI ViT-B-32 with fixed image size")
    directory = Path(destination)
    directory.mkdir(parents=True, exist_ok=False)
    example = clip.torch.zeros(1, 3, 224, 224)
    model = ov.convert_model(clip.model.visual, example_input=example, input=[1, 3, 224, 224])
    ov.save_model(model, directory / "vision.xml")
    payload = {"prompts": clip.prompts, "text": clip.text.tolist()}
    (directory / "text.json").write_text(json.dumps(payload), encoding="utf-8")


def preprocess(rgb):
    image = Image.fromarray(rgb)
    w, h = image.size
    image = image.resize((w * 224 // min(w, h), h * 224 // min(w, h)), Image.Resampling.BICUBIC)
    x, y = round((image.width - 224) / 2), round((image.height - 224) / 2)
    pixels = np.asarray(image.crop((x, y, x + 224, y + 224)), dtype=np.float32) / 255
    pixels -= np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
    pixels /= np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])


def _worker(pipe, model, device):
    try:
        os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
        import openvino as ov

        core = ov.Core()
        if device == "LIST":
            pipe.send(core.available_devices)
            return
        compiled = core.compile_model(model, device)
        pipe.send(True)
        while (image := pipe.recv()) is not None:
            pipe.send(np.array(compiled([image])[0]))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        pipe.send(f"{type(exc).__name__}: {exc}")
    finally:
        pipe.close()


class Worker:
    def __init__(self, path, device):
        ctx = mp.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.proc = ctx.Process(target=_worker, args=(child, str(path), device), daemon=True)
        self.proc.start()
        child.close()

    def receive(self, seconds=15):
        if not self.pipe.poll(seconds):
            raise TimeoutError("OpenVINO device did not respond")
        result = self.pipe.recv()
        if isinstance(result, str):
            raise RuntimeError(result)
        return result

    def close(self):
        self.pipe.close()
        self.proc.join(1)
        if self.proc.is_alive():
            self.proc.kill()
            self.proc.join()
        self.proc.close()


def available_devices():
    worker = Worker("", "LIST")
    try:
        return worker.receive()
    finally:
        worker.close()


class OpenVINO:
    def __init__(self, directory):
        self.path = Path(directory) / "vision.xml"
        manifest = json.loads((Path(directory) / "text.json").read_text(encoding="utf-8"))
        self.text = np.asarray(manifest["text"], dtype=np.float32)
        self.prompts = manifest["prompts"]
        self.driver = intel_npu_driver()
        self.errors = {}
        self.device = self.worker = None
        self.candidates = iter(["NPU", "GPU", "CPU"])
        # Warm up before capture so device compilation cannot consume pre-roll.
        self.infer(np.zeros((1, 3, 224, 224), np.float32))

    def infer(self, tensor):
        while True:
            if self.worker is None:
                self.device = next(self.candidates, None)
                if self.device is None:
                    raise RuntimeError(f"No working OpenVINO device: {self.errors}")
                if (
                    self.device == "NPU"
                    and sys.platform == "win32"
                    and not (self.driver and self.driver.get("DriverVersion"))
                ):
                    self.errors["NPU"] = "No Intel NPU driver version reported by Windows"
                    continue
            try:
                if self.worker is None:
                    self.worker = Worker(self.path, self.device)
                    self.worker.receive(120)
                self.worker.pipe.send(tensor)
                return self.worker.receive(10)
            except (RuntimeError, EOFError, OSError) as exc:
                self.errors[self.device] = f"{type(exc).__name__}: {exc}"
                self.close()

    def score(self, rgb):
        vector = self.infer(preprocess(rgb)).astype(np.float32)
        normalized = vector / np.maximum(np.linalg.norm(vector, axis=-1, keepdims=True), 1e-8)
        return similarity(normalized, self.text, self.prompts)

    def close(self):
        if self.worker is not None:
            self.worker.close()
            self.worker = None
