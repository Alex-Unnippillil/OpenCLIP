# Set up a game

Start with **Import video** to try a recording without enabling live capture. Choose a game to scan for its selected events, or choose **Edit full recording** for a guaranteed starting point. A file scan uses visual evidence only. Optional marks are seconds from the beginning of the recording.

## Game profiles

These are editable starter profiles. Their routing and matching are tested with synthetic inputs. Real game builds, language packs, display modes and HUD layouts still need playtesting. The list describes the detector's vocabulary. It does not imply certification by a game publisher.

| Profile | Default foreground executable | Selectable events |
| --- | --- | --- |
| League of Legends | `League of Legends.exe` | Elimination, Assist, Failure, Victory |
| Dota 2 | `dota2.exe` | Elimination, Assist, Failure |
| PUBG: Battlegrounds | `TslGame.exe` | Elimination, KO, Failure, Victory |
| World of Tanks | `WorldOfTanks.exe` | Destruction, Failure, Victory |
| Counter-Strike 2 | `cs2.exe` | Elimination, Assist, Failure, Victory |
| Fortnite | `FortniteClient-Win64-Shipping.exe` | Elimination, KO, Victory |
| VALORANT | Choose the game file | Clutch, Ace, Spike, Victory |
| Apex Legends | Choose the game file | Elimination, KO, Victory |
| Path of Exile 2 | Choose the game file | Boss, Failure, Level up |
| Kingdom Come: Deliverance II | Choose the game file | Quest, Failure, Victory |

1. In **Game events**, check the games and event types to keep. Only League is checked initially. At least one event must be selected for each checked game. Changes save immediately. In PowerShell, `.\.venv-gcm\Scripts\gcm.exe games` lists the saved selection.
2. Use **Customize** to choose an exact local executable. Choose the running game, including its actual installation folder, rather than a launcher. The last four profiles require this. An executable name alone is a convenience match and other programs can share a name. A chosen path overrides the name. No file is launched. Two matching profiles, an inaccessible process or an unknown window prevent capture.
3. For **On-screen text**, use **Customize** to enter short distinctive phrases visible on your screen. Separate alternatives with `|`. The default English cues are suggestions. Matching ignores case and punctuation, checks complete words on a single line and prefers longer phrases. Windows OCR needs an installed recognition language. The reader tries US English first and then the Windows profile languages. On Linux, test file scans use local Tesseract with its English data.
4. Press **Test game window** and switch into the match within 15 seconds. Switch back to check the result in the status bar. This tests foreground matching without recording audio or video. The watcher requires the same foreground window, process and executable three times at 350 ms intervals.
5. Start with **Game first** (720p30 for 16∶9), SDR and a borderless game. Press **Enable auto capture**, confirm the input selection, then switch to the game. Windows Graphics Capture targets that window. There is no automatic monitor fallback.
6. Press **Ctrl+Alt+F8** during recording to mark a moment manually. If the shortcut is in use, capture continues without the shortcut. Close the conflicting application or disable the shortcut under **Settings**. Switching away ends the current recording, including audio, and finalizes its clips. The watcher waits for a matching game again until **Stop** or close. It starts off at every launch. Wait for finalization before exiting.
7. Open **Clip library**. Search by game, event or file name. **Open** plays the underlying source in your video player. **Edit** selects one clip. **More** can export a local MP4 for sharing, reopen the whole session, copy a path or archive that session. **Archive all** moves all listed sessions out of the main view. Select **Archive** to restore them. Files remain on disk. This does not free storage.

## What counts as an event

With **Suggest action clips** enabled, an independent detector samples 160 × 90 images three times per second and includes audio peaks only from a selected input. It looks for two successive changes or a sound burst, skips the first second, then picks the strongest candidate over 1.5 seconds. It can save a suggestion at match end even when text detection failed. Static footage can produce zero clips. Camera pans and loud sounds may produce false positives. Suggestions are spaced by at least three clip lengths or one minute, whichever is longer. A detected event or manual mark cancels a pending suggestion and holds new suggestions for one clip length. Overlapping marks can share one video. These suggestions are separate from the game event checkboxes.

**Game first** spaces visual reads by at least 480 ms after each result. The delay can increase to two seconds during slow inference, repeated frames or low available memory. It returns gradually to its usual interval. Open Diagnostics to inspect `visual_delay_ms`. These delays can miss short banners. The default detector checks the middle 80% of the image width and the top 90% of its height at up to three samples per second. A matching announcement triggers once per appearance, with a five-second cooldown per event by default. Under **Customize**, tune the cooldown for fast encounters, restrict the OCR area to the upper, central or lower HUD, or enable **Confirm twice** to require the same event at two successive OCR samples. Confirmation can miss brief notices. Visual settings do not delay numeric score changes. Game clips retain the matched event, score and moment in the timeline for titles and trimming. Up to one label wins per sample. Menus, spectators, chat, team-wide announcements and kill feeds can cause false positives. Icon-only events, small or stylized text, other languages and edge-of-screen notices may be missed. No recognized text is written to the database. Video itself can still show personal information.

