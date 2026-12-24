"""OpenCLIP Gaming Studio desktop interface."""
import os
# Prevent implicit model downloads during use.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import json
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import core
import obs_control
import live
import profiles
import cinematic
import vision_companion

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        core.init()
        self.title("OpenCLIP Gaming Studio | Local workstation")
        self.geometry("1120x760")
        self.minsize(850, 620)
        self.configure(bg="#121825")
        self.settings_error = ""
        try:
            self.settings = core.load_settings()
        except (OSError, ValueError, RecursionError) as exc:
            self.settings = {}
            self.settings_error = f"Could not load {core.CONFIG.name}. Game list changes are temporary. {exc}"
        self.recorder = core.Recorder()
        self.events = queue.Queue()
        self.busy = False
        self.highlights = []
        self.source = None
        self.game_paths = list(self.settings.get("games", []))
        self.job_id = ""
        self.status = tk.StringVar(value=self.settings_error or "Ready | No cloud services required")
        self.theme()
        title = tk.Frame(self, bg="#121825")
        title.pack(fill="x", padx=22, pady=15)
        tk.Label(title, text="OPENCLIP  /  GAMING STUDIO", bg="#121825", fg="#e5edff", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        tk.Label(title, text="LOCAL CAPTURE • INTELLIGENT HIGHLIGHTS • CINEMATIC AI", bg="#121825", fg="#80baff", font=("Segoe UI", 10)).pack(anchor="w")
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=20, pady=8)
        self.home()
        self.games()
        self.capture()
        self.editor()
        self.anime()
        self.companion()
        self.obs_page()
        self.live_page()
        self.cinematic_page()
        ttk.Label(self, textvariable=self.status, padding=12).pack(fill="x")
        self.after(100, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def theme(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", font=("Segoe UI", 10), background="#1b2536", foreground="#e4ecfa")
        s.configure("TFrame", background="#1b2536")
        s.configure("TButton", background="#294763", foreground="#f2f6ff", padding=8)
        s.map("TButton", background=[("active", "#376b93")])
        s.configure("TNotebook", background="#121825", borderwidth=0)
        s.configure("TNotebook.Tab", padding=(12, 9))
        s.map("TNotebook.Tab", background=[("selected", "#315b83")])
        s.configure("TEntry", fieldbackground="#f2f5fa", foreground="#162234")
        s.configure("TCombobox", fieldbackground="#f2f5fa", foreground="#162234")
        s.configure("Treeview", background="#202e42", fieldbackground="#202e42", foreground="#e4ecfa", rowheight=28)
        s.configure("Treeview.Heading", background="#294763", foreground="#e4ecfa")

    def page(self, title, desc):
        p = ttk.Frame(self.tabs, padding=20)
        self.tabs.add(p, text=title)
        ttk.Label(p, text=title, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(p, text=desc, wraplength=900).pack(anchor="w", pady=(4, 16))
        return p

    def buttons(self, parent, items):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=6)
        for label, fn in items:
            ttk.Button(r, text=label, command=lambda f=fn: self.guard(f)).pack(side="left", padx=(0, 8))
        return r

    def guard(self, fn):
        try:
            fn()
        except Exception as e:
            messagebox.showerror("Operation failed", str(e))

    def field(self, parent, title, default="", browse=None):
        r = ttk.Frame(parent)
        r.pack(fill="x", pady=5)
        ttk.Label(r, text=title, width=25).pack(side="left")
        v = tk.StringVar(value=default)
        ttk.Entry(r, textvariable=v).pack(side="left", fill="x", expand=True)
        if browse:
            def pick():
                p = filedialog.askdirectory() if browse == "dir" else filedialog.askopenfilename()
                if p:
                    v.set(p)
            ttk.Button(r, text="Browse", command=pick).pack(side="left", padx=5)
        return v

    def text(self, parent, height=10):
        w = tk.Text(parent, bg="#101824", fg="#d8e8ff", insertbackground="white", height=height, wrap="word")
        w.pack(fill="both", expand=True, pady=8)
        return w

    def write(self, w, value):
        w.delete("1.0", "end")
        w.insert("1.0", str(value))

    def work(self, fn, done=lambda x: None):
        if self.busy:
            raise RuntimeError("A local job is already running.")
        self.busy = True
        self.status.set("Working locally…")
        def runner():
            try:
                self.events.put(("done", done, fn()))
            except Exception as e:
                self.events.put(("error", None, str(e)))
        threading.Thread(target=runner, daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, callback, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "live":
                self.live_status.set(data)
                if data.startswith("Replay saved:"):
                    self.refresh_library()
                continue
            if kind == "progress":
                self.status.set(data)
                continue
            self.busy = False
            self.status.set("Ready" if kind == "done" else "Operation failed")
            if kind == "error":
                messagebox.showerror("Local job failed", data)
            else:
                self.guard(lambda callback=callback, data=data: callback(data))
        self.after(100, self.poll)

    def home(self):
        p = self.page("Dashboard", "Hardware telemetry and local system information. No firmware or overclocking commands.")
        self.stats = self.text(p)
        self.buttons(p, [("Refresh telemetry", lambda: self.work(core.telemetry, lambda x:self.write(self.stats, json.dumps(x, indent=2)))),
                         ("Active power plan", lambda: self.work(core.current_power_plan, lambda x:self.write(self.stats,x))),
                         ("Set wallpaper", self.wallpaper), ("Open media folder", lambda:self.open_path(core.ROOT))])

    def open_path(self, path):
        if os.name == "nt":
            os.startfile(str(path))
        else:
            raise RuntimeError("Open the path manually: " + str(path))

    def wallpaper(self):
        p = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp")])
        if p and messagebox.askyesno("Wallpaper", "Replace your current Windows desktop wallpaper?"):
            core.set_wallpaper(p)

    def games(self):
        p = self.page("Games", "Manage and launch your locally installed games. No store account or game injection.")
        self.game_list = tk.Listbox(p, bg="#101824", fg="white", selectbackground="#315b83")
        self.game_list.pack(fill="both", expand=True)
        self.buttons(p, [("Add game EXE", self.add_game), ("Launch selected", self.run_game), ("Remove selected", self.remove_game)])
        self.refresh_games(save=False)

    def refresh_games(self, save=True):
        self.game_list.delete(0,"end")
        for x in self.game_paths:
            self.game_list.insert("end",x)
        self.settings["games"] = self.game_paths
        if save:
            if self.settings_error:
                self.status.set(self.settings_error)
            else:
                core.save_settings(self.settings)

    def add_game(self):
        p = filedialog.askopenfilename(filetypes=[("Windows executables","*.exe")])
        if p and p not in self.game_paths:
            self.game_paths.append(p)
            self.refresh_games()

    def game_index(self):
        sel = self.game_list.curselection()
        if not sel:
            raise ValueError("Select a game.")
        return sel[0]

    def run_game(self):
        core.launch_game(self.game_paths[self.game_index()])

    def remove_game(self):
        self.game_paths.pop(self.game_index())
        self.refresh_games()

    def capture(self):
        p = self.page("Capture & library", "Record your Windows desktop or import completed gameplay recordings, including OBS replay clips.")
        self.fps = self.field(p,"Capture FPS","30")
        self.encoder = self.field(p,"Encoder","h264_nvenc")
        self.audio = self.field(p,"DirectShow audio device","")
        self.buttons(p, [("Start recording", self.start_record), ("Stop recording", self.stop_record),
                         ("Import video", self.import_media), ("Refresh library", self.refresh_library)])
        self.library = tk.Listbox(p, bg="#101824", fg="white", selectbackground="#315b83")
        self.library.pack(fill="both", expand=True)
        self.buttons(p,[("Open selected",lambda:self.open_path(self.library_path())),
                        ("Edit selected",lambda:self.set_source(self.library_path())),
                        ("Open export folder",lambda:self.open_path(core.OUTPUT))])
        self.refresh_library()

    def refresh_library(self):
        self.paths = [p for p in core.local_videos() if p != self.recorder.path or self.recorder.proc is None]
        self.library.delete(0,"end")
        for p in self.paths:
            self.library.insert("end",f"{p.name}   |   {p.stat().st_size/2**20:.1f} MiB")

    def library_path(self):
        sel = self.library.curselection()
        if not sel:
            raise ValueError("Select a video.")
        return self.paths[sel[0]]

    def start_record(self):
        if self.busy or self.monitor.running:
            raise RuntimeError("Finish the current job and stop live AI before recording.")
        if messagebox.askyesno("Screen recording", "Capture your desktop, potentially including private information?"):
            path = self.recorder.start(int(self.fps.get()),self.encoder.get(),self.audio.get())
            self.status.set("Recording: "+path.name)

    def stop_record(self):
        self.work(self.recorder.stop, self.completed_recording)

    def completed_recording(self,p):
        self.refresh_library()
        self.set_source(p)
        if self.auto_montage.get():
            n,f,cp,a=int(self.count.get()),float(self.sample.get()),self.checkpoint.get(),self.arch.get()
            s,v=self.style.get(),self.vertical.get()
            game=self.live_game.get()
            device,audio,hud,clf=self.live_device.get(),self.audio_evidence.get(),self.hud_config.get(),self.event_classifier.get()
            def process():
                hs=core.analyze(p,n,f,cp,a,device,progress=lambda msg:self.events.put(("progress",None,msg)),game=game,audio=audio,hud_config=hud,classifier=clf)
                return hs,core.montage(p,hs,s,v)
            def done(result):
                hs,out=result
                self.analysis_done(hs)
                self.output_done(out)
            self.work(process,done)

    def import_media(self):
        p = filedialog.askopenfilename(filetypes=[("Video","*.mp4 *.mkv *.mov *.avi *.webm")])
        if p:
            self.work(lambda:core.import_video(p),lambda x:(self.refresh_library(),self.set_source(x)))

    def editor(self):
        p = self.page("Clip master", "Analyze recorded footage, rank non-overlapping highlights, trim clips, apply styles and export montages.")
        self.source_label = tk.StringVar(value="No video selected")
        ttk.Label(p,textvariable=self.source_label,wraplength=900).pack(anchor="w")
        self.buttons(p,[("Choose source",self.choose_source),("Preview source",lambda:self.open_path(self.get_source()))])
        self.checkpoint = self.field(p,"CLIP weights / OV manifest","","file")
        self.audio_evidence=tk.BooleanVar(value=True)
        ttk.Checkbutton(p,text="Use recorded audio loudness as supplemental evidence",variable=self.audio_evidence).pack(anchor="w")
        self.arch = self.field(p,"CLIP architecture","ViT-B-32")
        self.count = self.field(p,"Maximum highlights","5")
        self.sample = self.field(p,"Analysis FPS","2")
        self.auto_montage = tk.BooleanVar(value=False)
        ttk.Checkbutton(p,text="Automatically analyze and export montage after recording stops",variable=self.auto_montage).pack(anchor="w")
        self.buttons(p,[("Analyze highlights",self.analyze)])
        self.tree = ttk.Treeview(p,columns=("start","end","score","label"),show="headings",height=6)
        for k,w in (("start",90),("end",90),("score",90),("label",420)):
            self.tree.heading(k,text=k.title())
            self.tree.column(k,width=w)
        self.tree.pack(fill="both",expand=True,pady=6)
        self.tree.bind("<<TreeviewSelect>>",self.select_highlight)
        r = ttk.Frame(p)
        r.pack(fill="x",pady=5)
        self.start = tk.StringVar(value="0")
        self.end = tk.StringVar(value="5")
        self.style = tk.StringVar(value="Original")
        self.vertical = tk.BooleanVar()
        for title,v in (("Start (s)",self.start),("End (s)",self.end)):
            ttk.Label(r,text=title).pack(side="left")
            ttk.Entry(r,textvariable=v,width=8).pack(side="left",padx=5)
        ttk.Combobox(r,textvariable=self.style,values=list(core.STYLES),state="readonly",width=25).pack(side="left",padx=8)
        ttk.Checkbutton(r,text="Vertical 9:16",variable=self.vertical).pack(side="left")
        self.buttons(p,[("Export interval",self.export),("Export montage",self.export_montage),("Save highlight JSON",self.save_highlights)])
        self.buttons(p,[("Add interval",lambda:self.edit_timeline("add")),("Update selected",lambda:self.edit_timeline("update")),("Remove",lambda:self.edit_timeline("remove")),("Move up",lambda:self.edit_timeline("up")),("Move down",lambda:self.edit_timeline("down"))])

    def edit_timeline(self,action):
        if self.busy:
            raise RuntimeError("Finish the active job first.")
        source=self.get_source()
        sel=self.tree.selection()
        index=int(sel[0]) if sel else None
        if action in ("add","update"):
            if action=="update" and index is None:
                raise ValueError("Select a clip first.")
            a,b=core.bounds(float(self.start.get()),float(self.end.get()),core.duration(source))
            if action=="add":
                self.highlights.append(core.Highlight(a,b,1.0,"manual interval"))
                index=len(self.highlights)-1
            else:
                old=self.highlights[index]
                self.highlights[index]=core.Highlight(a,b,old.score,old.label)
        else:
            if index is None:
                raise ValueError("Select a clip first.")
            if action=="remove":
                self.highlights.pop(index)
                index=min(index,len(self.highlights)-1)
            else:
                target=index+(-1 if action=="up" else 1)
                if 0<=target<len(self.highlights):
                    self.highlights[index],self.highlights[target]=self.highlights[target],self.highlights[index]
                    index=target
        self.render_highlights()
        if index is not None and index>=0 and index<len(self.highlights):
            self.tree.selection_set(str(index))

    def choose_source(self):
        p = filedialog.askopenfilename(filetypes=[("Video","*.mp4 *.mkv *.mov *.avi *.webm")])
        if p:
            self.set_source(p)

    def set_source(self,p):
        if self.busy:
            raise RuntimeError("Wait for the current local job to finish.")
        self.source=core.media_path(p)
        self.source_label.set(str(self.source))
        self.highlights=[]
        self.render_highlights()
        self.tabs.select(3)

    def get_source(self):
        if not self.source:
            raise ValueError("Select a source video.")
        return self.source

    def processing_allowed(self):
        if self.recorder.proc is not None or self.monitor.running:
            raise RuntimeError("Stop desktop capture and live recognition before running expensive processing.")

    def analyze(self):
        self.processing_allowed()
        p=self.get_source()
        n,f,cp,a=int(self.count.get()),float(self.sample.get()),self.checkpoint.get(),self.arch.get()
        game=self.live_game.get()
        device,audio,hud,clf=self.live_device.get(),self.audio_evidence.get(),self.hud_config.get(),self.event_classifier.get()
        self.work(lambda:core.analyze(p,n,f,cp,a,device,progress=lambda msg:self.events.put(("progress",None,msg)),game=game,audio=audio,hud_config=hud,classifier=clf),self.analysis_done)

    def analysis_done(self,x):
        self.highlights=x
        self.render_highlights()
        self.status.set(f"{len(x)} candidate highlights | scores are heuristic, not calibrated")

    def render_highlights(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for i,h in enumerate(self.highlights):
            self.tree.insert("","end",iid=str(i),values=(h.start,h.end,h.score,h.label))

    def select_highlight(self,event=None):
        sel=self.tree.selection()
        if sel:
            h=self.highlights[int(sel[0])]
            self.start.set(str(h.start))
            self.end.set(str(h.end))

    def output_done(self,p):
        self.refresh_library()
        self.status.set("Exported: "+str(p))

    def export(self):
        self.processing_allowed()
        p=self.get_source()
        a,b,s,v=float(self.start.get()),float(self.end.get()),self.style.get(),self.vertical.get()
        self.work(lambda:core.export_clip(p,a,b,s,v),self.output_done)

    def export_montage(self):
        self.processing_allowed()
        p=self.get_source()
        clips=list(self.highlights)
        s,v=self.style.get(),self.vertical.get()
        self.work(lambda:core.montage(p,clips,s,v),self.output_done)

    def save_highlights(self):
        p=self.get_source()
        out=core.unique_output("highlights",".json")
        out.write_text(json.dumps({"source":str(p),"highlights":[core.asdict(h) for h in self.highlights]},indent=2),encoding="utf-8")
        self.status.set("Saved "+str(out))

    def anime(self):
        p=self.page("Anime studio","Submit a trusted local ComfyUI video-to-video workflow. Model weights and API workflow are installed separately.")
        self.anime_video=self.field(p,"Video (blank = editor)","","file")
        self.workflow=self.field(p,"API workflow JSON","","file")
        self.input_dir=self.field(p,"ComfyUI input folder","","dir")
        ttk.Label(p,text="Cinematic direction / prompt").pack(anchor="w")
        self.prompt=self.text(p,5)
        self.prompt.insert("1.0","Hand-drawn fantasy anime, consistent character design, cinematic framing, clean line art, coherent motion, remove HUD.")
        self.buttons(p,[("Submit local generation",self.generate),("Check job status",self.check_job)])
        self.gen_results=self.text(p,6)

    def generate(self):
        self.processing_allowed()
        p=self.anime_video.get() or self.get_source()
        w,d,s=self.workflow.get(),self.input_dir.get(),self.prompt.get("1.0","end").strip()
        if not messagebox.askyesno("Local generation","Run the selected trusted ComfyUI graph? It must contain only local nodes."):
            return
        self.work(lambda:core.submit_anime(p,w,d,s),self.gen_submitted)

    def gen_submitted(self,x):
        self.job_id=x
        self.write(self.gen_results,"Queued local job: "+x+"\nUse Check job status. Outputs are saved by your workflow.")

    def check_job(self):
        job=self.job_id
        self.work(lambda:core.anime_status(job),lambda x:self.write(self.gen_results,json.dumps(x,indent=2) if x else "Queued/running, or history unavailable."))

    def companion(self):
        p=self.page("Game companion","Ask a locally installed Ollama model for strategy, editing instructions or storyboard ideas.")
        self.ollama=self.field(p,"Ollama model name","")
        self.question=self.field(p,"Question","")
        self.answer=self.text(p)
        self.buttons(p,[("Ask local assistant",self.ask),("Ask about selected clip frame",self.ask_vision)])

    def ask(self):
        self.processing_allowed()
        m,q=self.ollama.get(),self.question.get()
        self.work(lambda:core.ask_companion(m,q),lambda x:self.write(self.answer,x))

    def ask_vision(self):
        self.processing_allowed()
        m,q=self.ollama.get(),self.question.get()
        source=self.get_source()
        timestamp=float(self.start.get())
        if not messagebox.askyesno("Local vision","Send a single frame from the selected clip to your local Ollama vision model?"):
            return
        self.work(lambda:vision_companion.ask(m,q,source,timestamp),lambda x:self.write(self.answer,x))

    def obs_page(self):
        p=self.page("OBS capture","Control a locally configured OBS Studio WebSocket v5 server. Configure scenes, audio and replay duration inside OBS first.")
        r=ttk.Frame(p)
        r.pack(fill="x",pady=5)
        ttk.Label(r,text="OBS WebSocket password",width=25).pack(side="left")
        self.obs_password=tk.StringVar()
        ttk.Entry(r,textvariable=self.obs_password,show="*").pack(side="left",fill="x",expand=True)
        self.obs_result=self.text(p,8)
        self.buttons(p,[("Status",lambda:self.obs_action("status")),
                        ("Start recording",lambda:self.obs_action("start_record")),
                        ("Stop & import",lambda:self.obs_action("stop_record")),
                        ("Start replay buffer",lambda:self.obs_action("start_replay")),
                        ("Save & import replay",lambda:self.obs_action("save_replay")),
                        ("Stop replay buffer",lambda:self.obs_action("stop_replay"))])

    def obs_action(self,action):
        if self.recorder.proc is not None:
            raise RuntimeError("Stop the built-in capture before controlling OBS.")
        if self.monitor.running and action!="status":
            raise RuntimeError("Stop live AI before changing OBS recording or replay state.")
        if action in ("start_record","start_replay") and not messagebox.askyesno("OBS capture","Start capturing the configured OBS scene?"):
            return
        password=self.obs_password.get()
        def run():
            return obs_control.request(action,password)
        def done(result):
            if isinstance(result,Path):
                self.write(self.obs_result,str(result))
                if action == "stop_record":
                    self.completed_recording(result)
                else:
                    self.refresh_library()
                    self.set_source(result)
            else:
                self.write(self.obs_result,json.dumps(result,indent=2))
        self.work(run,done)

    def live_page(self):
        p=self.page("Live AI","Sample a configured OBS game source with local CLIP and save replay candidates automatically. Start the OBS replay buffer first.")
        self.live_game=tk.StringVar(value="League of Legends")
        ttk.Combobox(p,textvariable=self.live_game,values=list(profiles.PROFILES),state="readonly").pack(fill="x",pady=5)
        self.auto_game=tk.BooleanVar(value=False)
        self.adaptive_live=tk.BooleanVar(value=True)
        ttk.Checkbutton(p,text="Automatically identify foreground game from registry",variable=self.auto_game).pack(anchor="w")
        self.game_registry=self.field(p,"Game registry JSON","","file")
        ttk.Checkbutton(p,text="Adaptive sampling (OBS/CPU pressure)",variable=self.adaptive_live).pack(anchor="w")
        self.live_source=self.field(p,"OBS source (blank=current scene)","")
        self.live_device=self.field(p,"Device (cpu/cuda/ov:NPU)","cpu")
        self.hud_config=self.field(p,"Optional HUD JSON","","file")
        self.event_classifier=self.field(p,"Trained event head (NPZ)","","file")
        self.live_audio=self.field(p,"OBS audio input (optional)","")
        self.live_rate=self.field(p,"Samples per second","1")
        self.live_threshold=self.field(p,"Candidate threshold","0.66")
        self.live_post=self.field(p,"Post-roll seconds","3")
        self.live_cooldown=self.field(p,"Cooldown seconds","25")
        self.live_status=tk.StringVar(value="Stopped. Configure checkpoint in Clip master.")
        ttk.Label(p,textvariable=self.live_status,wraplength=850).pack(fill="x",pady=8)
        self.monitor=live.Monitor(lambda msg:self.events.put(("live",None,msg)))
        self.buttons(p,[("Start live AI",self.start_live),("Stop live AI",self.monitor.stop)])

    def start_live(self):
        if self.busy or self.recorder.proc is not None:
            raise RuntimeError("Stop active Studio jobs or built-in recording first.")
        if not messagebox.askyesno("Live recognition","Analyze the selected OBS source and automatically save replay clips locally?"):
            return
        registry=self.game_registry.get() if self.auto_game.get() else ""
        if self.auto_game.get() and not registry:
            raise ValueError("Select a game registry JSON for automatic mode.")
        self.monitor.start(self.obs_password.get(),self.live_source.get(),self.live_game.get(),
                           self.checkpoint.get(),self.arch.get(),self.live_device.get(),float(self.live_rate.get()),
                           float(self.live_threshold.get()),float(self.live_post.get()),float(self.live_cooldown.get()),self.hud_config.get(),self.event_classifier.get(),registry,self.adaptive_live.get(),self.live_audio.get() if not registry else "")

    def cinematic_page(self):
        p=self.page("Anime film","Generate complete short multi-shot anime films with a built-in local Wan VACE graph. Install models in ComfyUI first.")
        self.film_game=tk.StringVar(value="League of Legends")
        ttk.Combobox(p,textvariable=self.film_game,values=list(profiles.PROFILES),state="readonly").pack(fill="x",pady=5)
        self.film_input=self.field(p,"ComfyUI input directory","","dir")
        self.film_output=self.field(p,"ComfyUI output directory","","dir")
        self.film_unet=self.field(p,"VACE diffusion model","wan2.1_vace_1.3B_fp16.safetensors")
        self.film_encoder=self.field(p,"Text encoder","umt5_xxl_fp8_e4m3fn_scaled.safetensors")
        self.film_vae=self.field(p,"VAE","wan_2.1_vae.safetensors")
        self.film_style=self.field(p,"Art direction","Cinematic hand-drawn fantasy anime")
        self.film_reference=self.field(p,"Reference image (optional)","","file")
        self.film_lora=self.field(p,"Compatible LoRA (optional)","")
        self.film_strength=self.field(p,"LoRA strength","0.75")
        self.film_control=self.field(p,"Control (canny/source)","canny")
        self.film_director=self.field(p,"Ollama vision director","")
        self.film_count=self.field(p,"Maximum shots","3")
        self.film_status=tk.StringVar(value="Select a video and optionally analyze highlights in Clip master.")
        ttk.Label(p,textvariable=self.film_status,wraplength=850).pack(fill="x",pady=8)
        self.buttons(p,[("Generate film",self.start_film),("Process live replay queue",self.batch_films),("Resume job.json",self.resume_film)])

    def film_options(self):
        return {"reference":self.film_reference.get(),"lora":self.film_lora.get(),
                "strength":float(self.film_strength.get()),"control":self.film_control.get(),
                "director_model":self.film_director.get()}

    def batch_films(self):
        self.processing_allowed()
        inp,out,style=self.film_input.get(),self.film_output.get(),self.film_style.get()
        models=(self.film_unet.get(),self.film_encoder.get(),self.film_vae.get())
        options=self.film_options()
        if not messagebox.askyesno("Process replay queue","Process up to ten pending live replays into local anime films? Stop OBS capture and gameplay first."):
            return
        def process():
            return cinematic.batch_replays(inp,out,style,models,lambda msg:self.events.put(("progress",None,msg)),**options)
        def done(paths):
            self.refresh_library()
            self.film_status.set(f"Completed {len(paths)} pending replay films. See export folder.")
        self.work(process,done)

    def start_film(self):
        self.processing_allowed()
        source=self.get_source()
        game=self.film_game.get()
        # Prefer explicit saved live metadata when available.
        sidecar=source.with_suffix(".json")
        clips=list(self.highlights)
        cp,arch=self.checkpoint.get(),self.arch.get()
        device,audio=self.live_device.get(),self.audio_evidence.get()
        classifier=self.event_classifier.get()
        event=None
        if sidecar.is_file():
            try:
                meta=json.loads(sidecar.read_text(encoding="utf-8"))
                if meta.get("game") in profiles.PROFILES:
                    game=meta["game"]
                    if meta.get("detection") in ("zero-shot CLIP candidate","HUD template candidate","trained event candidate"):
                        event=meta.get("candidate_event")
            except (ValueError,OSError):
                pass
        inp,out,style=self.film_input.get(),self.film_output.get(),self.film_style.get()
        models=(self.film_unet.get(),self.film_encoder.get(),self.film_vae.get())
        count=int(self.film_count.get())
        options=self.film_options()
        if not messagebox.askyesno("Generate anime film","Run local video diffusion after closing or pausing gameplay and stopping OBS capture?"):
            return
        def process():
            hs=clips or core.analyze(source,count,1,cp,arch,device,progress=lambda msg:self.events.put(("progress",None,msg)),game=game,audio=audio,classifier=classifier)
            if event:
                hs=[core.Highlight(h.start,h.end,h.score,event) for h in hs]
            manifest=cinematic.new_job(source,game,hs,inp,out,style,*models,max_shots=count,**options)
            self.events.put(("progress",None,"Manifest: "+str(manifest)))
            return cinematic.execute(manifest,lambda msg:self.events.put(("progress",None,msg)))
        self.work(process,self.film_done)

    def resume_film(self):
        self.processing_allowed()
        p=filedialog.askopenfilename(filetypes=[("Job manifest","*.json")],initialdir=str(core.ROOT/"cinematics"))
        if p:
            self.work(lambda:cinematic.execute(p,lambda msg:self.events.put(("progress",None,msg))),self.film_done)

    def film_done(self,p):
        self.output_done(p)
        self.film_status.set("Completed: "+str(p))

    def close(self):
        if self.monitor.running:
            self.monitor.stop()
            messagebox.showinfo("Live AI stopping","Live recognition is stopping. Close again after it stops.")
            return

        if self.busy:
            messagebox.showinfo("Local job running","Allow the active job to complete before closing.")
            return
        if self.recorder.proc is not None:
            if not messagebox.askyesno("Recording active","Stop recording and close?"):
                return
            try:
                self.recorder.stop()
            except Exception as e:
                messagebox.showerror("Recording error",str(e))
        self.destroy()

if __name__ == "__main__":
    App().mainloop()
