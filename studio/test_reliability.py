"""Local Studio tests. No capture, games, downloads or model calls."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cinematic
import core


class StudioReliability(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = root = Path(directory.name).resolve()
        paths = patch.multiple(
            core,
            ROOT=root,
            MEDIA=root / "media",
            OUTPUT=root / "exports",
            CONFIG=root / "settings.json",
        )
        paths.start()
        self.addCleanup(paths.stop)
        core.init()

    def test_settings_recovery_retains_original_for_repair(self):
        for contents in ("{", "null", '{"games": null}', '{"games": [23]}'):
            core.CONFIG.write_text(contents, encoding="utf-8")
            with self.assertRaises(ValueError):
                core.load_settings()
            self.assertEqual(core.CONFIG.read_text(encoding="utf-8"), contents)
        core.save_settings({"games": ["local.exe"]})
        self.assertEqual(core.load_settings(), {"games": ["local.exe"]})

    def test_invalid_intervals_are_rejected_before_encoding(self):
        for start in (3, 3.01):
            with self.assertRaises(ValueError):
                core.bounds(start, 3.04, 3)
        self.assertEqual(core.bounds(2.5, 3.04, 3), (2.5, 3))
        self.assertEqual(core.rank_windows([(0, 0.8, "a")], 1, after=0.0001), [])
        with self.assertRaises(ValueError):
            core.rank_windows([], float("inf"))
        source = self.root / "game.mp4"
        source.touch()
        with (
            patch.object(core, "duration", return_value=3) as probe,
            patch.object(core, "_encode_clip") as encode,
        ):
            with self.assertRaises(ValueError):
                core.montage(
                    source,
                    [core.Highlight(0, 1, 1, "ok"), core.Highlight(3, 4, 1, "bad")],
                )
            probe.assert_called_once_with(source)
            encode.assert_not_called()

    def test_bad_sidecars_do_not_break_replay_queue(self):
        meta = dict(
            detection="zero-shot CLIP candidate",
            game="Generic",
            candidate_event="Goal",
            source="unrelated.mp4",
            score=0.7,
            postroll_seconds=3,
        )
        for i, change in enumerate(
            [
                {},
                {"postroll_seconds": -1},
                {"score": float("nan")},
                {"score": True},
                {"game": []},
                {"postroll_seconds": "30"},
            ]
        ):
            path = core.MEDIA / f"{i}.mp4"
            path.touch()
            path.with_suffix(".json").write_text(
                json.dumps(meta | change), encoding="utf-8"
            )
        self.assertEqual(cinematic.replay_jobs(), [(core.MEDIA / "0.mp4", meta)])

    def test_failed_encoding_leaves_no_partial_file(self):
        out = core.OUTPUT / "keep.mp4"

        def fail(args, timeout):
            Path(args[-1]).write_bytes(b"partial")
            raise RuntimeError("Interrupted")

        with patch.object(core, "run", fail):
            with self.assertRaises(RuntimeError):
                core._write_video(["ffmpeg"], out)
            self.assertFalse(list(core.OUTPUT.iterdir()))
            out.write_bytes(b"keep me")
            with self.assertRaises(FileExistsError):
                core._write_video(["ffmpeg"], out)
            self.assertEqual(out.read_bytes(), b"keep me")

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
    )
    def test_empty_stream_does_not_publish_a_header_only_file(self):
        source = self.root / "short.mp4"
        core.run(
            [
                core.tool("ffmpeg"),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=10:duration=3",
                "-c:v",
                "libx264",
                str(source),
            ]
        )
        out = core.OUTPUT / "empty.mp4"
        with self.assertRaisesRegex(ValueError, "Move In earlier"):
            core.export_clip(source, 2.92, 3, out=out)
        self.assertFalse(out.exists())

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required"
    )
    def test_montage_probes_once_and_removes_metadata(self):
        source = self.root / "game clip.mp4"
        core.run(
            [
                core.tool("ffmpeg"),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=24:duration=2",
                "-metadata",
                "title=private",
                "-metadata:s:v:0",
                "handler_name=private",
                "-c:v",
                "libx264",
                str(source),
            ]
        )
        before = source.read_bytes()
        with patch.object(core, "duration", wraps=core.duration) as probe:
            result = core.montage(
                source, [core.Highlight(1, 2, 1, "a"), core.Highlight(0, 1, 1, "b")]
            )
            probe.assert_called_once_with(source)
        self.assertAlmostEqual(core.duration(result), 2, delta=0.08)
        details = core.run(
            [
                core.tool("ffprobe"),
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                str(result),
            ]
        )
        self.assertNotIn("private", details)
        self.assertEqual(source.read_bytes(), before)
