# Editing and AI workflows

For setup and a complete example, follow the [Windows walkthrough](getting-started.md). These controls apply to Game Clip Master 0.13.0 except for the marked preview section.

## Try the editor in one minute

1. Open Game Clip Master and select **Capture → Try demo**. The app creates a 12-second flight scene with sound and three marked cuts. This uses the local renderer and leaves your screen and microphone alone.
2. Press **K** to play or pause. Select **Solar crossing**, then **Event**. The playhead jumps to six seconds. Press **S** to split the shot, then **Ctrl+Z** to restore it.
3. Choose **AI director → Use cuts** for a nine-second sequence. You can undo this change. Select a style and pause to check the framing.
4. Set **Frame** to **9:16** for a vertical center crop or **16:9** to fit the landscape frame. Choose **Preview** to check the entire sequence, then **Export MP4**. Choose a new name. Select **Play export** or **Show folder** when it finishes.

![Qt editor displaying the original Skyline example and three cuts](screens/editor.png)

**Import video** opens a recording as a new edit. **Add video** appends a recording to the existing sequence. From **Clip library**, use **More → Append to sequence** to combine cuts from different sessions. Library **Open** plays the full source. **Edit** opens the selected interval.

## Combine recordings in the preview build

This section requires **0.13.1a1**. Check the lower left of the default sidebar before you start. Use the [latest preview installer](getting-started.md#standalone-installer-for-a-preview) or the [Windows kit](getting-started.md#windows-kit) from the same successful run. Earlier builds with this version label may lack the recovery controls. Leave updates off while testing.

1. Open **Editor**. Choose **Try demo** to practice or **Choose videos** to select two local recordings. You can also press **Ctrl+I** or drop the videos into the idle app. Import a Legion JSON separately.
2. In **Arrange recordings**, select a file. Check its full path below the list if names match. Use **Ctrl+Up** or **Ctrl+Down** to move it. **Delete** removes it from this selection only. Each remaining file becomes one cut.
3. Choose **Start a new edit** or **Append to the current edit** if a timeline is already open. **Add video** starts in append mode. Choose **Import recordings**. If a file fails inspection, remove it from your selection and retry. Your current sequence stays open.
4. After appending, **Ctrl+Z** removes the whole group and **Ctrl+Y** restores it. Use **Ctrl+S** for a named copy. Leave originals in place. To open a full imported batch later, choose **Clip library → More → Edit entire session**. **Edit** on an individual card opens just that cut.
5. Set the frame size and frame rate. Open **H.264 · Auto** beside **Export MP4**, choose the format and select **Test settings**. It writes, inspects and decodes two synthetic video frames in a temporary MP4. The result names the encoder that passed. Changing settings clears the result. A pass does not check source footage, audio or sustained performance.
6. Choose **Apply settings**. Preview with **Ctrl+P**, then export with **Ctrl+E**. The suggested filename skips existing files. Press **F6** for the status. **Play export** opens the finished MP4. **Show folder** also works if library history could not be updated.

**If the graphics driver stops during export**, Auto can restart the whole sequence once on the CPU with the same codec. Progress returns to the beginning. The finished message names the final encoder. An explicit NVENC, Intel QSV or AMD AMF choice stays on that encoder. To allow a software retry, choose Auto. **Stop** cancels the job.

### Restore an edit after moving videos

1. Open **Editor** with **Alt+4**. Press **Ctrl+Shift+O** to browse drafts, or **Ctrl+O** to open a saved JSON edit. The draft browser searches the current library. **Capture → Resume draft** still skips edits with missing recordings.
2. Search by title or recording name. Use the arrow keys to select a result and press **Enter**. The list shows the save date, length, cut count and number of missing videos. If you see **Ready**, the paths exist. The app still needs readable files to play each cut.
3. In **Locate recordings**, use **Match folder** when the files still have their original names. This checks only that folder. For a renamed file or duplicate names, select its row and use **Choose video**. Compare the original and proposed paths. Choose the original footage, since another video can have the same name and length.
4. Press **Enter** on a row to choose or change its video. Review the proposed paths, then activate **Check and open** separately. Each proposed file must contain video through its last cut. If a check fails, replace the highlighted choice and retry. **Cancel** leaves the current edit open. One selection fixes every cut that used that recording.
5. Review the new draft. The saved JSON, old draft and source videos stay in place. Reconnect any separate narration or music in **Audio**. Preview with **Ctrl+P** and use **Ctrl+S** to save a named copy. Check the cut boundaries before exporting.

If a drive disconnects while you edit, **Preview** or **Export MP4** offers the same repair. After reconnecting, inspect the cuts and choose the command again. **Ctrl+Z** undoes that repair as a group. This changes the open edit only. Library cards still refer to the original paths.

For precise trimming, **Ctrl+Left** and **Ctrl+Right** step along the output frame grid from the beginning of the selected cut. At 60 fps, 60 forward steps from the start of a long cut advance exactly one second.

### Check a screen before recording

1. Close private windows and notifications. Under **Settings → Recording devices**, select the capture method and monitor. Start with monitor 0.
2. Select **Test screen capture** and confirm the two-second silent test. Move a harmless window on the selected monitor. The app decodes the temporary clip and deletes it.
3. Read the result below the button. **Picture changed** means it decoded a visible change. A still desktop can also produce **No clear movement**. Repeat with motion. For a nearly black picture, check the monitor number and switch between Windows Capture and DXCam. Try 720p at 30 fps for repeated frames.
4. Check the actual encoder name. **libx264** uses the CPU. If the requested device fell back to CPU, check the driver and run **Check this PC**. Changing the monitor, method, encoder or manual quality clears the result. Verify the game window, audio and sustained recording separately.

### Check a recording input in the preview build

Audio starts off. Older preferences with only an input number require a fresh selection. Open **Settings → Recording devices → Find inputs**, select the microphone and audio interface you intend to use, then choose **Check input**. The check asks the driver whether it supports 48 kHz mono. It leaves the microphone stream closed. Verify the selected name in the recording prompt and test a short disposable recording before relying on it.

The app checks the saved number, name and audio interface again before opening the stream. If the device changes, use **Find inputs** and select it again or choose **Off**. Restart the app if a newly connected device is missing. Devices with identical names on the same interface can look alike. Confirm the physical input after changing equipment. OBS manages its own audio.

## Automatically select moments

* **Manual recording** keeps a full copy. Leave **Select highlights when I stop** on for a first cut. Click **Mark moment** or press **Ctrl+Alt+F8** during capture to prioritize a play. Turn selection off to record the full video alone.
* For an existing file choose **Import video → Auto highlights**. For short OBS saves choose **Capture → OBS Replay → Auto highlights**. These scan the selected files from beginning to end. Long imports take time to decode. You can stop the scan.
* For a rolling buffer choose **Instant replay**. Motion mode uses the same activity detector with a cooldown. It saves individual windows. For game-specific events use **Game events** and enable auto capture.

Under **Settings → Recording and automatic highlights**, choose an encoder. Auto tries a short FFmpeg encode with NVIDIA NVENC, Intel Quick Sync and AMD AMF in order, then CPU x264. The selected hardware must work at the requested size and frame rate. OBS controls its own encoder.

**Balanced** is the starting sensitivity. Choose **Selective** for busy games or **Sensitive** for quieter footage. The detector samples up to three small frames per second and looks for sustained movement above the recent baseline or a jump in available audio. It can miss plays or pick menu changes. It does not identify wins or kills. Live manual capture uses frames already in memory.

Manual recording and Auto highlights imports target five eight-second cuts by default. Change the target and length in Settings. Marks take priority and can exceed the target. Overlapping marks merge. Remaining picks avoid overlaps and play in source order. No picks leaves the full edit open. Press **Ctrl+Z** immediately after auto selection to restore the full sequence. Automatic picks never trigger an export or upload.

## Build a highlight reel

1. Use **Capture → OBS Replay → Edit selected** or open **Try demo**. Trim any footage you want to exclude and click **Apply** before opening **Editor → AI reel**.
2. Set a total limit of 15, 30 or 60 seconds and up to 3, 5 or 10 seconds per moment. **Auto pick** uses existing markers, movement and audio changes. No model is required.
3. To rank by a goal, select an installed Ollama model or choose a trusted GGUF with llama.cpp. On the demo, try **Night flight** with three seconds per moment. **Rank** uses event labels, activity measurements and your goal. Check **Use captions** to include up to 100 characters of visible speech per candidate, or **Vision · use frames** for a compatible local Ollama vision model. The app sends no filenames or raw audio. **GPU layers** needs a GPU-enabled llama.cpp build. See [local model setup](#titles-and-descriptions).
4. Inspect the thumbnails and check the moments to keep. The AI names one top pick and rates the others from 0 to 9. **Auto pick** prioritizes exact phrases from your goal in event labels or enabled captions, even when a small model misses them. These are marked **Match** and also work without a model. Other zero scores and overlapping footage are skipped. The final order follows the edit unless you select **Strongest first**. Changing the length limits or running Rank resets your selection. If inference fails you can still select moments by hand.
5. **Apply reel** replaces the sequence in one undoable step. **Ctrl+P** previews it. Review the mix, especially any separately timed narration. **Ctrl+Z** restores the previous timeline. Open [AI finish](#finish-highlights) to prepare a cover, transitions and share text.

![The local model picks Night flight from three original demo shots](screens/reel.png)

The editor samples up to twelve windows of six seconds at three frames per second. It seeks inside the applied trims and reuses the sampled images for review. It can miss events, especially in long sessions or sequences of more than twelve cuts. **Find highlights** scans the full source recording behind the selected cut when you need more coverage. The activity number describes change in the samples. It does not estimate the chance of a win.

## Customize your workspace

Choose **Customize** beside **Import video**. Pick a theme, accent, text size, spacing, startup page and sidebar. You can hide the capture style tiles, enlarge the preview, give the list more space, hide thumbnails or start muted. **Apply changes** saves these choices locally. **Restore defaults** resets this panel only after you apply. Cancel discards changes.

![Appearance and editor controls](screens/customize.png)

**Preview limit** caps the frames painted during playback. Choose 15 or 24 fps to reduce work on a slower computer, or Source to display every frame delivered by the player. Audio speed, frame stepping, capture and export FPS stay independent. Toggle the [live performance bar](performance.md#inspect-a-recording) to see the effect.

## Review and trim

| Control | What happens |
| --- | --- |
| Alt+1 through Alt+6 | Open Capture, Game events, Clip library, Editor, Settings or System in that order. |
| Tab and Shift+Tab | Move focus forward or backward. **Space** activates the focused button or checkbox. |
| F6 | Focus the latest status. Select the text and copy with Ctrl+C. |
| Ctrl+I | Import a local file. |
| Ctrl+O and Ctrl+E | Open an edit list or export a new MP4 from Editor. |
| Ctrl+P | Render a temporary preview with your framing, style, captions and audio. **Edit here** takes you back to the corresponding source frame. |
| K | Play or pause in Editor or Sequence preview. **Space** also works on the cut list, timeline or scrubber. |
| Seek bar | Scrub within the selected cut. The gold mark identifies its event where available. |
| Timeline | Click a cut to seek. Gold ticks mark events. The toolbar button shows or hides this panel. **Customize → Timeline → Auto** hides it below 730 px window height. |
| Drag either end | Adjust In or Out. The readout shows the new source times and length. Release commits one edit. Press Esc during the drag to cancel. |
| Drag the middle | Drop a cut onto another slot to reorder it. Use **Ctrl+Up** or **Ctrl+Down** to reorder the selected cut. |
| Focused timeline | Use Left and Right to step, Up and Down to select a cut, Home and End to seek within that cut. |
| + and − buttons or Ctrl+wheel | Zoom up to 64× to expose handles on narrow cuts. Use the slider to pan. Fit restores the whole sequence. |
| Ctrl+Shift+D | View a local report of recent tasks and preview performance. |
| Ctrl+Left or Ctrl+Right | Move the playhead by approximately one output frame. |
| I and O | Copy the playhead time to In or Out. Choose **Apply** to commit both fields. Times are seconds in the source file. |
| S | Split at the playhead. Leave at least one output frame on either side. |
| Ctrl+Z and Ctrl+Y | Undo and redo up to 50 sequence changes. |
| Ctrl+S or Ctrl+Shift+S | Save the current edit list under a new name. |
| Mute | Silence playback only. The exported audio stays intact. |
| Stop during export | Cancel encoding and discard unfinished parts. |

Each drag shifts a boundary by a whole number of output frames by default. Turn off **Trim in frame increments** to drag freely. Use the numeric **In** and **Out** fields when a handle is offscreen, or to extend an outer edge. Adjusting a boundary moves later cuts to keep the sequence continuous. Check music and voiceover timing after changing clip lengths. **Drafts** keeps your edit, and **Save a copy** lets you name a version before trying another arrangement.

**Preview** builds a temporary H.264 copy at a 360-pixel short edge and the chosen frame rate, with the same edit decisions and audio filters as export. It uses local storage, can be stopped, and closes without adding a file to your library. Scrub or press **K** in the preview to check timing. The final resolution and codec still come from your export settings.

Normal playback shows the source. Paused previews include framing and the selected grade. Playback seeks depend on the decoder and can briefly pause when changing sources. Check the exported MP4 for final timing, audio and color. Export uses AAC where audio exists, with silent padding for cuts without audio in a mixed sequence.

**Capture → Resume draft** reopens the newest usable local draft. In 0.13.0, **Editor → Drafts** lists up to ten usable drafts and opens the full drafts folder. Restore missing recordings to their original paths if a draft is skipped. The preview supports [draft search and reconnection](#restore-an-edit-after-moving-videos). Applied changes and output settings save after a short delay and when changing projects or closing the app. Each newly opened edit gets a separate draft on modification. Use **Apply** for immediate feedback. Changing cuts, playback, saving, preview, export and normal close also commit valid pending In and Out values. Invalid points keep the current cut open. Press **Esc** in a time field to reset both points before committing. Use **Save a copy** to keep a named edit. Undo history lasts for the open session. Keep all referenced recordings in place.

If autosave fails, the editor retains your applied changes and retries before switching projects or closing. A failed retry blocks a project change. On close, keep the editor open unless you choose to discard unsaved changes. Free space or restore folder access, then use **Save a copy** to write a new JSON file in a writable location. Confirm the copy before closing.

## Captions

In the demo, select **Editor → Captions → Use event labels**. The editor adds a short title near each event on cuts that have no visible lines. Select a line and choose **Apply and jump**. A gold bar under the cut marks the caption. Scrub or play to review the text.

- **Add at playhead** opens a new line, or edits the line currently under the playhead. Enter In and Out in seconds relative to that cut. Lines cannot overlap. The list shows times in the assembled video.
- **Apply captions** saves the changes as one undoable edit. The text follows its cut through trims, splits, reordering and draft recovery. Shortening a cut hides out-of-range text. Extending it can reveal the text again.
- **Save SRT** writes plain subtitles with millisecond times. **Save ASS** writes styled subtitles with centisecond times. Both use the current sequence order and trim. Choose a fresh filename. The files remain separate even if you cancel the dialog.
- MP4 exports include a selectable text track when captions are present. Turn it off under **MP4 settings** to omit text from the video. Players choose the appearance and whether to display the track. Some sharing services discard it. Review text before sharing and keep drafts private.

### AI caption review

![A local model condensing the demo commentary with the original text alongside each editable suggestion](screens/wording.png)

1. In **Captions**, add event labels, type lines or transcribe speech. Select the first line to review. Use the search box first to focus on matching lines.
2. Open **AI review** and choose an installed [local model](#titles-and-descriptions). Choose **Shorten**, **Punctuate** or **Translate**. Translation needs a target language such as French and a model that understands both languages.
3. Uncheck any lines you want to exclude. **Suggest for checked lines** sends the original text of the checked lines on this page and the task to the local model. Each page holds up to six lines. The model receives no source paths, timestamps, video or audio. New suggestions replace the checked drafts on this page.
4. Compare each draft against the original. Edit mistakes directly or uncheck a row to keep the original. Small models can miss idioms, change meaning or return unchanged text. **Previous** and **Next** retain drafts while the review stays open.
5. Choose **Use checked drafts** to return to Captions. Review the timing or save a separate SRT. Choose **Apply captions** to commit the changes as one undoable edit. The editor keeps each cue's original time range.

### Transcribe and cut to matches

For an English recording with speech, close the desktop and run this one-time setup in PowerShell from the installed folder.

```powershell
.\tools\Enable-Captions.ps1
```

This downloads the optional speech packages and [Whisper Tiny English](https://huggingface.co/Systran/faster-whisper-tiny.en) files (78 MB). The app verifies the four file hashes at load time. Transcription runs locally on the CPU. The standard kit works without this download. The speech detector uses CPU ONNX Runtime. If your existing environment uses a different ONNX Runtime package, keep that installation and use a fresh kit folder for captions.

1. Reopen the editor, import a recording with voice audio and select **Captions → Transcribe**. The flight demo contains tones, so use **Use event labels** to try search on that demo.
2. Choose **Cuts without captions** to preserve existing visible text. **Current cut** replaces visible text on just that cut if speech is found. Stop waits for the current segment and discards partial work.
3. Double-click a line to correct words and times. Game sound, overlapping voices and names can confuse recognition. **Apply captions** keeps the reviewed transcript. Canceling the review discards the edits.
4. Search for a word such as `victory`. Search ignores case and matches text within one line. Use **Apply and jump** to review a match or **Cut to matches** to keep the matching moments. The latter keeps up to one second of context on each side, merges overlapping windows within a cut and preserves sequence order. **Ctrl+Z** restores the full captioned sequence. You can undo the transcript as a separate edit.

![Caption review, local transcription and phrase search](screens/captions.png)

Use the command line to fill blank cuts in a separate file. Input paths are resolved relative to the original edit list.

```powershell
.\.venv-gcm\Scripts\gcm.exe transcribe .\game.edl.json .\captioned.edl.json
.\.venv-gcm\Scripts\gcm.exe subtitles .\captioned.edl.json .\match.srt
```

From a source checkout, you can check the full workflow offline with `tests/speech_smoke.py --home PATH` using the installed Python environment, a prepared speech model and an FFmpeg build with the flite voice filter. It generates spoken test audio, transcribes it in the desktop, searches for “flag”, makes a short reel, reopens the draft and verifies the exported audio, picture, text and source hash.

## Export settings

Select the **H.264 · Auto** button next to **Export MP4** to change the codec, encoder or vertical layout. The button shows the current choices. Save a copy or reopen a draft to reuse them.

![MP4 settings for a vertical video with full gameplay and captions](screens/output.png)

| Goal | Setting |
| --- | --- |
| Share a clip with broad player support | **H.264** is the default. |
| Encode high-resolution footage for a compatible player | Choose **H.265** (HEVC) or **AV1**. AV1 on the CPU can be slow. |
| Keep the minimap and score in a vertical clip | Choose **9:16 → Full frame with blurred background**. Pause to see the result. |
| Fill the entire vertical frame | Choose **9:16 → Center crop**. Check both edges of the preview. |
| Allow hardware acceleration | **Auto** tests NVENC, Intel Quick Sync, AMD AMF and finally software with two frames at the requested resolution and frame rate. Successful selections are cached for the current launch. |
| Require a specific device | **NVENC**, **Intel QSV** and **AMD AMF** require the chosen hardware. **CPU** uses software only. |

The selected encoder is used across all cuts. The completion message names it. A single cut with default audio goes straight to MP4 without an intermediate video or PCM track. For plain 16:9 H.264, HEVC or AV1 input going to 16:9 NVENC, the editor first attempts NVIDIA video decoding and CUDA scaling. If that pipeline fails it retries with CPU decoding and the selected hardware encoder. The rest of the filters use the CPU. Check the output after changing drivers. Restart the app to refresh cached encoder choices.

**Copy a replay without encoding.** In **Clip library**, open the menu for a saved OBS replay or local recording and choose **Copy original to MP4**. This copies the entire original video and **all audio tracks**, including any separate commentary or private chat. It skips edits. Use **Export MP4** instead when trimming, mixing, applying effects or sharing only one track. Incompatible tracks produce a message and leave the original intact.

## Find highlights

In **Editor**, select a cut and choose **Find highlights** to search its entire recording as a new edit. You can also choose this mode during import. Specify a maximum number and length of cuts. Overlap suppression can yield fewer results than requested. The final order follows the recording.

- **Motion + audio** ranks changes in frames and bursts of sound. It works with silent sources and requires no model. A busy menu or camera pan can score highly.
- **OpenCLIP** and **MobileCLIP2** use prepared local weights. With an empty query the model scores a small set of gameplay prompts alongside motion and sound. With a custom query it compares sampled frames against your text and two background prompts. A window gets 75% of its mean visual score plus 25% of its strongest frame score. No audio or motion bonus is applied to text searches.
- The search samples twice per second at a maximum width of 480 pixels. Rank scores measure relative relevance. Even a weak match can appear. Review the footage before sharing. For specific scoreboard events use the game profiles or timestamp import.

### Set up text search on Windows

Both the extracted kit and source checkout include the optional online setup. Close Clip Master first. **Settings → Search models** supplies the command for the selected device. Run one command in PowerShell from the installation folder. The CPU option is sufficient for the demo.

```powershell
.\tools\Enable-SearchAI.ps1 -Device cpu
```

For the RTX 5080 on a fresh installation, choose the CUDA path instead.

```powershell
.\tools\Enable-SearchAI.ps1 -Device cuda
```

This step uses the network. It installs missing PyTorch dependencies, prepares MobileCLIP2-S0, checks the expected weights fingerprint and runs CPU inference before registration. The CUDA path also runs the project's hardware checks. The script preserves an existing PyTorch build. For a change from CPU to CUDA use a fresh installation folder. See [manual provisioning](windows.md#model-provisioning) for existing local checkpoints and custom homes. Models remain outside the repository and kit. Use only models you are entitled to run.

Reopen the app, choose the matching device in **Settings**, open the demo and select **Find highlights → MobileCLIP2**. Set the maximum to one cut, three seconds. Try “a dark blue night sky with a bright moon above the mountains” and then “a large yellow sun rising above red and orange mountains”. The intended scenes are seconds 8–12 and 4–8. For an automated check from a source checkout with prepared weights, run the following.

```powershell
.\.venv-gcm\Scripts\python.exe tests\semantic_smoke.py --home "$env:LOCALAPPDATA\GameClipMaster"
```

## Bring in Legion events

Select **Import video**, choose a local JSON file and select the folder holding the listed recordings. This example matches the supplied videoInfo format. Filenames must be direct children of that folder. The importer ignores embedded paths, effects and executable references.

```json
{
  "small_videos": {
    "videos": [
      {
        "file_name": "round.mp4",
        "highlights": [
          { "event": 0, "timestamp": 11766 },
          { "event": 5, "timestamp": 15165 }
        ]
      }
    ]
  }
}
```

Select **Milliseconds** only if the file uses them. In that case the example places markers at 11.766 and 15.165 seconds. Both must lie within the recording. All times are relative to the named video. Verify one known moment first. The exact units, origin and event meanings still need confirmation against a real export. Unknown IDs keep their number. Exact duplicates are dropped. Nearby events may intentionally produce overlapping clips. Remove any repetition you do not want.

## Direct a film

![Shot review with editable prompts and the optional local vision model](screens/director.png)

**AI director** uses the first one to ten cuts in the current order. Reorder them in the editor first. Each three- or five-second shot centers on a marked event when possible, otherwise on the midpoint. Short clips stay within their bounds. Shots must be at least a quarter second long.

| Button | Result | External software |
| --- | --- | --- |
| **Use cuts** | Apply the shorter shots and store edited prompts in the timeline. The initial shot prompts are templates. | None beyond the desktop requirements |
| **Suggest from frame** | Send one midpoint image and the current direction to the installed vision model. Review and edit its response. | Local Ollama on port 11434 |
| **Generate film** | Create new video through the Studio worker and import the assembled film into the clip library. | Local ComfyUI on port 8188 with compatible Wan VACE models |
| **Resume** | Continue an incomplete job from its saved control reel and prompt IDs. | The same local ComfyUI setup |

The **Anime** export style applies color and sharpening filters to the original footage. **Generate film** performs model inference. Avoid concurrent gameplay while generating.

### Local generation setup

1. Install a trusted local [ComfyUI](https://github.com/Comfy-Org/ComfyUI) and compatible [Wan VACE](https://docs.comfy.org/tutorials/video/wan/vace) weights. Keep the service on loopback. Check model licenses, model names and installed nodes. The app sends requests only to fixed loopback services. Those services and any custom nodes control their own network activity.
2. In **Generate film**, select the existing ComfyUI input and output folders. Enter filenames matching the model selectors. Defaults are `wan2.1_vace_1.3B_fp16.safetensors`, `umt5_xxl_fp8_e4m3fn_scaled.safetensors` and `wan_2.1_vae.safetensors`. Optionally select a local reference image or compatible model-only LoRA.
3. Begin with one short shot, Edges control, 20 steps and a fixed seed. The app checks the local node catalog before preparing a control reel. Studio prepares each input at 832 × 480 and 16 fps, with 49 or 81 frames. Shorter inputs hold their final frame. Generation is sequential. Time, VRAM needs, motion quality and identity consistency depend on your setup.
4. The finished film is normalized to 1280 × 720 at 24 fps with original audio where available. Frame padding can affect sync. Inspect the result before a final export.
5. **Pause film** stops local polling or further submission at the next checkpoint. A submitted job can still run in ComfyUI. To continue, open an edit, choose **AI director**, select the job ID and press **Resume**. If submission was interrupted before an ID was saved, check ComfyUI history. The worker refuses to blindly repeat ambiguous or failed requests.

### Data kept locally

The selected library holds the SQLite index, session edit lists, rendered samples, export edit lists and drafts. These can contain absolute file paths, event labels and text prompts. Studio keeps a normalized source copy, optional reference, job metadata and generated shots under `%LOCALAPPDATA%\OpenCLIP-Gaming-Studio\cinematics`. Films go to its `exports` folder. ComfyUI input and output files remain in their selected folders. Review files before sharing. Archive changes library visibility and keeps media on disk.

### Command line

```powershell
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm import-legion .\videoInfo.json .\recordings --unit ms --seconds 8
& $gcm highlights .\round.mp4 --engine activity --count 5 --seconds 8
$cuts = & $gcm highlights .\round.mp4 --engine mobileclip2 --query "victory celebration" --count 3 --seconds 5 | ConvertFrom-Json
& $gcm render-edl $cuts.edl .\reel.mp4 --short-side 720
& $gcm render-edl .\vertical.edl.json .\full.mp4 --codec hevc --encode-on auto --portrait-fit fit
& $gcm subtitles .\vertical.edl.json .\captions.srt
& $gcm subtitles .\vertical.edl.json .\captions.ass
```

Use `gcm.exe` explicitly in PowerShell. Saved style, size, codec, encoder and vertical layout apply when their render flags are omitted. The last example assumes you saved a 9:16 edit. The portrait setting has no effect on a 16:9 edit.

## Finish highlights

![A local llama.cpp draft for the original demo with a frame, headline and transitions ready to review](screens/finish.png)

Choose **Editor → AI finish** after trimming. All edits here work manually, including the thumbnail designer. The app seeks up to six times in the visible cuts and offers up to four frames. It favors sharpness, contrast, exposure and marked moments. The current playhead is included when that frame can be read. The initial ranking does not require a model.

1. Select a frame. Edit the headline separately from the MP4 title. Pick **Mint**, **Amber** or **Frame only**. **Save thumbnail** writes a separate 1280×720 or 720×1280 PNG or JPEG from the graded, framed source. It leaves out subtitles and transitions. Save the image before closing the dialog or use the package option below.
2. For model assistance, use **Models** to pick an installed local Ollama model or choose **llama.cpp** and a trusted GGUF file. Follow [Titles and descriptions](#titles-and-descriptions) for setup. **GPU layers** requests full layer offload in a compatible llama.cpp build. Leave it off to keep the GPU available while playing.
3. Add a short description of the moment, especially for unlabelled OBS replays. **Use captions** includes text inside the trim. For a local Ollama vision model, **Use frames** includes up to four reduced images. With images off, a model sees frame quality scores and cut numbers. No footage is sent to a language model during capture.
4. Choose **Suggest** for one local request covering a title, description, headline, frame choice and the first twelve transitions. Check names, game events and results. You can change any join by selecting the pair of cut numbers. Longer timelines retain any later transitions.
5. **Apply edit** commits the text and transitions together. **Ctrl+Z** undoes this change. Use **Ctrl+P** to watch the finished edit. The regular spacebar player scrubs the sources. A saved thumbnail remains on disk even if you cancel or undo the edit.
6. **Apply + export package** saves the current edit and exports it to a new folder inside the directory you choose. It uses your MP4 settings and the cover shown in the dialog. The folder contains **Highlight.mp4** and **Thumbnail.png**. A title or description adds **Post.txt**. Visible captions add **Captions.srt** only when captions are enabled in MP4 settings. Choose **Show folder** after export. Nothing is uploaded.

The video, text and cover can contain personal information. Check them before sharing. Rendered exports discard the original container tags and chapters, and use the title and description you reviewed. Drafts containing the source locations stay in your local edits folder. Stopping export discards the unfinished package and keeps your applied edit.

Cut, Dip to black, Teal fade and Defocus operate on the adjacent frames of each join. The effects shrink on short cuts and are skipped if either side is too short. They preserve frame count, audio timing and caption positions. The transition belongs to the incoming cut and follows it when moved.

## Titles and descriptions

![Reviewing a local draft based on the Skyline demo events](screens/titles.png)

Choose **Editor → Titles** and add brief context. Select **Models** to list local Ollama models without sending video or prompts. The app remembers the last successful title model independently from the AI director. Choose **Recap**, **Shorts** or **Commentary**. **Generate** drafts text from labels still inside the cuts, duration and your context. You can opt into visible captions or send up to three stills to a local vision model on loopback. The app excludes file paths from the prompt. Check your model service's own network settings. For in-process inference, install the optional `titles` extra in a source environment, select **llama.cpp** and choose a trusted instruct GGUF file. Neither option downloads a model.

**Swap draft** compares the current text with the previous version, including manual edits. **Use event labels** builds a simple outline without inference. Review facts and any private details, edit the result, then **Copy text** or **Apply to MP4**. The title and description stay in the editable project and are embedded in the next MP4 as metadata. They are not burned onto the picture. Clear both fields and apply to remove them on future exports.

### Verify the local editing chain

From a source environment with desktop dependencies, FFmpeg and your chosen backend installed, run one of these checks. Use an existing local model. No weights are bundled.

```powershell
python tests/local_edit_smoke.py --gguf "C:\Models\instruct.gguf"
python tests/local_edit_smoke.py --ollama "your-installed-model"
```

The check creates a temporary synthetic flight scene, runs AI reel, caption shortening and AI finish, then exports a vertical package. It checks frame count, audio, full decoding, package contents, original file integrity and cue timing. It prints the chosen event, text and output duration so you can assess the suggestions. All test media is temporary.

## Track a subject

![Clicking the glider in the 9:16 crop guide](screens/track.png)

Select a cut up to three minutes long. Choose **Track**, click a distinctive feature on the subject at the in point, then **Analyze → Apply 9:16**. The app follows the feature with local OpenCV optical flow and template matching at ten samples per second. It smooths horizontal motion and holds the last position on uncertain samples. You can review the hold count before applying. No model weights are required.

Scrub while paused to check the moving crop. Playback shows the original source. Watch the full crop under **Preview** or check the final result with **Play export**. Trims and splits keep source-time keyframes. Re-track after scene changes or occlusions. Undo restores the cut's previous keyframes. **MP4 settings → Follow tracked subjects** applies across the sequence and centers untracked cuts. Choose **Full frame** if critical HUD elements fall outside the crop.

## Audio mixer

![The mixer with game and microphone streams and local audio controls](screens/mix.png)

Open **Editor → Audio**. Choose the recorded game stream, then optionally a separate microphone stream such as a second OBS audio track. The same track numbers apply to all recordings. They follow trims, cuts and reordering. A silent source gets silence. A missing numbered track on a recording with audio stops export so you can correct the selection. If the main stream already contains your mic, adding it again can cause echo.

Add a local WAV, MP3, M4A, AAC, FLAC, OGG or Opus file for music and another for narration. Start times are seconds from the beginning of the assembled video. Set levels from 0% (mute) to 200%, optionally loop music and lower the background under speech. Ducking uses the mic and voiceover signals. **Isolate speech** uses FFmpeg's center-channel dialogue enhancement, speech-band filters and noise reduction. It targets mic and voiceover or, if neither is active, the main game signal. Centered music and effects can remain. Select a clean mic stream and mute the game for exact separation.

**Preview mix** plays up to ten seconds of the assembled mix through the same export filters. **Apply mix** saves those settings for the next export. The editable project references external files by local path. Keep them available and review the mix when opening another project. The MP4 contains a single stereo AAC mix or no audio if all lanes are muted. Editor transport plays the source.
