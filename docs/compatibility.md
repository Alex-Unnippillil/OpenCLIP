# Set up a game

Start with **Import video** to try a recording without enabling live capture. Choose a game to scan for its selected events, or choose **Edit full recording** for a guaranteed starting point. A file scan uses visual evidence only. Optional marks are seconds from the beginning of the recording.

## Game profiles

These are editable starter profiles. Their routing and matching are tested with synthetic inputs. Real game builds, language packs, display modes and HUD layouts still need playtesting. The list describes the detector's vocabulary. It does not imply certification by a game publisher.

| Profile | Default foreground executable | Selectable events |
| --- | --- | --- |
| League of Legends | `League of Legends.exe` | Elimination, Assist, Failure, Victory |
| Dota 2 | `dota2.exe` | Elimination, Assist |
| PUBG: Battlegrounds | `TslGame.exe` | Elimination, KO, Failure, Victory |
| World of Tanks | `WorldOfTanks.exe` | Destruction, Failure, Victory |
| Counter-Strike 2 | `cs2.exe` | Elimination, Failure, Victory |
| Fortnite | `FortniteClient-Win64-Shipping.exe` | Elimination, KO, Victory |
| VALORANT | Choose the game file | Clutch, Ace, Spike, Victory |
| Apex Legends | Choose the game file | Elimination, KO, Victory |
| Path of Exile 2 | Choose the game file | Boss, Failure, Level up |
| Kingdom Come: Deliverance II | Choose the game file | Quest, Failure, Victory |

1. In **Game events**, check the games and event types to keep. Only League is checked initially. At least one event must be selected for each checked game. Changes save immediately. In PowerShell, `.\.venv-gcm\Scripts\gcm.exe games` lists the saved selection.
2. Use **Customize** to choose an exact local executable. Choose the running game, including its actual installation folder, rather than a launcher. The last four profiles require this. An executable name alone is a convenience match and other programs can share a name. A chosen path overrides the name. No file is launched. Two matching profiles, an inaccessible process or an unknown window prevent capture.
3. For **On-screen text**, use **Customize** to enter short distinctive phrases visible on your screen. Separate alternatives with `|`. The default English cues are suggestions. Matching ignores case and punctuation, checks complete words on a single line and prefers longer phrases. Windows OCR needs an installed recognition language. The reader tries US English first and then the Windows profile languages. On Linux, test file scans use local Tesseract with its English data.
4. Press **Test game window** and switch into the match within 15 seconds. Switch back to check the result in the status bar. This tests foreground matching without recording audio or video. The watcher requires the same foreground window, process and executable three times at 350 ms intervals.
5. Start with 1080p at 30 fps, SDR and a borderless game. Press **Enable auto capture**, confirm the input selection, then switch to the game. Windows Graphics Capture targets that window. There is no automatic monitor fallback.
6. Press **Ctrl+Alt+F8** during recording to mark a moment manually. If the shortcut is in use, capture continues without the shortcut. Close the conflicting application or disable the shortcut under **Settings**. Switching away ends the current recording, including audio, and finalizes its clips. The watcher waits for a matching game again until **Stop** or close. It starts off at every launch. Wait for finalization before exiting.
7. Open **Clip library**. Search by game, event or file name. **Open** plays the underlying source in your video player. **Edit** selects one clip. **More** can export a local MP4 for sharing, reopen the whole session, copy a path or archive that session. **Archive all** moves all listed sessions out of the main view. Select **Archive** to restore them. Files remain on disk. This does not free storage.

## What counts as an event

The default detector checks the middle 80% of the image width and the top 90% of its height at up to three samples per second. A matching announcement triggers once per appearance, with a five-second cooldown per event by default. Under **Customize**, tune the cooldown for fast encounters, restrict the OCR area to the upper, central or lower HUD, or enable **Confirm twice** to require the same event at two successive OCR samples. Confirmation can miss brief notices. Visual settings do not delay numeric score changes. Game clips retain the matched event, score and moment in the timeline for titles and trimming. Up to one label wins per sample. Menus, spectators, chat, team-wide announcements and kill feeds can cause false positives. Icon-only events, small or stylized text, other languages and edge-of-screen notices may be missed. No recognized text is written to the database. Video itself can still show personal information.

