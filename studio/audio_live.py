"""Bounded local OBS meter evidence; no waveform or microphone capture.

InputVolumeMeters delivers levels, not audio samples or semantic events.
Only the explicitly selected input's levels are retained.
"""
import math
import statistics
import threading
import time
from collections import deque

def level_for(inputs,name):
    for entry in inputs:
        if not isinstance(entry,dict) or entry.get("inputName")!=name:
            continue
        levels=[]
        for channel in entry.get("inputLevelsMul",[]):
            # OBS reports magnitude, peak, input peak for each channel.
            if not isinstance(channel,(tuple,list)) or not channel:
                continue
            try:
                v=float(channel[0])
            except (ValueError,TypeError):
                continue
            if math.isfinite(v) and v>=0:
                levels.append(min(v,1.))
        return max(levels) if levels else None
    return None

class Meter:
    def __init__(self):
        self.lock=threading.Lock()
        self.name=""
        self.history=deque(maxlen=240)
    def select(self,name):
        with self.lock:
            self.name=name
            self.history.clear()
    def on_input_volume_meters(self,data):
        now=time.monotonic()
        with self.lock:
            if not self.name:
                return
            value=level_for(getattr(data,"inputs",[]),self.name)
            if value is not None:
                self.history.append((now,value))
    def novelty(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            items=list(self.history)
        if not items or now-items[-1][0]>1.0:
            return None
        recent=[v for t,v in items if 0<=now-t<=.5]
        background=[v for t,v in items if .5<now-t<=10]
        if not recent or len(background)<20:
            return None
        floor=max(.015,statistics.median(background))
        return max(0.,min(1.,(max(recent)-floor)/(3*floor)))

def fuse(score,novelty,threshold):
    # Audio cannot trigger an event independently. It can only increase a
    # near-threshold visual candidate by at most .05.
    if novelty is None or not math.isfinite(score) or score<threshold-.05:
        return score
    return min(1.,score+.05*max(0.,min(1.,novelty)))
