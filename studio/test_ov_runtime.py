"""Exercise actual OpenVINO CPU runtime without downloading external models."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np

@unittest.skipUnless(importlib.util.find_spec("openvino"),"Optional OpenVINO runtime not installed")
class RuntimeTests(unittest.TestCase):
    def test_static_ir_bundle(self):
        import openvino as ov
        from openvino import opset13 as ops
        from ov_backend import OVScorer
        # A tiny static synthetic embedding graph; verifies loading and execution,
        # not CLIP accuracy, conversion, or compatibility with the Intel NPU.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            x=ops.parameter([1,3,8,8],np.float32,name="pixels")
            y=ops.reduce_mean(x,ops.constant(np.array([2,3],dtype=np.int64)),False)
            model=ov.Model([y],[x],"synthetic_vision")
            ov.save_model(model,root/"vision.xml")
            labels=["red event","ordinary","menu"]
            np.save(root/"text.npy",np.eye(3,dtype=np.float32),allow_pickle=False)
            (root/"manifest.json").write_text(json.dumps({"schema":1,"labels":labels,
                "size":8,"mean":[0,0,0],"std":[1,1,1]}))
            scorer=OVScorer(root/"manifest.json","CPU",labels)
            rgb=np.zeros((8,8,3),np.uint8)
            rgb[:,:,0]=255
            score,label=scorer.score(rgb)
            self.assertEqual(label,"red event")
            self.assertGreater(score,.99)
            self.assertTrue(np.allclose(scorer.embedding(rgb),[1,0,0]))
