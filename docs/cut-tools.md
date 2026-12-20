# Cut tools

Import a video or load an edit, then select **Cut tools** above the cut list in the Editor. Each tool works on the current cuts. To scan an entire recording, start from an untrimmed import. The original media stays in place.

![Build cuts using microphone activity, motion and a Victory event](screens/cut-tools.png)

## Make a first cut

For a short gameplay reel, [save replays in OBS](obs.md) and open them in the editor. If you recorded a microphone on track 2, try **Audio → Track 2** at −24 dBFS. Select **Motion** and **All signals** to keep action when you react. Leave three seconds before and 1.5 seconds after each match. Adjust the level for your microphone. For event-only cuts, clear Audio and Motion and type part of an event label.

- **Any signal** matches at least one condition. **All signals** requires every condition in the same quarter-second sample. **XOR** matches an odd number of conditions. **Keep the rest** inverts the result.
- Each filled field adds a condition. Captions and events use existing timeline text. Audio checks the chosen track's RMS level. The visual prompt needs a model from **Settings → Search models**. Its relative score depends on the footage and prompt.
- Select **Find cuts**. Overlapping padded matches merge within each source cut. Clear unwanted suggestions, then **Apply selected** to replace the sequence. Press **Ctrl+Z** to restore it.

## Search

Use **Words only** to rank cuts by captions and event labels locally without decoding video. If you have a compatible model, combine words with visual matches. Check the order before applying the best results. Search returns up to 20 cuts in relevance order.

## Export drafts

Choose all cuts or the selected cut. Each export creates a fresh folder.

| Format | Result |
| --- | --- |
| Lossless MKV | Copies video and all audio tracks without re-encoding. The range expands to nearby keyframes. Review the extra footage before sharing. |
| Facecam short | 720 × 1280 MP4. Choose the corner of an existing camera overlay and its size. The camera fills the top panel and tracking points guide gameplay below. |
| Review copy | 640 × 360 MP4 per cut for quick review. The timeline keeps the originals. |
| Editor handoff | Cuts-only FCPXML, CSV, chapters, project JSON and available subtitles. Includes CMX 3600 EDL for 24, 25 or 30 fps projects up to 999 cuts with timecodes under 24 hours. |

Keep originals accessible for handoff. Verify timing and media links in the receiving editor. Source-time subtitle files use each original's clock. Timeline subtitles follow the assembled cuts. Project files and local command logs can contain absolute paths.

Use the timeline's **Export MP4** for frame-accurate trimming, transitions, the final audio mix and burned captions.
