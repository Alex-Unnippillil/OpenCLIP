import json
import subprocess

import numpy as np
import pytest

from game_clip_master.editor import save, validate
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline
from game_clip_master.media import FFMPEG, probe, run


def loudness(path, hz, start=0.3):
    pcm = subprocess.check_output(
        [
            *FFMPEG,
            "-ss",
            str(start),
            "-i",
            str(path),
            "-t",
            "0.4",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ]
    )
    samples = np.frombuffer(pcm, "<f4")
    return abs(np.mean(samples * np.exp(2j * np.pi * hz * np.arange(len(samples)) / 48000)))


def stems(tmp):
    source = tmp / "obs.mkv"
    run(
        [
            *FFMPEG,
            "-f",
            "lavfi",
            "-i",
            "color=red:size=128x72:r=20:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=f=400:d=2",
            "-f",
            "lavfi",
            "-i",
            "sine=f=900:d=2",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-c:a",
            "pcm_s16le",
            str(source),
        ]
    )
    for hz, length in [(600, 0.55), (1200, 2)]:
        run([*FFMPEG, "-f", "lavfi", "-i", f"sine=f={hz}:d={length}", str(tmp / f"{hz}.wav")])
    return dict(
        project="stream",
        aspect_ratio="16:9",
        output_fps=20,
        title="Round",
        clips=[
            dict(
                source=source.name, start=0, end=1, captions=[dict(start=0.2, end=0.7, text="go")]
            ),
            dict(source=source.name, start=1, end=2),
        ],
        mix=dict(
            game=dict(stream=0, volume=80),
            mic=dict(stream=1, volume=70),
            music=dict(source="600.wav", volume=35),
            voice=dict(source="1200.wav", delay_ms=1000, volume=90),
        ),
    )


def test_multitrack_levels_loop_delay_isolation_and_duck(tmp_path):
    plan = stems(tmp_path)

    def export(name, data):
        path = tmp_path / f"{name}.json"
        save(path, data)
        output = tmp_path / f"{name}.mp4"
        render(path, output, 72)
        return output

    mp4 = export("original", plan)
    assert Timeline(tmp_path / "original.json").plan["mix"]["music"]["source"] == str(
        tmp_path / "600.wav"
    )
    info = json.loads(
        run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4)])
    )
    assert [s["codec_type"] for s in info["streams"]] == ["video", "audio", "subtitle"]
    assert info["format"]["tags"]["title"] == "Round"
    assert float(info["streams"][1]["duration"]) == pytest.approx(2, abs=0.04)
    for hz in (400, 600, 900):
        assert loudness(mp4, hz) > 0.004
        assert loudness(mp4, hz, 1.3) > 0.004
    assert loudness(mp4, 1200) < 0.001 and loudness(mp4, 1200, 1.3) > 0.02
    mix = plan["mix"]
    ducked = export("ducked", plan | dict(mix=mix | dict(duck=True)))
    assert loudness(ducked, 400) < loudness(mp4, 400) * 0.65
    isolated = export(
        "mic", plan | dict(mix=dict(game=dict(stream=0, volume=0), mic=mix["mic"], isolate=True))
    )
    assert loudness(isolated, 400) < 0.001 and loudness(isolated, 900) > 0.003
    silent = export("mute", plan | dict(mix=dict(game=dict(stream=0, volume=0))))
    assert not probe(silent).audio
    with pytest.raises(ValueError, match="no mic"):
        export("bad", plan | dict(mix=mix | dict(mic=dict(stream=4, volume=100))))
    for invalid in (
        dict(music=dict(source="http://a/music.mp3", volume=50)),
        dict(voice=dict(source="a.mp3", volume=-1)),
        dict(game=dict(stream=1, volume=40)),
    ):
        with pytest.raises(ValueError):
            validate(plan | dict(mix=mix | invalid))


def test_add_music_to_silent_video(tmp_path, sample):
    plan = stems(tmp_path)
    plan["clips"] = [dict(source=str(sample(audio=False)), start=0, end=2)]
    del plan["mix"]["mic"], plan["mix"]["voice"]
    plan["mix"]["loop"] = False
    path = tmp_path / "edit.json"
    save(path, plan)
    mp4 = tmp_path / "final.mp4"
    render(path, mp4, 72)
    assert loudness(mp4, 600, 0.1) > 0.003 and loudness(mp4, 600, 1.1) < 0.001


def test_editor_preview_and_reopen(tmp_path, monkeypatch):
    import os

    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.controls import Controls
    from game_clip_master.ui.audio import Mixer, listen
    from game_clip_master.ui.main import Window

    path = tmp_path / "edit.json"
    save(path, stems(tmp_path))
    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    editor = window.library

    def choose(d):
        d.show()
        assert d.tracks["mic"].currentData() == 1
        d.faders["game"].setValue(25)
        assert d.levels["game"].value() == 25
        d.isolate.setChecked(True)
        d.delays["voice"].setValue(0.6)
        d.duck.setChecked(True)
        d.apply()
        return d.result()

    monkeypatch.setattr(Mixer, "exec", choose)
    try:
        window.show()
        assert editor.load(path)
        editor.audio()
        editor.flush_draft()
        saved = Timeline(editor.draft).plan
        assert saved["mix"]["game"]["volume"] == 25 and saved["mix"]["voice"]["delay_ms"] == 600
        payload = listen(saved, Controls())
        assert payload[4:8] == b"ftyp"
        assert editor.load(editor.draft)
        assert editor.timeline.plan["mix"] == saved["mix"]
    finally:
        window.close()
        app.processEvents()