The optional **OpenCLIP** and **MobileCLIP2** detectors compare game-specific event prompts against ordinary gameplay and menu prompts. They require [locally prepared models](windows.md#model-provisioning). They can make mistakes and cannot verify who scored. Text cue edits apply to the OCR detector. The classic interface and CLI also support motion, templates, audio and OpenVINO.

### Optional League player scores

For live League, press **Enable League scores** on Capture. OpenCLIP requests only [Riot's public certificate](https://static.developer.riotgames.com/docs/lol/riotgames.pem) over HTTPS during setup, rejects redirects and checks its SHA-256 before storing it in the user profile and again before use. No Windows trust settings change. **Disable League scores** clears the preference. The certificate file can remain on disk.

For manual setup, **Game events → League of Legends → Customize** can use the [Live Client Data API](https://developer.riotgames.com/docs/lol#game-client-api_live-client-data-api). Obtain the public Riot root certificate from the **Root Certificate/SSL Errors** section of [Riot's documentation](https://developer.riotgames.com/docs/lol#game-client-api). Save the PEM certificate locally as a .pem or .crt file. Choose it with **Choose certificate** and save. Do not install it system-wide. **Clear** and save to disable this feature.

During that game session the application reads the active player name and player scores using verified HTTPS only at `127.0.0.1:2999`. There is no proxy, redirect, API key or account login. The player's identifier is used in memory to request their own score. The first reading establishes a baseline. Increases in kills, assists and deaths correspond to Elimination, Assist and Failure, respectively. The timeline labels these changes **Score · Elimination**, **Score · Assist** and **Score · Failure**. Separate increases bypass the banner cooldown. Multiple increases between polls may result in a single mark. While connected, Victory still uses the visual detector. [OBS auto-save](obs.md#save-league-plays-automatically) uses only player counters and can combine multiple counter increases. On simultaneous increases, the first enabled type in that order wins. The detector resets its baseline on a drop or a long gap. Connection and verification failures switch to visual cues and retry after five seconds. A missing or changed certificate disables scores for that session. Disable and enable scores again to repeat setup. **Local scores** and **Visual fallback** show the current source on the Capture screen.

## Recording and export

- **Clip length** ranges from 10 to 120 seconds, including 105 seconds. Each automatic replay requests 70% before the event and 30% after it. Session boundaries shorten this window. Overlapping events can produce overlapping clips. Highlight recording keeps a temporary compressed ring and retains event windows on stop. Events near the end may have very little post-roll.
- **Full recording** uses the entire selected monitor with DXCam or Windows Capture, starting at monitor 0. It continues across window switches. Review the confirmation, close private windows and press **Record**. Stop early or let the 5–120 minute limit finish. The timer follows encoded frames. The resulting MKV can be edited immediately. The same path works for games without a profile if desktop capture is allowed.
- The two quality controls set independent width caps and frame rates. The recorder preserves aspect ratio without upscaling. Start low and check the [hardware checklist](windows.md#hardware-checklist) before using 1440p60 or 2160p30. Content protection or exclusive fullscreen may block capture. Do not bypass it.
- Audio starts off. **Settings → Find inputs** lists optional mono 48 kHz input devices. An input could be a microphone. Confirm the device after reconnecting hardware. The selected input applies to both recording modes. Imported media keeps its audio. Notifications depend on Windows notification settings.
- **Editor** lets you set in and out points in seconds, apply trims, reorder clips and save a new JSON edit list. The preview shows the in point. Auto preserves the original color treatment. Exciting, Funny, Anime, Surreal, Dreamy, Retro and Geek are local FFmpeg color and effects presets. They appear in the preview and exported MP4. The JSON timeline stores the cuts, aspect and frame rate. Style is a separate desktop preference or CLI `--style` choice.
- Choose 16:9 to fit or 9:16 for a center crop. Use **Export MP4** with a new name, then share that file yourself. The app does not upload it. Each export also saves a new edit list under `edits`. Keep source media in place. Changing the library folder switches databases and leaves earlier files in place. Settings live in `preferences.json` under the application home.

## Check compatibility on your PC

Use the same short practice scene for each comparison. Record the game version, display mode, HUD language and enabled events. Verify waiting at the launcher, recording inside the match and a return to waiting on Alt+Tab. Compare the first and last frames against the intended game window. Verify one marked clip, one enabled event and one disabled event. Review the actual clip boundaries and audio sync. When reporting a mismatch, share the event and timestamp, without account details or private recordings.

## Optional CS2 and Dota 2 scores

1. Close the game. In **Game Events**, choose **Set up local scores** for one game. Select its existing `game/csgo/cfg` or `game/dota/cfg` folder. For Dota 2, add `-gamestateintegration` to its Steam launch options.
2. Select Elimination, Assist or Failure for kills, assists or deaths. Use the built-in auto recorder and focus the match. The first valid score is the baseline. Increases can mark a clip. Decreases reset the baseline. If the feed is missing, visual cues and enabled action suggestions still work. The OBS score watcher currently supports League only.
3. Review the saved plays before export. Both integrations are experimental. Tests use simulated game messages. Spectating and custom game modes may report different players or statistics.

Setup creates only `gamestate_integration_openclip.cfg`. It refuses to overwrite an existing file. Keep it private because it contains a random token. The app stores a token digest and port. The game continues sending updates to that loopback port while configured. OpenCLIP listens only during capture and keeps the latest player ID and counters in memory. To disconnect, stop capture, choose **Disable local scores**, then remove that specific file from the game's cfg folder before restarting the game. Remove the Dota launch option if no other integrations use it.

## Reuse local visual searches

With the optional OpenCLIP model installed, enable **Settings → Visual search cache**. Off is the default. The first visual query reads the video for a content fingerprint and indexes the requested range. Later queries over the same range can skip frame decoding and image inference. Model, device, precision and preprocessing changes invalidate matches. Index files under `search-v1` contain timestamps and half-precision feature vectors. Keep these private. Scores are calculated in full precision. Writes evict the oldest entries against the selected budget. Turning caching off stops reuse. **Clear search cache** removes the saved indexes without deleting videos.