The optional **OpenCLIP** and **MobileCLIP2** detectors compare game-specific event prompts against ordinary gameplay and menu prompts. They require [locally prepared models](windows.md#model-provisioning). They can make mistakes and cannot verify who scored. Text cue edits apply to the OCR detector. The classic interface and CLI also support motion, templates, audio and OpenVINO.

### Optional League player scores

For live League only, **Game events → League of Legends → Customize** can use the [Live Client Data API](https://developer.riotgames.com/docs/lol#game-client-api_live-client-data-api). Obtain the public Riot root certificate from the **Root Certificate/SSL Errors** section of [Riot's documentation](https://developer.riotgames.com/docs/lol#game-client-api). Save the PEM certificate locally as a .pem or .crt file. Choose it with **Choose certificate** and save. Do not install it system-wide. **Clear** and save to disable this feature.

During that game session the application reads the active player name and player scores using verified HTTPS only at `127.0.0.1:2999`. There is no proxy, redirect, API key or account login. The player's identifier is used in memory to request their own score. The first reading establishes a baseline. Increases in kills, assists and deaths correspond to Elimination, Assist and Failure, respectively. While connected, Victory still uses the visual detector. On simultaneous increases, the first enabled type in that order wins. The detector resets its baseline on a drop or a long gap. Connection and verification failures switch to visual cues and retry after five seconds. A missing or unreadable certificate file must be reselected or cleared. **Local scores** and **Visual fallback** show the current source on the Capture screen.

## Recording and export

- **Clip length** ranges from 10 to 120 seconds, including 105 seconds. Each automatic replay requests 70% before the event and 30% after it. Session boundaries shorten this window. Overlapping events can produce overlapping clips. Highlight recording keeps a temporary compressed ring and retains event windows on stop. Events near the end may have very little post-roll.
- **Full recording** uses the entire selected monitor with DXCam or Windows Capture, starting at monitor 0. It continues across window switches. Review the confirmation, close private windows and press **Record**. Stop early or let the 5–120 minute limit finish. The timer follows encoded frames. The resulting MKV can be edited immediately. The same path works for games without a profile if desktop capture is allowed.
- The two quality controls set independent width caps and frame rates. The recorder preserves aspect ratio without upscaling. Start low and check the [hardware checklist](windows.md#hardware-checklist) before using 1440p60 or 2160p30. Content protection or exclusive fullscreen may block capture. Do not bypass it.
- Audio starts off. **Settings → Find inputs** lists optional mono 48 kHz input devices. An input could be a microphone. Confirm the device after reconnecting hardware. The selected input applies to both recording modes. Imported media keeps its audio. Notifications depend on Windows notification settings.
- **Editor** lets you set in and out points in seconds, apply trims, reorder clips and save a new JSON edit list. The preview shows the in point. Auto preserves the original color treatment. Exciting, Funny, Anime, Surreal, Dreamy, Retro and Geek are local FFmpeg color and effects presets. They appear in the preview and exported MP4. The JSON timeline stores the cuts, aspect and frame rate. Style is a separate desktop preference or CLI `--style` choice.
- Choose 16:9 to fit or 9:16 for a center crop. Use **Export MP4** with a new name, then share that file yourself. The app does not upload it. Each export also saves a new edit list under `edits`. Keep source media in place. Changing the library folder switches databases and leaves earlier files in place. Settings live in `preferences.json` under the application home.

## Check compatibility on your PC

Use the same short practice scene for each comparison. Record the game version, display mode, HUD language and enabled events. Verify waiting at the launcher, recording inside the match and a return to waiting on Alt+Tab. Compare the first and last frames against the intended game window. Verify one marked clip, one enabled event and one disabled event. Review the actual clip boundaries and audio sync. When reporting a mismatch, share the event and timestamp, without account details or private recordings.
