import unittest
import tempfile
from pathlib import Path
import numpy as np
import event_head as e

class HeadTests(unittest.TestCase):
    def test_learning(self):
        x=np.array([[1,0],[.9,.1],[-1,0],[-.9,.1]])
        y=np.array([0,0,1,1])
        w,b=e.fit(x,y,2)
        pred=np.argmax(e.normalized(x)@w+b,axis=1)
        self.assertEqual(e.metrics(y,pred,["background","event"])["macro_f1"],1)
    def test_split_leakage(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"dataset.csv"
            p.write_text("video,seconds,session,label,split\na.mp4,0,one,background,train\na.mp4,1,one,event,train\na.mp4,2,two,background,test\nb.mp4,3,two,event,test\n")
            with self.assertRaisesRegex(ValueError,"leakage"):
                e.load_rows(p)
            p.write_text("video,seconds,session,label,split\na.mp4,0,one,background,train\na.mp4,1,one,event,train\nb.mp4,2,two,background,test\nb.mp4,3,two,event,test\n")
            rows,labels=e.load_rows(p)
            self.assertEqual(len(rows),4)
            self.assertEqual(labels,["background","event"])
    def test_probabilities(self):
        p=e.probabilities([1000,999])
        self.assertAlmostEqual(float(p.sum()),1)
        self.assertGreater(p[0],p[1])
