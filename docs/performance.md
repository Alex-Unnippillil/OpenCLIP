# Check capture and export performance

## Capture while playing

Start with [OBS Replay](obs.md). Let OBS Studio capture the game, mix audio and encode the buffer. Game Clip Master subscribes to completed saves and output state through the local control connection. Its three-second statistics request carries no frames. The app can keep the library open and record metadata without encoding another video. Multiple saves open together from **Recent replays**.

Check render and output skips during the same repeatable scene in your game. Compare the in-game frame time with and without buffering. OBS counters measure its own pipeline. Use **Stop replay** before changing OBS encoder settings. Try an enabled hardware encoder, then lower resolution or FPS if skips persist.

For local scene detection without OBS, **Instant replay** can sample up to three times per second. It skips inference when the previous sample is still being processed. Marks made with **Ctrl+Alt+F8** work independently. Hotkey-only replay avoids model inference entirely. The app's fallback recorder writes temporary segments, so allow local disk space while it runs.

## Compare exports on this PC

Choose **System → Test export speed** with your target resolution and FPS. Run it outside a game, then repeat if results vary. Close GPU-heavy tasks when comparing hardware. The app creates a four-second synthetic H.264 clip with a tone entirely in a temporary folder. No screen, input device, model, network or library video is used.

- The first test repackages the original video and audio without encoding. Use **Clip library → More → Copy original to MP4** on a replay when all original audio and the entire original clip should be included.
- The next four tests try NVIDIA NVENC, Intel Quick Sync, AMD AMF and CPU encoding individually. Each tests the requested resolution with FFmpeg first. An unavailable encoder cannot silently take credit for a software result.
- Times include the editor's export and file checks, excluding source creation and the initial encoder capability test. The final verification checks frame count, audio presence and dimensions. Results show wall time, effective frames per second and file size. The selected encoder in your edit stays unchanged.
- Use **Editor → MP4 settings** to choose a device. Copy speed cannot predict the cost of a trimmed or graded export. The timed sample is short, and a multi-cut edit with tracking, titles or music can perform differently. This test measures throughput and does not score picture quality.

## Prototype validation

The development smoke test used OBS Studio 30.2.3 with the WebSocket 5.5.2 plugin on a Linux virtual display. A synthetic moving 640 × 360 scene with audio was recorded through OBS x264. With a one-second keyframe interval and six-second target, the second save was 5.966 s. The editor opened it by reference, trimmed 0.3–1.8 s, rendered 45 frames at 30 fps in portrait orientation with sound, and verified the input file hash. The setup used no game, live microphone or GPU.

A separate six-second 1920 × 1080, 60 fps test used FFmpeg testsrc2 and two AAC tones. The median of three local CPU runs was 1.92 s for the prior two-stage H.264 export and 1.64 s for the single-pass version. Copying the complete replay to MP4 took 0.37 s and retained both audio tracks. The regular export uses the default audio mix. These timings are examples from the Linux development host. They do not predict Windows, GPU or in-game results.

### Longer sessions and local editing

A separate accelerated **Instant replay** check fed 108,000 synthetic 160 × 90 frames at a 30 fps media clock into the software encoder. The timeline covered one hour. With 21 seconds before a mark and 9 seconds after, marks at 55, 60, 1542, 2231 and 3589 seconds produced four playable clips of 35, 30, 30 and 30 seconds. The two overlapping marks shared a clip. All five events were retained. After the session closed, all four library entries matched their edit lists and no temporary ring directories remained. This checks retention and cleanup. Use the in-game comparison above to measure live overhead.

**AI reel** bounds the number of seeks to twelve, with up to six seconds per window sampled at three fps. The decoder may also read from an earlier keyframe to satisfy an accurate seek. Thumbnail previews reuse the sampled frames. Increasing the source length can reduce event coverage. Existing markers in the sampled regions guide the search.

In an offline test with two Qwen2.5 Instruct Q4_K_M models on CPU, the 0.5B model sometimes chose a different scene when captions were included, while the 1.5B model chose the requested night flight. Exact phrase matches now take priority over model scores. The [optional local check](editor.md#verify-the-local-editing-chain) reports both the raw model choice and the first scene of the assembled reel. These synthetic examples test integration. Review suggestions before sharing gameplay.
