"""Persistent, sequential local video-to-video pipeline.

A manifest is saved before submission; ambiguous POST outcomes require manual
reconciliation, never blind retry. No remote endpoints or model downloads.
"""
from pathlib import Path
import json
import hashlib
import math
import shutil
import time
import uuid
import core
import profiles
import director

def atomic(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,indent=2),encoding="utf-8")
    tmp.replace(path)

def graph(video,prompt,seed,unet,encoder,vae,width=832,height=480,frames=49,steps=20,reference="",lora="",strength=.75,control="canny"):
    if frames<5 or frames>81 or (frames-1)%4 or width%16 or height%16:
        raise ValueError("VACE requires 4n+1 frames and dimensions divisible by 16.")
    def n(cls,**inputs):
        return {"class_type":cls,"inputs":inputs}
    if control not in ("canny","source") or not 0<=strength<=1.5:
        raise ValueError("Invalid control or LoRA strength.")
    nodes = {
        "1":n("UNETLoader",unet_name=unet,weight_dtype="default"),
        "2":n("CLIPLoader",clip_name=encoder,type="wan",device="default"),
        "3":n("VAELoader",vae_name=vae),
        "4":n("LoadVideo",file=video),
        "5":n("GetVideoComponents",video=["4",0]),
        "6":n("Canny",image=["5",0],low_threshold=.4,high_threshold=.8),
        "7":n("CLIPTextEncode",clip=["2",0],text=prompt),
        "8":n("CLIPTextEncode",clip=["2",0],text="flicker, distorted anatomy, inconsistent characters, HUD, text, watermark"),
        "9":n("WanVaceToVideo",positive=["7",0],negative=["8",0],vae=["3",0],control_video=["6",0],
              width=width,height=height,length=frames,batch_size=1,strength=1.0),
        "10":n("ModelSamplingSD3",model=["1",0],shift=8.0),
        "11":n("KSampler",model=["10",0],positive=["9",0],negative=["9",1],latent_image=["9",2],
               seed=seed,steps=steps,cfg=6.0,sampler_name="uni_pc",scheduler="simple",denoise=1.0),
        "12":n("TrimVideoLatent",samples=["11",0],trim_amount=["9",3]),
        "13":n("VAEDecode",samples=["12",0],vae=["3",0]),
        "14":n("CreateVideo",images=["13",0],fps=16.0,codec="none",bit_depth="auto",chroma_subsampling="auto",color_space="sRGB"),
        "15":n("SaveVideo",video=["14",0],filename_prefix="OpenCLIP/anime",format="mp4",**{"format.codec":"h264"}),
    }
    if control=="source":
        nodes["9"]["inputs"]["control_video"]=["5",0]
        del nodes["6"]
    if reference:
        nodes["16"]=n("LoadImage",image=reference)
        nodes["9"]["inputs"]["reference_image"]=["16",0]
    if lora:
        nodes["17"]=n("LoraLoaderModelOnly",model=["1",0],lora_name=lora,strength_model=strength)
        nodes["10"]["inputs"]["model"]=["17",0]
    return nodes

def validate_graph(nodes,catalog):
    """Check node types and installed model choices against the local server."""
    missing={n["class_type"] for n in nodes.values()}-set(catalog)
    if missing:
        raise RuntimeError("Missing ComfyUI nodes: "+", ".join(sorted(missing)))
    for key,field in (("1","unet_name"),("2","clip_name"),("3","vae_name"),("17","lora_name")):
        if key not in nodes:
            continue
        node=nodes[key]
        schema=catalog[node["class_type"]].get("input",{})
        entry=schema.get("required",{}).get(field)
        if isinstance(entry,list) and entry and isinstance(entry[0],list):
            if node["inputs"][field] not in entry[0]:
                raise RuntimeError(f"Model not installed in ComfyUI: {node['inputs'][field]}")
    # Older SaveVideo uses a flat codec selector; newer uses dynamic format.codec.
    schema=catalog["SaveVideo"].get("input",{}).get("required",{})
    if "codec" in schema and "format.codec" not in schema:
        nodes["15"]["inputs"]["codec"]=nodes["15"]["inputs"].pop("format.codec")
    # Older CreateVideo has no advanced color/codec options.
    schema=catalog["CreateVideo"].get("input",{})
    known=set(schema.get("required",{}))|set(schema.get("optional",{}))
    if known:
        for k in ("codec","bit_depth","chroma_subsampling","color_space"):
            if k not in known:
                nodes["14"]["inputs"].pop(k,None)
    return nodes

