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
import game_registry
from scheduler import Scheduler
from audio_live import Meter, fuse
from contextlib import ExitStack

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
    def start(self,password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config="",classifier="",registry_path="",adaptive=True,audio_input=""):
        if self.running:
            raise RuntimeError("Live recognition already running.")
        entries=game_registry.load(registry_path) if registry_path else None
        if not entries:
            profiles.profile(game)
            if not checkpoint:
                raise ValueError("Select a matching local OpenCLIP checkpoint for live AI recognition.")
        if not .2<=rate<=5 or not .05<=threshold<=.99 or not 0<=postroll<=10 or not 5<=cooldown<=300:
            raise ValueError("Invalid live settings.")
        self.stop_event.clear()
        self.thread=threading.Thread(target=self._run,args=(password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config,classifier,entries,adaptive,audio_input),daemon=True)
        self.thread.start()
    def stop(self):
        self.stop_event.set()
    def _run(self,password,source,game,checkpoint,arch,device,rate,threshold,postroll,cooldown,hud_config,classifier,entries,adaptive,audio_input):
        try:
            import obsws_python as obs
            import cv2
            import psutil
            from evidence import HUD
            trigger=Trigger(threshold=threshold,cooldown=cooldown)
            stable=game_registry.StableGame()
            scheduler=Scheduler(rate)
            current=None
            model=hud=None
            manual=game_registry.GameConfig(game,(),source,checkpoint,arch,device,hud_config,classifier,audio_input=audio_input)
            last_stats=0.
            cycle=0.
            decision=None
            waiting=False
            scene_since=None
            meter=Meter()
            psutil.cpu_percent(interval=None)
            with ExitStack() as stack:
                client=stack.enter_context(obs.ReqClient(host="127.0.0.1",port=4455,password=password,timeout=5))
                if audio_input or (entries and any(e.audio_input for e in entries.values())):
                    events=obs.EventClient(host="127.0.0.1",port=4455,password=password,timeout=5,subs=1<<16)
                    stack.callback(events.disconnect)
                    events.callback.register(meter.on_input_volume_meters)
                if not client.send("GetReplayBufferStatus",raw=True)["outputActive"]:
                    raise RuntimeError("Start OBS replay buffer first.")
                self.notify("Live recognition active: "+("automatic foreground mode" if entries else game))
                pending=None
                while not self.stop_event.is_set():
                    began=time.monotonic()
                    selected=stable.update(game_registry.resolve(game_registry.foreground_executable(),entries)) if entries else manual
                    if selected is None:
                        # Do not analyze desktop/chat or preserve a stale pending event.
                        pending=None
                        scene_since=None
                        trigger.hits=0
                        trigger.last_label=""
                        if not waiting:
                            self.notify("Automatic mode paused: no stable supported foreground game.")
                            waiting=True
                        self.stop_event.wait(.5)
                        continue
                    waiting=False
                    if selected!=current:
                        pending=None
                        trigger.hits=0
                        trigger.last_label=""
                        model=hud=None
                        self.notify("Loading game profile: "+selected.game+" | "+selected.device)
                        model=core.make_scorer(selected.checkpoint,selected.architecture,selected.device,
                            profiles.labels(selected.game),selected.classifier,selected.game)
                        hud=HUD(selected.hud,selected.game) if selected.hud else None
                        current=selected
                        meter.select(current.audio_input)
                        scene_since=None
                        scheduler=Scheduler(rate)
                        last_stats=0.
                        cycle=0.
                        # Model loading may take seconds; recheck foreground next cycle.
                        continue
                    if self.stop_event.is_set():
                        break
                    if entries:
                        actual=client.send("GetCurrentProgramScene",raw=True).get("currentProgramSceneName")
                        if actual!=current.program_scene:
                            pending=None
                            scene_since=None
                            trigger.hits=0
                            trigger.last_label=""
                            self.notify("Automatic mode paused: expected OBS program scene "+current.program_scene)
                            self.stop_event.wait(.5)
                            continue
                        if scene_since is None:
                            scene_since=began
                        if began-scene_since<current.settle_seconds:
                            self.notify(f"Buffer settling: {current.game} | {current.settle_seconds-(began-scene_since):.1f}s remaining")
                            self.stop_event.wait(.5)
                            continue
                    if pending and began>=pending[0]:
                        _,label,score,origin,visual,novelty=pending
                        path=save_replay(client,self.stop_event)
                        if path:
                            meta={"game":current.game,"candidate_event":label,"score":round(score,4),
                                  "source":str(path),"postroll_seconds":postroll,
                                  "detection":origin,"captured_at":time.time(),"inference_device":current.device,"obs_source":current.source,"visual_score":visual,"audio_novelty":novelty}
                            sidecar=path.with_suffix(".json")
                            temp=sidecar.with_suffix(".tmp")
                            temp.write_text(json.dumps(meta,indent=2),encoding="utf-8")
                            temp.replace(sidecar)
                            self.notify("Replay saved: "+str(path))
                        pending=None
                    # Saving may take seconds; recheck focus before taking another image.
                    if entries and game_registry.resolve(game_registry.foreground_executable(),entries)!=current:
                        pending=None
                        scene_since=None
                        trigger.hits=0
                        trigger.last_label=""
                        continue
                    if adaptive and began-last_stats>=2:
                        try:
                            stats=client.send("GetStats",raw=True)
                        except Exception:
                            stats={}
                        decision=scheduler.update(stats,psutil.cpu_percent(interval=None),cycle)
                        last_stats=began
                    capture_start=time.monotonic()
                    frame=screenshot(client,current.source)
                    score,label=model.score(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
                    origin="trained event candidate" if current.classifier else "zero-shot CLIP candidate"
                    if hud:
                        match=hud.score(frame)
                        if match and match[0]>score:
                            score,label=match
                            origin="HUD template candidate"
                    visual=score
                    novelty=meter.novelty() if current.audio_input else None
                    score=fuse(score,novelty,threshold)
                    now=time.monotonic()
                    cycle=now-capture_start
                    if entries and game_registry.resolve(game_registry.foreground_executable(),entries)!=current:
                        pending=None
                        scene_since=None
                        trigger.hits=0
                        trigger.last_label=""
                        continue
                    actual_rate=scheduler.rate if adaptive else rate
                    reason=decision.reason if adaptive and decision else "fixed"
                    self.notify(f"{current.game} | {label} | score {score:.3f} | {cycle*1000:.0f} ms | {actual_rate:.2f} samples/s ({reason})")
                    if pending is None and trigger.update(now,score,label):
                        pending=(now+postroll,label,score,origin,round(visual,4),None if novelty is None else round(novelty,4))
                        self.notify("Candidate detected; saving after post-roll: "+label)
                    delay=max(0,1/actual_rate-(time.monotonic()-began))
                    if pending:
                        delay=min(delay,max(0,pending[0]-time.monotonic()))
                    self.stop_event.wait(delay)
        except Exception as e:
            self.notify("Live recognition stopped with error: "+str(e))
        else:
            self.notify("Live recognition stopped.")
