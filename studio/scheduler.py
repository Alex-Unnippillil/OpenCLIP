"""Conservative adaptive sampler using OBS counters and host pressure.

This does not measure game FPS, and it does not change power/clock settings.
"""
import math
from dataclasses import dataclass

@dataclass
class Decision:
    rate:float
    reason:str
    render_loss:float=0
    output_loss:float=0

def finite(v,default=0):
    try:
        v=float(v)
        return v if math.isfinite(v) else default
    except (TypeError,ValueError):
        return default

def loss(previous,current,prefix):
    if not previous:
        return 0.
    a,b=prefix+"SkippedFrames",prefix+"TotalFrames"
    if any(k not in d for d in (previous,current) for k in (a,b)):
        return 0.
    skipped=finite(current[a])-finite(previous[a])
    total=finite(current[b])-finite(previous[b])
    # Reset/restart counters are not evidence of negative or infinite loss.
    return min(1.,skipped/total) if skipped>=0 and total>0 else 0.

class Scheduler:
    def __init__(self,maximum,minimum=.2):
        if not .2<=minimum<=maximum<=5:
            raise ValueError("Invalid sampler bounds.")
        self.maximum=maximum
        self.minimum=minimum
        self.rate=maximum
        self.previous=None
        self.healthy=0
    def update(self,stats,cpu,cycle):
        stats=stats or {}
        render=loss(self.previous,stats,"render")
        output=loss(self.previous,stats,"output")
        if stats:
            self.previous=stats.copy()
        fps=finite(stats.get("activeFps"))
        ms=finite(stats.get("averageFrameRenderTime"))
        reasons=[]
        if render>=.02 or output>=.02:
            reasons.append("OBS skipped frames")
        if fps>0 and ms>0 and ms>=.8*1000/fps:
            reasons.append("OBS render pressure")
        if finite(cpu)>=90:
            reasons.append("host CPU pressure")
        if finite(cycle)>.85/self.rate:
            reasons.append("inference cycle budget")
        if reasons:
            self.rate=max(self.minimum,self.rate*.65)
            self.healthy=0
        elif not stats:
            self.rate=max(self.minimum,self.rate*.8)
            self.healthy=0
            reasons.append("OBS telemetry unavailable")
        else:
            self.healthy+=1
            if self.healthy>=3:
                self.rate=min(self.maximum,self.rate*1.2)
                self.healthy=0
        return Decision(self.rate,", ".join(reasons) or "normal",render,output)
