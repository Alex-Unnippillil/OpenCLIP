# Record only the last play with OBS Studio

Use **Capture → OBS Replay** for long sessions. OBS owns the video frames, audio mix, encoder, replay memory and save hotkey. Game Clip Master talks to OBS through Qt's native WebSocket client on this PC. While waiting it requests small counters every three seconds. There is no second desktop capture, raw RGB pipe, frame analysis or separate session video in this mode.

![OBS replay controls and recent clips](screens/obs.png)

## First setup on Windows

1. Install [OBS Studio](https://obsproject.com/download) separately. Use OBS 28 or later with its built-in WebSocket v5 server. Pick a scene with Game Capture and confirm the preview and audio meters. Check the scene for private content.
2. Choose **Settings → Output**. Pick a local recording folder, MKV and a [hardware encoder](https://obsproject.com/kb/hardware-encoding) your PC supports. On a GeForce card start with NVIDIA NVENC H.264. For separate game and mic audio, assign the tracks in Advanced Audio Properties and enable them under Recording.
3. Enable **Replay Buffer** in Output. Start with 30 seconds. Set a memory limit appropriate for the bitrate if available. Set **Save Replay** in Hotkeys. An OBS replay can be longer or shorter than the time target because it needs a keyframe to start. Check an actual save. For short replays, start with a one-second keyframe interval in Advanced output mode if the encoder offers it.
4. In **Tools → WebSocket Server Settings**, enable the server, keep authentication enabled and note the password and port. See the [OBS remote control guide](https://obsproject.com/kb/remote-control-guide). Game Clip Master connects only to 127.0.0.1 and does not configure the OBS server or firewall. Keep the server private.
5. Choose **Capture → OBS Replay**, enter the port and password, and select the same recording folder. The app remembers the folder. The password stays out of preferences and logs.

## While playing

Connecting reads the existing state. If buffering is off, choose **Start replay** after checking the OBS scene. Use the OBS hotkey or **Save replay**. Keep the connection open for automatic import. Each completed save appears in **Clip library**, with the original audio tracks intact. Only video files inside the selected folder qualify. Clips stay at the OBS path, so keep those files.

**Edit latest** opens one clip. Ctrl-click several of the last 50 saves, then choose **Edit selected** to start a sequence in capture order. Incoming saves leave the editor alone. Use **Audio** for game and mic lanes. Choose **Stop replay** to stop the OBS buffer. **Disconnect** and closing Game Clip Master leave OBS as it is. Saves made while disconnected can be opened via **Import video**.

The FPS and frame time come from [OBS GetStats](https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md#getstats). Render and output skip percentages use the last interval with an increasing total. They describe OBS globally. They cannot measure the game's FPS or input latency. Test the same scene before and during a busy encounter. If render skips rise, give OBS GPU headroom by capping game FPS. If output skips rise, try a faster encoder preset, smaller output or lower FPS. Confirm the result by reviewing the saved file.

## Save League plays automatically

1. In **Game events**, enable League of Legends and choose Elimination, Assist or Failure. Use **Enable League scores** on Capture or in OBS Replay. This [one-time setup](compatibility.md#optional-league-player-scores) requests Riot’s public certificate.
2. Start the OBS buffer yourself. Verify the scene, audio and replay length. Set **after play** to 0–10 seconds, then select **Auto-save League** and confirm. Four seconds is the default. Choose a buffer long enough to include the lead-in and delay.
3. Keep the match focused. OpenCLIP checks the foreground window and your local player counters on a worker. This mode reads no game pixels, runs no second encoder and uses no OCR. Victory banners, activity suggestions and other games need the built-in auto capture.
4. Score changes close together share a replay. Extra events may extend the delay by up to four seconds. Switching away or losing the score connection cancels a pending automatic request. On return a new baseline prevents replaying old kills. A late or busy OBS save may miss a play.
5. Use the tray’s **Stop OBS auto-save** to disarm and leave OBS running. Open the app to review clips. **Stop replay** also stops the OBS buffer. Disconnecting disarms the watcher.

OBS determines the entire replay contents, including any pre-match footage. OpenCLIP cannot verify the OBS scene. Use a game-only scene. The editor estimates the first score marker from the elapsed time before requesting the save. A save event contains no request ID, so avoid simultaneously pressing the OBS hotkey. A shorter-than-expected video may be imported without a score label.

## Other options

For automatic saves based on preinstalled local models or motion use **Instant replay**. For specific supported games, use **Enable auto capture**. These capture paths are disabled while the OBS connection is open. Stop OBS buffering before switching recorders to avoid running both.

If an OBS save is missing, check the recording path, free space and Replay Buffer in OBS. A successful save request is only a request. Import waits for the OBS ReplayBufferSaved event and a readable video. Disconnect and reconnect if you change profiles or recording folders.
