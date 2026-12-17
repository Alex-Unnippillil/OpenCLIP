"""Opt-in OBS Studio WebSocket v5 integration; loopback only."""
import time
from pathlib import Path
import core

def request(action,password):
    import obsws_python as obs
    with obs.ReqClient(host="127.0.0.1",port=4455,password=password,timeout=5) as client:
        def raw(name):
            return client.send(name,raw=True) or {}
        if action=="status":
            return {"recording":raw("GetRecordStatus"),"replay":raw("GetReplayBufferStatus"),"stats":raw("GetStats")}
        if action=="start_record":
            client.send("StartRecord")
        elif action=="stop_record":
            path=raw("StopRecord").get("outputPath")
            if not path:
                raise RuntimeError("OBS did not return an output file.")
            return core.import_video(path)
        elif action=="start_replay":
            client.send("StartReplayBuffer")
        elif action=="stop_replay":
            client.send("StopReplayBuffer")
        elif action=="save_replay":
            try:
                old=raw("GetLastReplayBufferReplay").get("savedReplayPath")
            except Exception:
                old=None
            client.send("SaveReplayBuffer")
            for _ in range(30):
                time.sleep(.5)
                try:
                    path=raw("GetLastReplayBufferReplay").get("savedReplayPath")
                except Exception:
                    continue
                if path and path!=old and Path(path).is_file():
                    first=Path(path).stat().st_size
                    time.sleep(.5)
                    if first>0 and Path(path).stat().st_size==first:
                        return core.import_video(path)
            raise RuntimeError("Replay save not confirmed. Import the completed file manually.")
        else:
            raise ValueError("Unsupported OBS action.")
        return {"action":action,"status":"accepted by OBS"}
