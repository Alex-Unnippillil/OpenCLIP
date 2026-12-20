"""Opt-in calibrated HUD templates and bounded offline audio novelty."""
from pathlib import Path
import json
import math
import subprocess
import numpy as np
import core

class HUD:
    def __init__(self,config,game):
        import cv2
        p=Path(config).resolve()
        data=json.loads(p.read_text(encoding="utf-8"))
        if data.get("game")!=game or not 1<=len(data.get("templates",[]))<=32:
            raise ValueError("HUD config must match selected game and contain 1–32 templates.")
        self.items=[]
        for item in data["templates"]:
            region=item["region"]
            if len(region)!=4 or not all(math.isfinite(x) for x in region):
                raise ValueError("Region must be normalized x,y,w,h.")
            x,y,w,h=region
            if min(x,y)<0 or min(w,h)<=0 or x+w>1.00001 or y+h>1.00001:
                raise ValueError("HUD region outside frame.")
            label=str(item["label"]).strip()
            threshold=float(item.get("threshold",.85))
            if not label or not .5<=threshold<=1:
                raise ValueError("Invalid HUD template label/threshold.")
            path=(p.parent/item["image"]).resolve()
            if not path.is_relative_to(p.parent):
                raise ValueError("Template must be inside config folder.")
            image=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
            if image is None or min(image.shape)<4 or float(image.std())<2:
                raise ValueError("Template must contain recognizable grayscale texture: "+str(path))
            self.items.append((label,region,threshold,image))
    def score(self,frame):
        import cv2
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        h,w=gray.shape
        best=None
        for label,(x,y,rw,rh),threshold,template in self.items:
            roi=gray[round(y*h):round((y+rh)*h),round(x*w):round((x+rw)*w)]
            if not roi.size:
                continue
            # Resize cropped region to calibrated template's original dimensions.
            candidate=cv2.resize(roi,(template.shape[1],template.shape[0]))
            score=float(cv2.matchTemplate(candidate,template,cv2.TM_CCOEFF_NORMED)[0,0])
            if math.isfinite(score) and score>=threshold and (best is None or score>best[0]):
                best=(score,label)
        return best

def rms_novelty(samples,rate=8000,window=.5):
    size=max(1,int(rate*window))
    n=len(samples)//size
    if not n:
        return np.zeros(0,dtype=np.float32)
    frames=np.asarray(samples[:n*size],dtype=np.float32).reshape(n,size)/32768
    rms=np.sqrt(np.mean(frames*frames,axis=1))
    floor=max(.01,float(np.median(rms)))
    # Relative loudness only; does not identify words or game sounds.
    return np.clip((rms-floor)/(3*floor),0,1)

def audio_track(path,total):
    # Limit offline decode and memory to one hour; beyond that, vision-only.
    if total>3600:
        return np.zeros(0,dtype=np.float32)
    probe=core.run([core.tool("ffprobe"),"-v","error","-select_streams","a:0",
         "-show_entries","stream=index","-of","csv=p=0",str(path)],30)
    if not probe.strip():
        return np.zeros(0,dtype=np.float32)
    result=subprocess.run([core.tool("ffmpeg"),"-v","error","-nostdin","-i",str(path),
        "-map","0:a:0","-t",str(total),"-ac","1","-ar","8000","-f","s16le","pipe:1"],
        capture_output=True,timeout=600,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode:
        raise RuntimeError("Audio analysis failed: "+result.stderr.decode(errors="replace")[-500:])
    return rms_novelty(np.frombuffer(result.stdout,dtype="<i2"))
