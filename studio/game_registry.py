"""Read-only foreground game identification and explicit local model profiles.

Names are candidate aliases, not a guarantee that any particular game version
uses them. Unknown or ambiguous executables are never guessed in automatic mode.
"""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import json
import math
import os
import profiles

ALIASES={
    "League of Legends": ("League of Legends.exe",),
    "Path of Exile 2": ("PathOfExileSteam.exe","PathOfExile.exe","PathOfExile_x64.exe","PathOfExile_x64Steam.exe"),
    "Kingdom Come: Deliverance II": ("KingdomCome.exe",),
    "Counter-Strike 2": ("cs2.exe",),
    "Fortnite": ("FortniteClient-Win64-Shipping.exe",),
}

def exe_name(value):
    return PureWindowsPath(str(value)).name.casefold()

def foreground_executable():
    if os.name!="nt":
        return None
    import ctypes
    from ctypes import wintypes
    import psutil
    user=ctypes.WinDLL("user32",use_last_error=True)
    user.GetForegroundWindow.restype=wintypes.HWND
    user.GetWindowThreadProcessId.argtypes=(wintypes.HWND,ctypes.POINTER(wintypes.DWORD))
    user.GetWindowThreadProcessId.restype=wintypes.DWORD
    window=user.GetForegroundWindow()
    if not window:
        return None
    pid=wintypes.DWORD()
    if not user.GetWindowThreadProcessId(window,ctypes.byref(pid)) or not pid.value:
        return None
    try:
        return psutil.Process(pid.value).name()
    except (psutil.Error,OSError):
        return None

@dataclass(frozen=True)
class GameConfig:
    game:str
    executables:tuple
    source:str
    checkpoint:str
    architecture:str="ViT-B-32"
    device:str="cpu"
    hud:str=""
    classifier:str=""
    program_scene:str=""
    audio_input:str=""
    settle_seconds:float=30.

def load(path):
    path=Path(path).resolve()
    raw=json.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema")!=1 or not isinstance(raw.get("games"),list) or not 1<=len(raw["games"])<=30:
        raise ValueError("Registry requires schema 1 and 1–30 game entries.")
    entries={}
    names=set()
    for item in raw["games"]:
        game=item["game"]
        profiles.profile(game)
        if game in entries:
            raise ValueError("Duplicate game profile: "+game)
        exes=item.get("executables",ALIASES.get(game,()))
        if not isinstance(exes,(tuple,list)) or not exes or len(exes)>20 or any(not isinstance(x,str) or not x.lower().endswith(".exe") or exe_name(x)!=x.casefold() for x in exes):
            raise ValueError("Provide exact executable basenames.")
        keys=tuple(exe_name(x) for x in exes)
        if len(set(keys))!=len(keys) or names.intersection(keys):
            raise ValueError("Ambiguous executable aliases.")
        names.update(keys)
        source=item.get("source","").strip()
        if not source:
            raise ValueError("Automatic mode requires an explicit OBS capture source per game.")
        scene=item.get("program_scene","").strip()
        if not scene:
            raise ValueError("Automatic mode requires an expected OBS program_scene.")
        settle=float(item.get("settle_seconds",30))
        if not math.isfinite(settle) or not 0<=settle<=300:
            raise ValueError("settle_seconds must be 0–300.")
        device=item.get("device","cpu")
        if device not in ("cpu","cuda","auto","ov:NPU","ov:CPU","ov:GPU"):
            raise ValueError("Unsupported inference device.")
        def local(key,required=False, *, item=item, game=game):
            value=item.get(key,"")
            if not value:
                if required:
                    raise ValueError("Missing "+key+" for "+game)
                return ""
            result=(path.parent/value).resolve()
            if not result.is_file():
                raise ValueError("Missing local file: "+str(result))
            return str(result)
        checkpoint=local("checkpoint",True)
        if Path(checkpoint).suffix.lower()!=(".json" if device.startswith("ov:") else ".safetensors"):
            raise ValueError("Checkpoint does not match selected backend.")
        entries[game]=GameConfig(game,keys,source,checkpoint,item.get("architecture","ViT-B-32"),
             device,local("hud"),local("classifier"),scene,item.get("audio_input","").strip(),settle)
    return entries

def resolve(executable,entries):
    if not executable:
        return None
    key=exe_name(executable)
    matches=[entry for entry in entries.values() if key in entry.executables]
    return matches[0] if len(matches)==1 else None

class StableGame:
    """Suspend immediately on focus loss/change; require repeated observations to load."""
    def __init__(self,confirm=2):
        if confirm<1:
            raise ValueError("Confirmation must be positive.")
        self.confirm=confirm
        self.candidate=None
        self.hits=0
    def update(self,entry):
        if entry is None:
            self.candidate=None
            self.hits=0
            return None
        if entry!=self.candidate:
            self.candidate=entry
            self.hits=1
        else:
            self.hits=min(self.confirm,self.hits+1)
        return entry if self.hits>=self.confirm else None