def plan(total,highlights,max_shots=3,seconds=3.0):
    if not math.isfinite(total) or total<=0 or not 1<=max_shots<=10 or not 1<=seconds<=5:
        raise ValueError("Invalid cinematic plan.")
    selected=sorted(highlights,key=lambda h:h.score,reverse=True)[:max_shots]
    if not selected:
        selected=[core.Highlight(0,min(total,seconds),0,"opening scene")]
    out=[]
    for h in sorted(selected,key=lambda h:h.start):
        a,b=core.bounds(h.start,h.end,total)
        length=min(b-a,seconds)
        start=max(a,(a+b-length)/2)
        out.append({"start":round(start,3),"end":round(start+length,3),"event":h.label,
                    "score":h.score,"state":"new"})
    return out

def output_candidates(history,root):
    root=Path(root).resolve()
    found=[]
    for node in history.get("outputs",{}).values():
        for items in node.values():
            if not isinstance(items,list):
                continue
            for item in items:
                if not isinstance(item,dict) or item.get("type")!="output":
                    continue
                name=item.get("filename","")
                sub=item.get("subfolder","")
                if not isinstance(name,str) or not isinstance(sub,str) or not name:
                    continue
                p=(root/sub/name).resolve()
                if p.is_relative_to(root) and p.suffix.lower() in core.EXT and p.is_file():
                    if p not in found:
                        found.append(p)
    return found

def prepare(source,shot,target,frames):
    # Pad short clips to the fixed diffusion duration; retain source separately.
    seconds=frames/16
    core.run([core.tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-y",
        "-ss",str(shot["start"]),"-i",str(source),"-t",str(shot["end"]-shot["start"]),
        "-an","-vf","fps=16,scale=832:480:force_original_aspect_ratio=decrease,pad=832:480:(ow-iw)/2:(oh-ih)/2,setsar=1",
        "-c:v","libx264","-pix_fmt","yuv420p",str(target)],180)
    # Exactly 49 frames by extending the final frame when needed.
    padded=target.with_name(target.stem+"-padded.mp4")
    core.run([core.tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-y","-i",str(target),
        "-vf",f"tpad=stop_mode=clone:stop_duration={seconds},fps=16","-frames:v",str(frames),
        "-an","-c:v","libx264","-pix_fmt","yuv420p",str(padded)],180)
    padded.replace(target)

