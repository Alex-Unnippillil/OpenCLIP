"""Local media pipeline. No Lenovo code or dependencies."""
from __future__ import annotations
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, asdict
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local/share"))) / "OpenCLIP-Gaming-Studio"
MEDIA = ROOT / "media"
OUTPUT = ROOT / "exports"
CONFIG = ROOT / "settings.json"
EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm"}

def init():
    for p in (ROOT, MEDIA, OUTPUT):
        p.mkdir(parents=True, exist_ok=True)

def load_settings():
    init()
    if not CONFIG.exists():
        return {}
    data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("games", []), list):
        raise ValueError("Expected a settings object with a game list.")
    if any(not isinstance(game, str) for game in data.get("games", [])):
        raise ValueError("Expected a list of game paths.")
    return data

def save_settings(data):
    init()
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(CONFIG)
    finally:
        tmp.unlink(missing_ok=True)

def tool(name):
    p = shutil.which(name)
    if not p:
        raise RuntimeError(f"{name} not found on PATH. Install FFmpeg or the relevant utility.")
    return p

def run(args, timeout=600):
    r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout or "Command failed")[-1800:])
    return r.stdout

def media_path(p):
    p = Path(p).expanduser().resolve()
    if not p.is_file() or p.suffix.lower() not in EXT:
        raise ValueError("Select an existing local video file.")
    return p

def unique_output(prefix, suffix=".mp4"):
    init()
    return OUTPUT / (prefix + "-" + uuid.uuid4().hex[:12] + suffix)

def duration(path):
    raw = run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe",
               "-show_entries", "format=duration", "-of", "default=nw=1:nk=1",
               str(media_path(path))], 30).strip()
    try:
        seconds = float(raw)
    except ValueError:
        seconds = 0
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Cannot determine video length. Select a completed recording.")
    return seconds

def bounds(start, end, total):
    if (not all(math.isfinite(x) for x in (start, end, total))
            or not 0 <= start < total or end <= start or end > total + .05):
        raise ValueError("Invalid clip interval.")
    return start, min(end, total)

@dataclass(frozen=True)
class Highlight:
    start: float
    end: float
    score: float
    label: str

def rank_windows(samples, total, count=5, before=5, after=4):
    if (not all(math.isfinite(x) for x in (total, before, after))
            or total <= 0 or count < 1 or before < 0 or after <= 0):
        raise ValueError("Invalid highlight settings.")
    chosen = []
    for t, score, label in sorted(samples, key=lambda s: s[1], reverse=True):
        if not math.isfinite(t) or not math.isfinite(score) or not 0 <= t < total:
            continue
        a, b = max(0, round(t-before, 3)), min(total, round(t+after, 3))
        if b <= a or any(a < c.end and b > c.start for c in chosen):
            continue
        chosen.append(Highlight(a, b, round(float(score), 4), label))
        if len(chosen) >= count:
            break
    return sorted(chosen, key=lambda c: c.start)

DEFAULT_LABELS = ["a dramatic video game battle", "a video game victory screen",
                  "a player achieving an objective", "ordinary video game exploration",
                  "a loading screen or menu"]

class ClipScorer:
    """Explicit local checkpoint; no remote model identifier or automatic download."""
    def __init__(self, checkpoint, architecture="ViT-B-32", device="auto", labels=None):
        import torch
        import open_clip
        from PIL import Image
        self.torch, self.Image = torch, Image
        checkpoint = Path(checkpoint).resolve()
        if not checkpoint.is_file() or checkpoint.suffix.lower() != ".safetensors":
            raise ValueError("Choose a trusted local .safetensors checkpoint.")
        if architecture not in ("ViT-B-32", "ViT-B-16", "ViT-L-14", "ViT-B-32-quickgelu"):
            raise ValueError("Unsupported offline architecture.")
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        self.model, _, self.transform = open_clip.create_model_and_transforms(
            architecture, pretrained=str(checkpoint), device=self.device)
        self.model.eval()
        self.labels = labels or DEFAULT_LABELS
        if len(self.labels) < 3:
            raise ValueError("Supply positive labels followed by two negative labels.")
        tokenizer = open_clip.get_tokenizer(architecture)
        with torch.inference_mode():
            self.text = torch.nn.functional.normalize(self.model.encode_text(tokenizer(self.labels).to(self.device)), dim=-1)
    def _encode(self,rgb):
        t=self.torch
        im=self.transform(self.Image.fromarray(rgb)).unsqueeze(0).to(self.device)
        return t.nn.functional.normalize(self.model.encode_image(im),dim=-1)[0]
    def embedding(self,rgb):
        with self.torch.inference_mode():
            return self._encode(rgb).float().cpu().numpy()
    def score(self, rgb):
        with self.torch.inference_mode():
            scores = self._encode(rgb) @ self.text.T
            n = len(self.labels)-2
            best = int(scores[:n].argmax().item())
            margin = float((scores[best]-scores[n:].max()).item())
            return 1/(1+math.exp(-10*margin)), self.labels[best]

