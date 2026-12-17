"""On-demand single-frame visual companion; local installed Ollama only."""
import base64
import math
import core

def ask(model,question,source,timestamp):
    if not model.strip() or not question.strip() or not math.isfinite(timestamp) or timestamp<0:
        raise ValueError("Enter model, question and valid timestamp.")
    if "cloud" in model.lower() or "remote" in model.lower():
        raise ValueError("Use a locally installed vision model, not cloud model.")
    tags=core.local_json(11434,"/api/tags").get("models",[])
    if model not in {x.get("name") for x in tags} and model+":latest" not in {x.get("name") for x in tags}:
        raise ValueError("Model is not listed locally by Ollama.")
    import cv2
    cap=cv2.VideoCapture(str(core.media_path(source)))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC,timestamp*1000)
        ok,frame=cap.read()
        if not ok:
            raise RuntimeError("Unable to decode selected frame.")
        h,w=frame.shape[:2]
        factor=min(1,768/max(h,w))
        if factor<1:
            frame=cv2.resize(frame,(max(1,int(w*factor)),max(1,int(h*factor))))
        ok,encoded=cv2.imencode(".jpg",frame,[cv2.IMWRITE_JPEG_QUALITY,85])
        if not ok:
            raise RuntimeError("Unable to encode frame.")
    finally:
        cap.release()
    reply=core.local_json(11434,"/api/chat",{"model":model,"stream":False,"messages":[
        {"role":"system","content":"Analyze the supplied gameplay frame. Separate visible observations from inference. Do not claim to know what happened before or after the frame."},
        {"role":"user","content":question,"images":[base64.b64encode(encoded.tobytes()).decode("ascii")]}]},timeout=300)
    return reply["message"]["content"]
