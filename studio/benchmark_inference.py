"""Measure actual local encoder latency, with explicit devices and no fallback."""
import argparse
import json
import os
import time
from pathlib import Path
import numpy as np
from PIL import Image

def benchmark(checkpoint,architecture,device,game,image,iterations=30,warmup=3):
    if not 1<=iterations<=1000 or not 0<=warmup<=100:
        raise ValueError("Invalid iteration counts.")
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    import core
    import profiles
    with Image.open(image) as im:
        frame=np.asarray(im.convert("RGB"))
    start=time.perf_counter()
    scorer=core.make_scorer(checkpoint,architecture,device,profiles.labels(game))
    initialization=time.perf_counter()-start
    for _ in range(warmup):
        scorer.score(frame)
    values=[]
    for _ in range(iterations):
        start=time.perf_counter()
        score,label=scorer.score(frame)
        values.append((time.perf_counter()-start)*1000)
    return {"device_requested":device,"device_reported":str(scorer.device),"game":game,
        "iterations":iterations,"warmup":warmup,"initialization_seconds":initialization,
        "p50_ms":float(np.percentile(values,50)),"p95_ms":float(np.percentile(values,95)),
        "p99_ms":float(np.percentile(values,99)),"mean_ms":float(np.mean(values)),
        "last_score":score,"last_candidate":label,
        "scope":"frame preprocessing + model inference + scoring; excludes OBS, gaming and video encoding"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkpoint")
    p.add_argument("image")
    p.add_argument("--architecture",default="ViT-B-32")
    p.add_argument("--device",default="cpu")
    p.add_argument("--game",default="Generic")
    p.add_argument("--iterations",type=int,default=30)
    p.add_argument("--warmup",type=int,default=3)
    p.add_argument("--json",dest="output")
    a=p.parse_args()
    result=benchmark(a.checkpoint,a.architecture,a.device,a.game,a.image,a.iterations,a.warmup)
    output=json.dumps(result,indent=2)
    if a.output:
        Path(a.output).write_text(output,encoding="utf-8")
    print(output)
