import tempfile
import unittest
import json
from unittest.mock import patch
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
    def test_reference_lora_and_schema(self):
        g=cinematic.graph("input.mp4","anime",42,"unet","encoder","vae",
                          reference="reference.png",lora="style.safetensors",control="source")
        self.assertEqual(g["9"]["inputs"]["reference_image"],["16",0])
        self.assertEqual(g["9"]["inputs"]["control_video"],["5",0])
        self.assertEqual(g["10"]["inputs"]["model"],["17",0])
        self.assertNotIn("6",g)
        catalog={node["class_type"]:{} for node in g.values()}
        catalog["SaveVideo"]={"input":{"required":{"codec":["COMBO"]}}}
        catalog["CreateVideo"]={"input":{"required":{"images":["IMAGE"],"fps":["FLOAT"]}}}
        cinematic.validate_graph(g,catalog)
        self.assertEqual(g["15"]["inputs"]["codec"],"h264")
        self.assertNotIn("codec",g["14"]["inputs"])
        catalog["UNETLoader"]={"input":{"required":{"unet_name":[["different"]]}}}
        with self.assertRaises(RuntimeError):
            cinematic.validate_graph(g,catalog)

    def test_output_containment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"outputs"
            root.mkdir()
            (root/"ok.mp4").touch()
            (root.parent/"escape.mp4").touch()
            h={"outputs":{"1":{"videos":[{"filename":"ok.mp4","type":"output"},
                {"filename":"../escape.mp4","type":"output"},
                {"filename":"ok.mp4","type":"temp"}]}}}
            self.assertEqual(cinematic.output_candidates(h,root),[(root/"ok.mp4").resolve()])

    def test_end_to_end_mocked_generation_and_resume(self):
        # Simulate ComfyUI and FFmpeg boundaries; actual GPU is not required.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            inp,out=root/"input",root/"output"
            inp.mkdir()
            out.mkdir()
            source=root/"game.mp4"
            source.write_bytes(b"source")
            generated=out/"generated.mp4"
            generated.write_bytes(b"generated")
            final=root/"final.mp4"
            final.write_bytes(b"film")
            history={"status":{"completed":True,"status_str":"success"},
                     "outputs":{"15":{"images":[{"filename":generated.name,"type":"output"}]}}}
            catalog={node["class_type"]:{} for node in cinematic.graph("x","p",1,"u","e","v").values()}
            def api(port,endpoint,payload=None,timeout=30):
                self.assertEqual(port,8188)
                if endpoint=="/object_info":
                    return catalog
                if endpoint=="/prompt":
                    self.assertIn("League of Legends",payload["prompt"]["7"]["inputs"]["text"])
                    return {"prompt_id":"abc123"}
                raise AssertionError(endpoint)
            with patch.object(core,"ROOT",root/"app"),patch.object(core,"init"),patch.object(core,"duration",return_value=4),patch.object(core,"local_json",side_effect=api) as calls,patch.object(core,"anime_status",return_value=history),patch.object(cinematic,"prepare"),patch.object(cinematic,"assemble",return_value=final):
                manifest=cinematic.new_job(source,"League of Legends",[core.Highlight(0,4,.8,"victory")],str(inp),str(out),"anime","u","e","v")
                self.assertEqual(cinematic.execute(manifest),final)
                data=json.loads(manifest.read_text())
                self.assertEqual(data["shots"][0]["state"],"complete")
                self.assertEqual(data["state"],"complete")
                self.assertEqual(cinematic.execute(manifest),final)
                self.assertEqual(sum(call.args[1]=="/prompt" for call in calls.call_args_list),1)

if __name__=="__main__":
    unittest.main()
