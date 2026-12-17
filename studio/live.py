"""Bounded, single-worker live OBS screenshot analysis and replay extraction."""
import base64
import json
import math
import threading
import time
from pathlib import Path
from dataclasses import dataclass
import core
import profiles

@dataclass
class Trigger:
    threshold: float = .66
    streak: int = 2
    cooldown: float = 25
    hits: int = 0
    last_label: str = ""
    last_event: float = -math.inf
    def update(self, now, score, label):
        if not math.isfinite(score) or score < self.threshold:
            self.hits=0
            self.last_label=""
            return False
        self.hits = self.hits+1 if label==self.last_label else 1
        self.last_label=label
        if self.hits >= self.streak and now-self.last_event >= self.cooldown:
            self.last_event=now
            self.hits=0
            return True
        return False

def screenshot(client, source):
    import cv2
    import numpy as np
    if not source:
        source=client.send("GetCurrentProgramScene",raw=True)["currentProgramSceneName"]
    data=client.send("GetSourceScreenshot",{"sourceName":source,"imageFormat":"jpg",
                      "imageWidth":640,"imageCompressionQuality":75},raw=True)["imageData"]
    if not data.startswith("data:image/jpeg;base64,") or len(data)>5_000_000:
        raise RuntimeError("Unexpected OBS screenshot response.")
    frame=cv2.imdecode(np.frombuffer(base64.b64decode(data.split(",",1)[1],validate=True),np.uint8),cv2.IMREAD_COLOR)
    if frame is None:
        raise RuntimeError("OBS screenshot could not be decoded.")
    return frame

def save_replay(client, stop):
    try:
        previous=client.send("GetLastReplayBufferReplay",raw=True).get("savedReplayPath")
    except Exception:
        previous=None
    client.send("SaveReplayBuffer")
    for _ in range(40):
        if stop.wait(.5):
            return None
        try:
            path=client.send("GetLastReplayBufferReplay",raw=True).get("savedReplayPath")
        except Exception:
            continue
        if path and path!=previous and Path(path).is_file():
            size=Path(path).stat().st_size
            if stop.wait(.5):
                return None
            if size>0 and Path(path).stat().st_size==size:
                return core.import_video(path)
    raise RuntimeError("Replay save not confirmed; check OBS output folder.")

class Monitor:
    def __init__(self, notify):
        self.notify=notify
        self.stop_event=threading.Event()
        self.thread=None
    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()
    def start(self,password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config="",classifier=""):
        if self.running:
            raise RuntimeError("Live recognition already running.")
        profiles.profile(game)
        if not checkpoint:
            raise ValueError("Select a matching local OpenCLIP checkpoint for live AI recognition.")
        if not .2<=rate<=5 or not .05<=threshold<=.99 or not 0<=postroll<=10 or not 5<=cooldown<=300:
            raise ValueError("Invalid live settings.")
        self.stop_event.clear()
        self.thread=threading.Thread(target=self._run,args=(password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config,classifier),daemon=True)
        self.thread.start()
    def stop(self):
        self.stop_event.set()
    def _run(self,password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config,classifier):
        try:
            import obsws_python as obs
            import cv2
            model=core.make_scorer(checkpoint,arch,device,profiles.labels(game),classifier,game)
            from evidence import HUD
            hud=HUD(hud_config,game) if hud_config else None
            trigger=Trigger(threshold=threshold,cooldown=cooldown)
            with obs.ReqClient(host="127.0.0.1",port=4455,password=password,timeout=5) as client:
                if not client.send("GetReplayBufferStatus",raw=True)["outputActive"]:
                    raise RuntimeError("Start OBS replay buffer first.")
                self.notify("Live recognition active: "+game)
                pending=None
                while not self.stop_event.is_set():
                    began=time.monotonic()
                    if pending and began>=pending[0]:
                        _,label,score,origin=pending
                        path=save_replay(client,self.stop_event)
                        if path:
                            meta={"game":game,"candidate_event":label,"score":round(score,4),
                                  "source":str(path),"postroll_seconds":postroll,
                                  "detection":origin,"captured_at":time.time()}
                            path.with_suffix(".json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
                            self.notify("Replay saved: "+str(path))
                        pending=None
                    frame=screenshot(client,source)
                    score,label=model.score(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
                    origin="trained event candidate" if classifier else "zero-shot CLIP candidate"
                    if hud:
                        match=hud.score(frame)
                        if match and match[0]>score:
                            score,label=match
                            origin="HUD template candidate"
                    now=time.monotonic()
                    self.notify(f"{label} | score {score:.3f} | inference cycle {(now-began)*1000:.0f} ms")
                    if pending is None and trigger.update(now,score,label):
                        pending=(now+postroll,label,score,origin)
                        self.notify("Candidate detected; saving after post-roll: "+label)
                    self.stop_event.wait(max(0,1/rate-(time.monotonic()-began)))
        except Exception as e:
            self.notify("Live recognition error: "+str(e))
        finally:
            self.notify("Live recognition stopped.")
