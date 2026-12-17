import unittest
import tempfile
import json
from pathlib import Path
import numpy as np
import cv2
import evidence
import ov_backend

class EvidenceTests(unittest.TestCase):
    def test_vision_rank(self):
        score,label=ov_backend.rank([1,0],[[1,0],[0,1],[-1,0]],["event","ordinary","menu"])
        self.assertEqual(label,"event")
        self.assertGreater(score,.99)
    def test_preprocess(self):
        a=ov_backend.preprocess(np.zeros((20,30,3),dtype=np.uint8),16,[.5]*3,[.5]*3)
        self.assertEqual(a.shape,(1,3,16,16))
        self.assertTrue(np.allclose(a,-1))
    def test_hud(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            template=np.random.default_rng(7).integers(0,256,(20,20),dtype=np.uint8)
            cv2.imwrite(str(p/"target.png"),template)
            config=p/"hud.json"
            config.write_text(json.dumps({"game":"Generic","templates":[{"region":[0,0,.5,.5],
                "label":"victory","image":"target.png","threshold":.95}]}))
            detector=evidence.HUD(config,"Generic")
            frame=np.zeros((40,40,3),np.uint8)
            frame[:20,:20]=cv2.cvtColor(template,cv2.COLOR_GRAY2BGR)
            self.assertEqual(detector.score(frame)[1],"victory")
            self.assertIsNone(detector.score(np.zeros_like(frame)))
            with self.assertRaises(ValueError):
                evidence.HUD(config,"League of Legends")
    def test_audio_novelty(self):
        s=np.concatenate([np.zeros(4000*5,dtype=np.int16),np.full(4000,16000,dtype=np.int16)])
        scores=evidence.rms_novelty(s)
        self.assertEqual(len(scores),6)
        self.assertEqual(scores[0],0)
        self.assertEqual(scores[-1],1)