def make_scorer(checkpoint, architecture, device, labels, classifier="",game="Generic"):
    if device.lower().startswith("ov:"):
        from ov_backend import OVScorer
        scorer=OVScorer(checkpoint,device.split(":",1)[1].upper(),labels)
    else:
        scorer=ClipScorer(checkpoint,architecture,device,labels)
    if classifier:
        from event_head import EventHead
        return EventHead(scorer,classifier,checkpoint,architecture,game)
    return scorer

def analyze(path, count=5, sample_fps=2.0, checkpoint="", architecture="ViT-B-32", device="auto", progress=lambda s: None, game="Generic", audio=False, hud_config="", classifier=""):
    import cv2
    import numpy as np
    path = media_path(path)
    total = duration(path)
    if not 0.2 <= sample_fps <= 10 or not 1 <= count <= 100:
        raise ValueError("Sampling must be 0.2–10 FPS, count 1–100.")
    import profiles
    clip = make_scorer(checkpoint, architecture, device, profiles.labels(game),classifier,game) if checkpoint else None
    import evidence
    hud = evidence.HUD(hud_config,game) if hud_config else None
    audio_scores = evidence.audio_track(path,total) if audio else []
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("OpenCV could not decode the video.")
    samples, prev = [], None
    try:
        for i in range(math.ceil(total * sample_fps)):
            t = i / sample_fps
            cap.set(cv2.CAP_PROP_POS_MSEC, t*1000)
            ok, frame = cap.read()
            if not ok:
                continue
            gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90))
            motion = 0.0 if prev is None else min(1.0, float(np.mean(cv2.absdiff(gray, prev)))/50)
            prev = gray
            score, label = motion, "visual change (heuristic)"
            if clip:
                sem, label = clip.score(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                score = .35*motion + .65*sem
            if len(audio_scores) and int(t*2)<len(audio_scores):
                score=.85*score+.15*float(audio_scores[int(t*2)])
            if hud:
                match=hud.score(frame)
                if match and match[0]>score:
                    score,label=match
            samples.append((t, score, label))
            if i % 20 == 0:
                progress(f"Analyzing {t:.1f} / {total:.1f} seconds")
    finally:
        cap.release()
    if not samples:
        raise RuntimeError("No decodable frames.")
    return rank_windows(samples, total, count)

STYLES = {"Original": "null", "Cinematic": "eq=contrast=1.13:saturation=1.1",
          "Dreamy": "eq=brightness=0.04:saturation=0.8",
          "Anime-inspired (filter only)": "eq=contrast=1.2:saturation=1.35,unsharp=5:5:0.8"}

def export_clip(source, start, end, style="Original", vertical=False, out=None):
    source = media_path(source)
    start, end = bounds(float(start), float(end), duration(source))
    return _encode_clip(source, start, end, style, vertical, out)

def _write_video(args, out):
    """Publish completed videos only. Never overwrite an existing destination."""
    if out.exists() or out.is_symlink():
        raise FileExistsError("Choose a new output filename.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".studio-") as temp:
        finished = Path(temp) / "finished.mp4"
        # FFmpeg can return success with just a file header or an audio track
        # when the requested interval falls after the last video timestamp.
        try:
            run([*args, "-abort_on", "empty_output_stream", str(finished)], 3600)
        except RuntimeError as exc:
            if "empty output stream" in str(exc).lower():
                raise ValueError("The trim contains an empty track. Move In earlier or extend Out.") from exc
            raise
        if not finished.stat().st_size:
            raise RuntimeError("FFmpeg produced an empty video.")
        if os.name == "nt":
            # On Windows, rename fails if another export claimed the name.
            finished.rename(out)
        else:
            os.link(finished, out)
    return out

def _encode_clip(source, start, end, style, vertical, out):
    if style not in STYLES:
        raise ValueError("Unknown style.")
    out = Path(out) if out else unique_output("clip")
    if out.resolve() == source:
        raise ValueError("Output must differ from the source.")
    vf = STYLES[style]
    if vertical:
        vf += ",scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
    vf += ",pad=ceil(iw/2)*2:ceil(ih/2)*2"
    return _write_video([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
         "-protocol_whitelist", "file,pipe", "-ss", str(start), "-i", str(source), "-t", str(end-start),
         "-map", "0:V:0", "-map", "0:a:0?", "-vf", vf,
         "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-movflags", "+faststart"], out)

def montage(source, highlights, style="Original", vertical=False):
    if not highlights:
        raise ValueError("Analyze or select at least one clip first.")
    source = media_path(source)
    total = duration(source)
    intervals = [bounds(h.start, h.end, total) for h in highlights]
    out = unique_output("montage")
    with tempfile.TemporaryDirectory(prefix="clipstudio-") as tmp:
        folder = Path(tmp)
        lines = []
        for i, (start, end) in enumerate(intervals):
            name = f"segment-{i:04}.mp4"
            _encode_clip(source, start, end, style, vertical, folder / name)
            lines.append("file '" + name + "'")
        playlist = folder / "concat.txt"
        playlist.write_text("\n".join(lines), encoding="utf-8")
        return _write_video([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
             "-f", "concat", "-safe", "1", "-i", str(playlist), "-c", "copy",
             "-movflags", "+faststart"], out)

class Recorder:
    def __init__(self):
        self.proc = self.path = self.log = None
    def start(self, fps=30, encoder="libx264", audio=""):
        if os.name != "nt":
            raise RuntimeError("Desktop capture currently requires Windows.")
        if self.proc is not None:
            raise RuntimeError("Stop the existing recording first.")
        if fps not in (30, 60) or encoder not in ("libx264", "h264_nvenc"):
            raise ValueError("Invalid capture options.")
        init()
        self.path = MEDIA / ("recording-" + uuid.uuid4().hex[:12] + ".mkv")
        cmd = [tool("ffmpeg"), "-hide_banner", "-loglevel", "warning", "-n",
               "-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]
        if audio:
            cmd += ["-f", "dshow", "-i", "audio="+audio, "-map", "0:v:0", "-map", "1:a:0",
                    "-c:a", "aac"]
        else:
            cmd += ["-an"]
        cmd += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", encoder,
                "-preset", "veryfast" if encoder == "libx264" else "p4",
                "-pix_fmt", "yuv420p", str(self.path)]
        self.log = open(self.path.with_suffix(".log"), "wb")
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=self.log, stderr=self.log,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            self.log.close()
            self.log = None
            raise
        return self.path
    def stop(self):
        if self.proc is None:
            raise RuntimeError("No active recording.")
        p, path = self.proc, self.path
        try:
            if p.poll() is None:
                try:
                    p.stdin.write(b"q\n")
                    p.stdin.flush()
                except BrokenPipeError:
                    pass
                try:
                    p.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    p.terminate()
                    try:
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait()
            if p.returncode != 0 or not path.exists() or path.stat().st_size == 0:
                raise RuntimeError(f"Capture failed; inspect {path.with_suffix('.log')}")
            return path
        finally:
            if p.stdin:
                p.stdin.close()
            self.log.close()
            self.proc = self.log = None

def import_video(path):
    source = media_path(path)
    init()
    target = MEDIA / (source.stem[:80] + "-" + uuid.uuid4().hex[:8] + source.suffix.lower())
    shutil.copy2(source, target)
    return target

def local_videos():
    init()
    return sorted((p for folder in (MEDIA, OUTPUT) for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() in EXT), key=lambda p: p.stat().st_mtime, reverse=True)

def telemetry():
    import psutil
    result = {"CPU %": psutil.cpu_percent(interval=.2), "RAM %": psutil.virtual_memory().percent,
              "Disk free GiB": round(shutil.disk_usage(ROOT).free/2**30, 1)}
    if shutil.which("nvidia-smi"):
        try:
            result["NVIDIA (name, GPU %, VRAM used/total MiB, temperature C)"] = run([
                tool("nvidia-smi"), "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits"], 5).strip()
        except Exception as e:
            result["NVIDIA"] = str(e)
    return result

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError("Redirects are disabled for local model services.")

def local_json(port, endpoint, payload=None, timeout=30):
    if port not in (8188, 11434) or not endpoint.startswith("/") or endpoint.startswith("//"):
        raise ValueError("Only supported loopback model endpoints are permitted.")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(f"http://127.0.0.1:{port}{endpoint}", data=data,
                  headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=timeout) as response:
        return json.load(response)

def ask_companion(model, question):
    if not model.strip() or not question.strip():
        raise ValueError("Enter a local Ollama model and a question.")
    reply = local_json(11434, "/api/chat", {"model": model, "stream": False,
          "messages": [{"role":"system","content":"You are a local gaming and video editing assistant. Be accurate and acknowledge uncertainty."},
                       {"role":"user","content":question}]}, timeout=300)
    return reply["message"]["content"]

def replace_tokens(value, replacements):
    if isinstance(value, dict):
        return {k: replace_tokens(v, replacements) for k, v in value.items()}
    if isinstance(value, list):
        return [replace_tokens(v, replacements) for v in value]
    if isinstance(value, str):
        return replacements.get(value, value)
    return value

def submit_anime(source, workflow_path, input_folder, prompt):
    """Use a user-reviewed, locally installed ComfyUI API-format graph."""
    source = media_path(source)
    workflow = json.loads(Path(workflow_path).read_text(encoding="utf-8"))
    if not isinstance(workflow, dict) or not workflow or not all(isinstance(v, dict) and "class_type" in v and "inputs" in v for v in workflow.values()):
        raise ValueError("Export the workflow in ComfyUI API format, not UI format.")
    text = json.dumps(workflow)
    if '"__VIDEO__"' not in text or '"__PROMPT__"' not in text:
        raise ValueError("Workflow requires exact __VIDEO__ and __PROMPT__ string placeholders.")
    if any(str(n["class_type"]).lower().startswith(("api", "partner")) for n in workflow.values()):
        raise ValueError("Cloud/partner nodes are not supported.")
    folder = Path(input_folder).resolve()
    if not folder.is_dir():
        raise ValueError("Select the actual ComfyUI input directory.")
    name = "studio-" + uuid.uuid4().hex[:12] + source.suffix.lower()
    shutil.copy2(source, folder / name)
    graph = replace_tokens(workflow, {"__VIDEO__": name, "__PROMPT__": prompt})
    reply = local_json(8188, "/prompt", {"prompt": graph, "client_id": uuid.uuid4().hex})
    return reply["prompt_id"]

def anime_status(prompt_id):
    if not prompt_id or any(c not in "0123456789abcdefABCDEF-" for c in prompt_id):
        raise ValueError("Invalid job ID.")
    return local_json(8188, "/history/" + prompt_id).get(prompt_id, {})

def launch_game(path):
    p = Path(path).resolve()
    if os.name != "nt" or not p.is_file() or p.suffix.lower() != ".exe":
        raise ValueError("Select an installed Windows game executable.")
    return subprocess.Popen([str(p)], cwd=str(p.parent))

def current_power_plan():
    return run(["powercfg", "/getactivescheme"], 10) if os.name == "nt" else "Windows only"

def set_wallpaper(path):
    import ctypes
    p = Path(path).resolve()
    if os.name != "nt" or not p.is_file() or p.suffix.lower() not in (".jpg", ".jpeg", ".bmp", ".png"):
        raise ValueError("Select a local Windows wallpaper image.")
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, str(p), 3):
        raise OSError("Windows rejected wallpaper change.")
