import tempfile
import unittest
from pathlib import Path
import core
import live
import profiles
import cinematic

class AdvancedTests(unittest.TestCase):
    def test_streak_and_cooldown(self):
        t=live.Trigger(threshold=.7,streak=2,cooldown=10)
        self.assertFalse(t.update(0,.8,"A"))
        self.assertFalse(t.update(1,.8,"B"))
        self.assertTrue(t.update(2,.8,"B"))
        self.assertFalse(t.update(3,.9,"B"))
        self.assertFalse(t.update(4,.9,"B"))
        self.assertFalse(t.update(5,.2,"B"))
        self.assertFalse(t.update(12,.9,"A"))
        self.assertTrue(t.update(13,.9,"A"))
    def test_game_profiles(self):
        for p in profiles.PROFILES:
            self.assertGreaterEqual(len(profiles.labels(p)),3)
            self.assertIn(p,profiles.direction(p,"event","style"))
    def test_shot_plan(self):
        shots=cinematic.plan(20,[core.Highlight(0,8,.5,"A"),core.Highlight(10,20,.9,"B")],1)
        self.assertEqual(shots[0]["event"],"B")
        self.assertLessEqual(shots[0]["end"]-shots[0]["start"],3)
        self.assertEqual(cinematic.plan(1,[])[0]["end"],1)
    def test_graph(self):
        g=cinematic.graph("input.mp4","anime",42,"unet","encoder","vae")
        self.assertEqual(g["4"]["inputs"]["file"],"input.mp4")
        self.assertEqual(g["9"]["inputs"]["control_video"],["6",0])
        self.assertEqual(g["9"]["inputs"]["length"],49)
        self.assertEqual(g["15"]["class_type"],"SaveVideo")
        self.assertEqual(g["15"]["inputs"]["format.codec"],"h264")
        with self.assertRaises(ValueError):
            cinematic.graph("x","p",1,"u","e","v",frames=50)
    def test_output_containment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"outputs"
            root.mkdir()
            (root/"ok.mp4").touch()
            (root.parent/"escape.mp4").touch()
            h={"outputs":{"1":{"videos":[{"filename":"ok.mp4","type":"output"},
                {"filename":"../escape.mp4","type":"output"},
                {"filename":"ok.mp4","type":"temp"}]}}}
            self.assertEqual(cinematic.output_candidates(h,root),[root/"ok.mp4"])

if __name__=="__main__":
    unittest.main()
