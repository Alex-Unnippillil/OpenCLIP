"""Local OpenVINO vision-only CLIP bundle. No implicit downloads/fallback."""
import argparse
import json
import math
import os
from pathlib import Path
import numpy as np
from PIL import Image

def preprocess(rgb, size, mean, std):
    image=Image.fromarray(np.asarray(rgb,dtype=np.uint8)).convert("RGB")
    w,h=image.size
    if min(w,h)<=0:
        raise ValueError("Empty image.")
    nw,nh=(size,int(size*h/w)) if w<=h else (int(size*w/h),size)
    image=image.resize((nw,nh),Image.Resampling.BICUBIC)
    left,top=round((nw-size)/2),round((nh-size)/2)
    image=image.crop((left,top,left+size,top+size))
    x=np.asarray(image,dtype=np.float32)/255
    x=(x-np.asarray(mean,dtype=np.float32))/np.asarray(std,dtype=np.float32)
    return np.ascontiguousarray(x.transpose(2,0,1)[None])

def rank(embedding,text,labels):
    v=np.asarray(embedding,dtype=np.float32).reshape(-1)
    text=np.asarray(text,dtype=np.float32)
    if text.ndim!=2 or len(labels)!=len(text) or len(labels)<3 or text.shape[1]!=len(v):
        raise ValueError("Invalid embedding dimensions.")
    if not np.isfinite(v).all() or not np.isfinite(text).all():
        raise ValueError("Nonfinite embedding.")
    v=v/max(float(np.linalg.norm(v)),1e-12)
    text=text/np.maximum(np.linalg.norm(text,axis=1,keepdims=True),1e-12)
    scores=text@v
    i=int(np.argmax(scores[:-2]))
    margin=float(scores[i]-max(scores[-2:]))
    return 1/(1+math.exp(-10*margin)),labels[i]

class OVScorer:
    def __init__(self,bundle,device,labels):
        import openvino as ov
        path=Path(bundle).resolve()
        if path.is_file():
            path=path.parent
        data=json.loads((path/"manifest.json").read_text(encoding="utf-8"))
        if data.get("schema")!=1 or data.get("labels")!=list(labels):
            raise ValueError("Bundle labels must match the selected game profile. Export a matching bundle.")
        self.labels=list(labels)
        self.size=int(data["size"])
        self.mean,self.std=data["mean"],data["std"]
        self.text=np.load(path/"text.npy",allow_pickle=False)
        if device not in ("NPU","CPU","GPU"):
            raise ValueError("Choose explicit OpenVINO NPU, CPU or GPU.")
        runtime=ov.Core()
        if not any(d==device or d.startswith(device+".") for d in runtime.available_devices):
            raise RuntimeError(f"OpenVINO {device} unavailable; detected {runtime.available_devices}. Check drivers.")
        self.model=runtime.compile_model(str(path/"vision.xml"),device,{"PERFORMANCE_HINT":"LATENCY"})
        self.request=self.model.create_infer_request()
        self.device="OpenVINO "+device
        if list(self.model.input(0).shape)!=[1,3,self.size,self.size]:
            raise ValueError("Unexpected vision input shape.")
    def embedding(self,rgb):
        result=self.request.infer({0:preprocess(rgb,self.size,self.mean,self.std)})
        v=np.asarray(next(iter(result.values())),dtype=np.float32).reshape(-1)
        return v/max(float(np.linalg.norm(v)),1e-12)
    def score(self,rgb):
        return rank(self.embedding(rgb),self.text,self.labels)

def export(checkpoint,architecture,game,destination):
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    import torch
    import openvino as ov
    import core
    import profiles
    scorer=core.ClipScorer(checkpoint,architecture,"cpu",profiles.labels(game))
    model=scorer.model
    cfg=getattr(model.visual,"preprocess_cfg",None)
    if not cfg:
        raise ValueError("Missing OpenCLIP preprocessing configuration.")
    size=cfg["size"]
    if isinstance(size,(tuple,list)):
        if len(size)!=2 or size[0]!=size[1]:
            raise ValueError("Only square CLIP inputs supported.")
        size=size[0]
    if cfg.get("resize_mode","shortest")!="shortest" or cfg.get("interpolation","bicubic")!="bicubic":
        raise ValueError("Only shortest-edge bicubic preprocessing supported.")
    mean,std=list(cfg["mean"]),list(cfg["std"])
    # Verify pixel transforms against the exact training-library evaluation transform.
    rgb=np.random.default_rng(123).integers(0,256,(317,521,3),dtype=np.uint8)
    ref=scorer.transform(Image.fromarray(rgb)).unsqueeze(0).numpy()
    actual=preprocess(rgb,size,mean,std)
    if not np.allclose(ref,actual,atol=1e-5):
        raise RuntimeError("Preprocessing mismatch; refusing incompatible bundle.")
    class Vision(torch.nn.Module):
        def __init__(self,m):
            super().__init__()
            self.m=m
        def forward(self,x):
            return self.m.encode_image(x)
    sample=torch.from_numpy(actual)
    wrapper=Vision(model).eval()
    with torch.no_grad():
        expected=wrapper(sample).numpy()
        converted=ov.convert_model(wrapper,example_input=sample)
    # Verify numerical agreement on CPU before saving (NPU is validated separately).
    compiled=ov.Core().compile_model(converted,"CPU")
    result=next(iter(compiled([actual]).values()))
    a=expected.reshape(-1)
    b=result.reshape(-1)
    agreement=float(a@b/max(np.linalg.norm(a)*np.linalg.norm(b),1e-12))
    if not math.isfinite(agreement) or agreement<.995:
        raise RuntimeError(f"Conversion parity failed: {agreement}")
    folder=Path(destination).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    ov.save_model(converted,folder/"vision.xml",compress_to_fp16=True)
    np.save(folder/"text.npy",scorer.text.cpu().numpy(),allow_pickle=False)
    (folder/"manifest.json").write_text(json.dumps({"schema":1,"architecture":architecture,
        "game":game,"labels":profiles.labels(game),"size":int(size),"mean":mean,"std":std,
        "conversion_cpu_cosine":agreement},indent=2),encoding="utf-8")
    return folder

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Export trusted local CLIP weights to static OpenVINO IR.")
    parser.add_argument("checkpoint")
    parser.add_argument("destination")
    parser.add_argument("--architecture",default="ViT-B-32")
    parser.add_argument("--game",default="Generic")
    args=parser.parse_args()
    print(export(args.checkpoint,args.architecture,args.game,args.destination))