def assemble(paths,folder,source=None,shots=None):
    # Every shot has normalized video and stereo AAC. Source audio is
    # trimmed to the corresponding recorded interval and padded with silence.
    lines=[]
    has_audio=False
    if source:
        has_audio=bool(core.run([core.tool("ffprobe"),"-v","error","-select_streams","a:0",
            "-show_entries","stream=index","-of","csv=p=0",str(source)],30).strip())
    for i,p in enumerate(paths):
        name=f"final-shot-{i:03}.mp4"
        length=core.duration(p)
        cmd=[core.tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-y","-i",str(p)]
        if has_audio and shots:
            shot=shots[i]
            cmd += ["-ss",str(shot["start"]),"-t",str(shot["end"]-shot["start"]),"-i",str(source),
                    "-map","0:v:0","-map","1:a:0","-af","apad"]
        else:
            cmd += ["-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-map","0:v:0","-map","1:a:0"]
        cmd += ["-t",str(length),"-vf","fps=24,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1",
                "-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-c:a","aac","-ar","48000","-ac","2",str(folder/name)]
        core.run(cmd,600)
        lines.append("file '"+name+"'")
    concat=folder/"concat.txt"
    concat.write_text("\n".join(lines),encoding="utf-8")
    out=core.unique_output("anime-film")
    core.run([core.tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-n","-f","concat","-safe","1",
              "-i",str(concat),"-c","copy","-movflags","+faststart",str(out)],600)
    return out

def new_job(source,game,highlights,input_dir,output_dir,style,unet,encoder,vae,max_shots=3,job_key=None,reference="",lora="",strength=.75,control="canny",director_model=""):
    source=core.media_path(source)
    profiles.profile(game)
    inp,out=Path(input_dir).resolve(),Path(output_dir).resolve()
    if not input_dir or not output_dir or not inp.is_dir() or not out.is_dir() or inp==out:
        raise ValueError("Choose distinct existing ComfyUI input and output folders.")
    core.init()
    folder=core.ROOT/"cinematics"/(hashlib.sha256(job_key.encode()).hexdigest() if job_key else uuid.uuid4().hex)
    if (folder/"job.json").is_file():
        return folder/"job.json"
    folder.mkdir(parents=True,exist_ok=True)
    # Snapshot input: subsequent resume cannot silently use edited source.
    snapshot=folder/("source"+source.suffix.lower())
    shutil.copy2(source,snapshot)
    reference_copy=""
    if reference:
        from PIL import Image
        reference_copy=str(folder/"reference.png")
        with Image.open(reference) as im:
            im.thumbnail((1536,1536))
            im.convert("RGB").save(reference_copy)
    data={"schema":1,"source":str(snapshot),"game":game,"style":style,"input_dir":str(inp),
          "output_dir":str(out),"models":[unet,encoder,vae],"seed":int(uuid.uuid4().hex[:8],16),
          "shots":plan(core.duration(snapshot),highlights,max_shots),"state":"ready",
          "options":{"reference":reference_copy,"lora":lora,"strength":strength,"control":control,"director_model":director_model}}
    manifest=folder/"job.json"
    atomic(manifest,data)
    return manifest

def execute(manifest,progress=lambda s:None,timeout=7200,paused=lambda:False):
    manifest=Path(manifest).resolve()
    data=json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("schema")!=1:
        raise ValueError("Unsupported job manifest.")
    folder=manifest.parent
    if data.get("state")=="complete":
        return core.media_path(data["final"])
    # The app serializes jobs; prevent two processes from resuming the same job.
    lock=folder/"run.lock"
    try:
        with lock.open("x") as f:
            f.write(str(time.time()))
    except FileExistsError as exc:
        raise RuntimeError("Job locked. If a previous process crashed, verify it stopped before removing run.lock.") from exc
    try:
        source=core.media_path(data["source"])
        inputs=Path(data["input_dir"]).resolve()
        outputs=Path(data["output_dir"]).resolve()
        catalog=core.local_json(8188,"/object_info",timeout=60)
        opts=data.get("options",{})
        frames,steps=opts.get("frames",49),opts.get("steps",20)
        if frames not in (49,81) or steps not in (20,25,30):
            raise ValueError("Unsupported shot length or step count.")
        def checkpoint():
            if paused():
                raise InterruptedError("Film paused. Submitted jobs stay in ComfyUI. Resume in AI director.")
        checkpoint()
        reference=opts.get("reference","")
        ref_name=f"openclip-{folder.name}-reference.png" if reference else ""
        graph_opts={"frames":frames,"steps":steps,"reference":ref_name,"lora":opts.get("lora",""),"strength":opts.get("strength",.75),"control":opts.get("control","canny")}
        validate_graph(graph("x.mp4","x",1,*data["models"],**graph_opts),catalog)
        if reference:
            shutil.copy2(reference,inputs/ref_name)
        paths=[]
        for i,shot in enumerate(data["shots"]):
            checkpoint()
            progress(f"Shot {i+1}/{len(data['shots'])}: {shot['state']}")
            if shot["state"]=="complete":
                paths.append(core.media_path(shot["generated"]))
                continue
            if shot["state"]=="submitting":
                raise RuntimeError("Previous submission outcome unknown. Reconcile ComfyUI history before editing manifest.")
            if shot["state"]=="failed":
                raise RuntimeError("Shot failed. Inspect manifest and ComfyUI errors; no automatic resubmission.")
            if shot["state"]=="new":
                target=inputs/f"openclip-{folder.name}-{i:03}.mp4"
                prepare(source,shot,target,frames)
                prompt=shot.get("direction") or profiles.direction(data["game"],shot["event"],data["style"])
                if opts.get("director_model"):
                    prompt=director.refine(opts["director_model"],source,shot,prompt)
                nodes=validate_graph(graph(target.name,prompt,data["seed"],*data["models"],**graph_opts),catalog)
                checkpoint()
                shot.update(state="submitting",input=str(target),prompt=prompt)
                atomic(manifest,data)
                response=core.local_json(8188,"/prompt",{"prompt":nodes,
                    "client_id":folder.name},timeout=60)
                shot.update(state="submitted",prompt_id=response["prompt_id"])
                atomic(manifest,data)
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                checkpoint()
                history=core.anime_status(shot["prompt_id"])
                if history:
                    status=history.get("status",{})
                    if status.get("status_str")=="error" or (status.get("completed") is True and status.get("status_str")!="success"):
                        shot.update(state="failed",error=status)
                        atomic(manifest,data)
                        raise RuntimeError("ComfyUI reported generation failure.")
                    if status.get("completed") is True and status.get("status_str")=="success":
                        videos=output_candidates(history,outputs)
                        if not videos:
                            raise RuntimeError("Successful job has no accessible video in the selected output folder.")
                        local=folder/f"generated-{i:03}{videos[0].suffix.lower()}"
                        shutil.copy2(videos[0],local)
                        shot.update(state="complete",generated=str(local))
                        atomic(manifest,data)
                        paths.append(local)
                        break
                time.sleep(3)
            else:
                raise TimeoutError("Generation still unconfirmed. Resume this manifest to poll the existing prompt ID.")
        final=assemble(paths,folder,source,data["shots"])
        data.update(state="complete",final=str(final))
        atomic(manifest,data)
        return final
    finally:
        lock.unlink(missing_ok=True)


def replay_jobs():
    """Discover only Studio's live replay sidecars, not arbitrary user videos."""
    core.init()
    jobs=[]
    for path in core.MEDIA.iterdir():
        try:
            sidecar = path.with_suffix(".json")
            if (path.suffix.lower() not in core.EXT or path.is_symlink() or not path.is_file()
                    or sidecar.is_symlink() or not sidecar.is_file() or sidecar.stat().st_size > 1_000_000):
                continue
            meta=json.loads(sidecar.read_text(encoding="utf-8-sig"))
            if not isinstance(meta, dict) or not isinstance(meta.get("game"), str):
                continue
            if meta.get("detection") not in ("zero-shot CLIP candidate","HUD template candidate","trained event candidate") or meta.get("game") not in profiles.PROFILES:
                continue
            if not isinstance(meta.get("candidate_event"),str) or not meta["candidate_event"].strip():
                continue
            after, score = meta.get("postroll_seconds", 3), meta.get("score", 0)
            if type(after) not in (int, float) or not 0 <= after <= 10:
                continue
            if type(score) not in (int, float) or not 0 <= score <= 1:
                continue
            jobs.append((path.stat().st_mtime, path, meta))
        except (OSError, ValueError, RecursionError):
            continue
    return [(path, meta) for _, path, meta in sorted(jobs, key=lambda row: row[0])]

def batch_replays(input_dir,output_dir,style,models,progress=lambda s:None,limit=10,**options):
    if not 1<=limit<=50:
        raise ValueError("Batch limit must be 1–50.")
    finals=[]
    for source,meta in replay_jobs():
        key="replay:"+str(source.resolve())
        folder=core.ROOT/"cinematics"/hashlib.sha256(key.encode()).hexdigest()
        manifest=folder/"job.json"
        if manifest.is_file() and json.loads(manifest.read_text(encoding="utf-8")).get("state")=="complete":
            continue
        if len(finals)>=limit:
            break
        total=core.duration(source)
        # Detection preceded replay save by the configured post-roll, plus
        # variable capture/encoder latency; approximate event location only.
        after=max(0,float(meta.get("postroll_seconds",3)))
        center=max(0,total-after)
        start=max(0,center-2)
        end=min(total,center+1)
        if end<=start:
            start,end=0,min(total,3)
        h=core.Highlight(start,end,float(meta.get("score",0)),meta["candidate_event"])
        progress("Replay: "+source.name+" | "+meta["game"])
        manifest=new_job(source,meta["game"],[h],input_dir,output_dir,style,*models,max_shots=1,job_key=key,**options)
        finals.append(execute(manifest,progress))
    return finals
