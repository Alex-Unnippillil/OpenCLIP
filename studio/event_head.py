"""Train a small local event head from user-labeled gameplay frames.

CSV columns: video,seconds,session,label,split. Explicit session-disjoint train/test.
Safe NPZ (no pickle); weights and preprocessing tied to a hashed encoder.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np

def fingerprint(checkpoint,architecture):
    p=Path(checkpoint).resolve()
    paths=[p]
    if p.suffix.lower()==".json":
        paths=[p.parent/x for x in ("manifest.json","vision.xml","vision.bin")]
    digest=hashlib.sha256(architecture.encode())
    for path in paths:
        with path.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):
                digest.update(chunk)
    return digest.hexdigest()

def probabilities(logits):
    a=np.asarray(logits,dtype=np.float64)
    a-=a.max(axis=-1,keepdims=True)
    e=np.exp(a)
    return e/e.sum(axis=-1,keepdims=True)

def normalized(x):
    x=np.asarray(x,dtype=np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite feature.")
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-12)

def fit(x,y,nclasses,steps=600,lr=.8):
    x=normalized(x).astype(np.float64)
    y=np.asarray(y,dtype=int)
    if x.ndim!=2 or len(x)!=len(y) or nclasses<2 or steps<1 or not 0<lr<=2:
        raise ValueError("Invalid training data.")
    if (y<0).any() or (y>=nclasses).any():
        raise ValueError("Invalid class index.")
    counts=np.bincount(y,minlength=nclasses)
    if not counts.all():
        raise ValueError("Training split must contain every class.")
    sample=1/counts[y]
    sample/=sample.sum()
    w=np.zeros((x.shape[1],nclasses))
    b=np.zeros(nclasses)
    onehot=np.eye(nclasses)[y]
    for _ in range(steps):
        delta=(probabilities(x@w+b)-onehot)*sample[:,None]
        w-=lr*(x.T@delta+.001*w)
        b-=lr*delta.sum(axis=0)
    return w.astype(np.float32),b.astype(np.float32)

def metrics(y,pred,labels):
    y=np.asarray(y)
    pred=np.asarray(pred)
    if not len(y) or y.shape!=pred.shape:
        raise ValueError("Invalid evaluation arrays.")
    classes={}
    for i,label in enumerate(labels):
        tp=int(((y==i)&(pred==i)).sum())
        fp=int(((y!=i)&(pred==i)).sum())
        fn=int(((y==i)&(pred!=i)).sum())
        precision=tp/max(tp+fp,1)
        recall=tp/max(tp+fn,1)
        classes[label]={"precision":precision,"recall":recall,"f1":2*precision*recall/max(precision+recall,1e-12),"support":tp+fn}
    return {"accuracy":float((y==pred).mean()),"macro_f1":float(np.mean([v["f1"] for v in classes.values()])),"classes":classes}

def load_rows(path):
    path=Path(path).resolve()
    with path.open(newline="",encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    if not 4<=len(rows)<=20000:
        raise ValueError("Provide 4–20,000 labeled rows.")
    sessions={}
    seen={}
    result=[]
    for r in rows:
        try:
            video=(path.parent/r["video"]).resolve()
            t=float(r["seconds"])
            session,label,split=[r[k].strip() for k in ("session","label","split")]
        except (KeyError,ValueError,AttributeError) as e:
            raise ValueError("CSV requires video,seconds,session,label,split.") from e
        if not math.isfinite(t) or t<0 or not session or not label or split not in ("train","test"):
            raise ValueError("Invalid labeled frame.")
        # A session and a source video cannot be used in both partitions.
        for k in ("session:"+session,"video:"+str(video)):
            if k in sessions and sessions[k]!=split:
                raise ValueError("Train/test session or video leakage.")
            sessions[k]=split
        key=(str(video),round(t,3))
        if key in seen:
            raise ValueError("Duplicate labeled frame.")
        seen[key]=True
        result.append((video,t,label,split))
    labels=sorted({r[2] for r in result})
    if "background" not in labels or len(labels)<2:
        raise ValueError("Include background and at least one event class.")
    for split in ("train","test"):
        if {r[2] for r in result if r[3]==split}!=set(labels):
            raise ValueError("Both splits must contain all classes.")
    return result,labels

def train(csv_path,checkpoint,architecture,device,game,out):
    import os
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    import cv2
    import core
    import profiles
    rows,labels=load_rows(csv_path)
    model=core.make_scorer(checkpoint,architecture,device,profiles.labels(game))
    x={"train":[],"test":[]}
    y={"train":[],"test":[]}
    cap=None
    last=None
    try:
        for video,t,label,split in sorted(rows,key=lambda r:(str(r[0]),r[1])):
            if video!=last:
                if cap is not None:
                    cap.release()
                cap=cv2.VideoCapture(str(core.media_path(video)))
                last=video
            cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
            ok,frame=cap.read()
            if not ok:
                raise RuntimeError(f"Cannot read {video} at {t}s.")
            x[split].append(model.embedding(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)))
            y[split].append(labels.index(label))
    finally:
        if cap is not None:
            cap.release()
    w,b=fit(x["train"],y["train"],len(labels))
    report=metrics(y["test"],np.argmax(normalized(x["test"])@w+b,axis=1),labels)
    out=Path(out).resolve()
    if out.suffix!=".npz" or out.exists():
        raise ValueError("Choose a new .npz output path.")
    metadata={"schema":1,"game":game,"labels":labels,"encoder_sha256":fingerprint(checkpoint,architecture),
              "architecture":architecture,"report":report,"training_frames":len(y["train"]),"test_frames":len(y["test"])}
    np.savez_compressed(out,w=w,b=b,metadata=np.asarray(json.dumps(metadata)))
    print(json.dumps(metadata,indent=2))
    return metadata

class EventHead:
    def __init__(self,scorer,filename,checkpoint,architecture,game):
        self.scorer=scorer
        with np.load(filename,allow_pickle=False) as data:
            self.w=np.asarray(data["w"],dtype=np.float32)
            self.b=np.asarray(data["b"],dtype=np.float32)
            meta=json.loads(str(data["metadata"].item()))
        if meta.get("schema")!=1 or meta.get("game")!=game or meta.get("encoder_sha256")!=fingerprint(checkpoint,architecture):
            raise ValueError("Event head does not match game/encoder fingerprint.")
        self.labels=meta["labels"]
        if "background" not in self.labels or len(self.labels)<2 or self.w.ndim!=2 or self.w.shape[1]!=len(self.labels) or self.b.shape!=(len(self.labels),):
            raise ValueError("Invalid event head.")
        if not np.isfinite(self.w).all() or not np.isfinite(self.b).all():
            raise ValueError("Invalid weights.")
    def embedding(self,rgb):
        return self.scorer.embedding(rgb)
    def score(self,rgb):
        v=normalized(self.embedding(rgb))
        probs=probabilities(v@self.w+self.b)
        bg=self.labels.index("background")
        candidates=[i for i in range(len(self.labels)) if i!=bg]
        best=max(candidates,key=lambda i:probs[i])
        # Reject background-dominant frames instead of reporting a false event.
        return float(probs[best]),self.labels[best]

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("checkpoint")
    parser.add_argument("output")
    parser.add_argument("--architecture",default="ViT-B-32")
    parser.add_argument("--device",default="cpu")
    parser.add_argument("--game",default="Generic")
    args=parser.parse_args()
    train(args.csv,args.checkpoint,args.architecture,args.device,args.game,args.output)
