import json
import tempfile
import unittest
from pathlib import Path
from game_registry import GameConfig,StableGame,load,resolve
from scheduler import Scheduler,loss

class GameTests(unittest.TestCase):
    def test_stable_switch_and_focus_loss(self):
        a=GameConfig("Generic",("game.exe",),"OBS game","model")
        b=GameConfig("Counter-Strike 2",("cs2.exe",),"CS","other")
        entries={"a":a,"b":b}
        self.assertEqual(resolve(r"C:\Games\GAME.EXE",entries),a)
        self.assertIsNone(resolve("unknown.exe",entries))
        s=StableGame()
        self.assertIsNone(s.update(a))
        self.assertEqual(s.update(a),a)
        self.assertIsNone(s.update(None))
        self.assertIsNone(s.update(a))
        self.assertIsNone(s.update(b))
        self.assertEqual(s.update(b),b)
    def test_registry_local_files_and_alias_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"weights.safetensors").touch()
            path=p/"games.json"
            a={"game":"Generic","executables":["game.exe"],"source":"Game capture","program_scene":"Gameplay","checkpoint":"weights.safetensors"}
            path.write_text(json.dumps({"schema":1,"games":[a]}))
            entry=load(path)["Generic"]
            self.assertEqual(Path(entry.checkpoint),(p/"weights.safetensors").resolve())
            self.assertEqual(entry.source,"Game capture")
            b=dict(a,game="Fortnite")
            path.write_text(json.dumps({"schema":1,"games":[a,b]}))
            with self.assertRaisesRegex(ValueError,"Ambiguous"):
                load(path)
            path.write_text(json.dumps({"schema":1,"games":[dict(a,source="")]}))
            with self.assertRaises(ValueError):
                load(path)
    def test_scheduler_backoff_recovery(self):
        s=Scheduler(2)
        baseline={"activeFps":60,"averageFrameRenderTime":5,"renderSkippedFrames":0,"renderTotalFrames":100}
        self.assertEqual(s.update(baseline,30,.1).rate,2)
        busy=dict(baseline,renderSkippedFrames=5,renderTotalFrames=200)
        d=s.update(busy,30,.1)
        self.assertAlmostEqual(d.render_loss,.05)
        self.assertLess(d.rate,2)
        self.assertIn("skipped",d.reason)
        before=d.rate
        for i in range(3):
            d=s.update(dict(busy,renderTotalFrames=300+i*100),30,.1)
        self.assertGreater(d.rate,before)
        for _ in range(30):
            d=s.update(busy,99,2)
        self.assertAlmostEqual(d.rate,.2)
        self.assertEqual(loss(busy,baseline,"render"),0)
    def test_missing_stats_backoff(self):
        s=Scheduler(1)
        self.assertLess(s.update({},25,.05).rate,1)


class AudioTests(unittest.TestCase):
    def test_named_meter_and_fusion(self):
        from audio_live import level_for, fuse
        self.assertEqual(level_for([{"inputName":"Game","inputLevelsMul":[[.2,.7,.9],[.3,.5,.8]]}],"Game"),.3)
        self.assertIsNone(level_for([{"inputName":"Mic","inputLevelsMul":[[.9,.9,.9]]}],"Game"))
        self.assertEqual(fuse(.3,1,.66),.3)
        self.assertAlmostEqual(fuse(.64,1,.66),.69)
        self.assertEqual(fuse(.8,None,.66),.8)
    def test_meter_freshness_and_selection(self):
        from audio_live import Meter
        m=Meter()
        m.select("Game")
        m.history.extend([(float(i)/10,.02) for i in range(30)])
        m.history.append((4.,.2))
        self.assertEqual(m.novelty(4.),1)
        self.assertIsNone(m.novelty(6.))
        m.select("Other")
        self.assertIsNone(m.novelty(4.))
