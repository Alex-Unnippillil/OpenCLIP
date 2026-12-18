"""Exercise real media processing and a loopback stand-in for expensive diffusion."""

import json
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from game_clip_master import cinema
from game_clip_master.controls import Controls
from game_clip_master.editor import load, save
from game_clip_master.media import probe
from game_clip_master.storage import Store


def test_shots_respect_event_bounds_and_user_order():
    a = dict(source="a.mp4", start=2, end=17, label="Assist", moment=15)
    b = dict(source="b.mp4", start=1, end=8, moment=1.1, direction="Preserve the blue light")
    x, y = cinema.storyboard([a, b], look="Ink")
    assert (x["start"], x["end"]) == (13.5, 16.5)
    assert (y["start"], y["end"]) == (1, 4) and y["direction"] == b["direction"]
    assert "Assist" in x["direction"] and "direction" not in a
    assert cinema.storyboard([a], 81)[0]["end"] == 17
    for bad in ([], [a] * 11, [a | {"end": 2.24}]):
        with pytest.raises(ValueError):
            cinema.storyboard(bad)


def test_director_only_accepts_local_models_and_bounded_text(sample, monkeypatch):
    (shot,) = cinema.storyboard([dict(source=str(sample()), start=0, end=2)])
    calls = []

    def service(port, route, payload=None, timeout=None):
        calls.append(route)
        assert port == 11434
        if route == "/api/tags":
            return {
                "models": [{"name": "vision:latest"}, {"name": "relay", "remote_host": "other"}]
            }
        assert route == "/api/chat"
        assert payload["messages"][1]["images"][0].startswith("iVBOR")
        return {"message": {"content": "  Silver light\n  on the valley."}}

    monkeypatch.setattr(cinema, "api", service)
    for invalid in ["", "cloud-model", "relay", "missing"]:
        with pytest.raises(ValueError):
            cinema.suggest(shot, invalid)
    assert "/api/chat" not in calls
    assert cinema.suggest(shot, "vision") == "Silver light on the valley."


def test_desktop_director_applies_reviewable_cuts(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.director import Director
    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    editor = window.library
    source = sample()
    path = tmp_path / "plan.json"
    save(
        path,
        dict(
            project="test",
            aspect_ratio="16:9",
            output_fps=30,
            clips=[dict(source=str(source), start=0, end=2.75, moment=1.2)],
        ),
    )
    try:
        window.show()
        assert editor.load(path)
        dialog = Director(editor)
        dialog.look.setCurrentText("Neon")
        assert "Neon" in dialog.prompt.toPlainText()
        dialog.prompt.setPlainText("A quiet close up.")
        QTimer.singleShot(50, dialog.apply.click)
        dialog.run()
        assert editor.current()["direction"] == "A quiet close up."
        editor.write(tmp_path / "saved.json")
        assert load(tmp_path / "saved.json")["clips"][0]["direction"] == "A quiet close up."
        editor.undo()
        assert "direction" not in editor.current()
    finally:
        window.close()
        app.processEvents()


def test_cinematic_worker_roundtrip_and_pause(tmp_path, sample, monkeypatch):
    # Claim the fixed local endpoint before invoking the worker. Never touch an existing server.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = sample()
    original = source.read_bytes()
    inp, out = tmp_path / "in", tmp_path / "out"
    inp.mkdir()
    out.mkdir()
    posted = []
    history = threading.Event()
    controls = Controls()

    class Fixture(BaseHTTPRequestHandler):
        def reply(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            if self.path == "/object_info":
                classes = "UNETLoader CLIPLoader VAELoader LoadVideo GetVideoComponents Canny CLIPTextEncode WanVaceToVideo ModelSamplingSD3 KSampler TrimVideoLatent VAEDecode CreateVideo SaveVideo"
                return self.reply({k: {} for k in classes.split()})
            if self.path.startswith("/history/"):
                if not history.is_set():
                    controls.stop.set()
                    return self.reply({})
                status = {"status_str": "success", "completed": True}
                videos = [dict(type="output", filename="result.mp4")]
                return self.reply(
                    {"abc": {"status": status, "outputs": {"15": {"videos": videos}}}}
                )
            self.send_error(404)

        def do_POST(self):
            graph = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["prompt"]
            posted.append(graph)
            shutil.copy2(inp / graph["4"]["inputs"]["file"], out / "result.mp4")
            self.reply({"prompt_id": "abc"})

    try:
        server = ThreadingHTTPServer(("127.0.0.1", 8188), Fixture)
    except OSError:
        pytest.skip("Local ComfyUI port already occupied")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    options = cinema.MODELS | dict(
        input_dir=str(inp), output_dir=str(out), frames=49, control="canny", seed=7, steps=25
    )
    shots = cinema.storyboard([dict(source=str(source), start=0, end=1.5)])
    try:
        with pytest.raises(ValueError):
            cinema.validate_setup(options | {"lora": "../weights.safetensors"})
        with pytest.raises(RuntimeError, match="paused"):
            cinema.film(tmp_path, controls, lambda msg: None, shots=shots, options=options)
        (key,) = cinema.incomplete()
        history.set()
        result = cinema.film(tmp_path, Controls(), lambda msg: None, resume=key)
        assert not cinema.incomplete()
        (graph,) = posted
        assert graph["7"]["inputs"]["text"] == shots[0]["direction"]
        assert graph["11"]["inputs"]["steps"] == 25
        assert graph["11"]["inputs"]["seed"] == 7
        assert graph["9"]["inputs"]["length"] == 49
        media = probe(result["output"])
        assert (media.width, media.height, media.audio) == (1280, 720, True)
        assert media.duration == pytest.approx(49 / 16, abs=0.1)
        with Store(tmp_path) as store:
            assert store.library()[0]["label"] == "AI film"
        assert source.read_bytes() == original
    finally:
        server.shutdown()
        server.server_close()
