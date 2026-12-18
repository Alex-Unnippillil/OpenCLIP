"""Run as an isolated child. Exchange JSON and one short, normalized local control reel."""

import json
import re
import sys
from pathlib import Path


def send(**message):
    print(json.dumps(message), flush=True)


def run(request, pause):
    # Import only the project's Studio modules. Never add the media directory to sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
    import cinematic
    import core

    if "check" in request:
        opt = request["check"]
        graph = cinematic.graph(
            "control.mp4",
            "test",
            opt["seed"],
            opt["unet"],
            opt["encoder"],
            opt["vae"],
            frames=opt["frames"],
            steps=opt["steps"],
            control=opt["control"],
            reference="reference.png" if opt.get("reference") else "",
            lora=opt.get("lora", ""),
        )
        try:
            catalog = core.local_json(8188, "/object_info", timeout=45)
        except OSError as exc:
            raise RuntimeError(
                "Start ComfyUI on 127.0.0.1 port 8188 and check the model folders."
            ) from exc
        cinematic.validate_graph(graph, catalog)
        return {"ready": True}

    if "create" in request:
        opt = request["create"]
        shots = []
        t = 0
        for shot in request["shots"]:
            end = t + shot["duration"]
            shots.append(
                dict(
                    start=t,
                    end=end,
                    event="Edited shot",
                    score=0,
                    state="new",
                    direction=shot["direction"],
                )
            )
            t = end
        manifest = cinematic.new_job(
            request["source"],
            "Generic",
            [],
            opt["input_dir"],
            opt["output_dir"],
            "Cinematic",
            opt["unet"],
            opt["encoder"],
            opt["vae"],
            reference=opt.get("reference", ""),
            control=opt["control"],
            lora=opt.get("lora", ""),
        )
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data.update(origin="clip-master", shots=shots, seed=opt["seed"])
        data["options"].update(frames=opt["frames"], steps=opt["steps"])
        cinematic.atomic(manifest, data)
        return {"key": manifest.parent.name}

    key = request.get("resume", "")
    if not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("Invalid film identifier.")
    root = (core.ROOT / "cinematics").resolve()
    manifest = (root / key / "job.json").resolve(strict=True)
    if manifest != root / key / "job.json":
        raise ValueError("Film must be inside the Studio job folder.")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (
        data.get("origin") != "clip-master"
        or Path(data["source"]).resolve() != manifest.parent / "source.mp4"
    ):
        raise ValueError("This is not a Clip Master film.")
    result = cinematic.execute(
        manifest, progress=lambda status: send(status=status), paused=pause.exists
    )
    return {"final": str(result)}


if __name__ == "__main__":
    try:
        send(**run(json.loads(sys.stdin.readline()), Path(sys.argv[1])))
    except Exception as exc:
        send(error=str(exc)[:500])
        sys.exit(1)
