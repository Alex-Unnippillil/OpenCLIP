"""Real FFmpeg smoke test with generated synthetic media; no external data."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import core
import cinematic

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class MediaTests(unittest.TestCase):
    def test_prepare_and_assemble(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            source=folder/"source.mp4"
            core.run([core.tool("ffmpeg"),"-hide_banner","-loglevel","error","-f","lavfi","-i",
                "testsrc2=size=320x240:rate=16","-f","lavfi","-i","sine=frequency=440:sample_rate=48000",
                "-t","2","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(source)],120)
            target=folder/"control.mp4"
            shot={"start":0,"end":1.5}
            cinematic.prepare(source,shot,target,49)
            self.assertAlmostEqual(core.duration(target),49/16,delta=.15)
            with patch.object(core,"unique_output",return_value=folder/"final.mp4"):
                out=cinematic.assemble([target,target],folder,source,[shot,shot])
            self.assertTrue(out.is_file())
            self.assertAlmostEqual(core.duration(out),2*49/16,delta=.3)
            audio=core.run([core.tool("ffprobe"),"-v","error","-select_streams","a:0","-show_entries",
                "stream=codec_name","-of","csv=p=0",str(out)],20)
            self.assertIn("aac",audio)
