# Game Clip Master on Windows 11

Make a ten-second MP4 from the built-in Skyline demo, then use the same steps on a recording you own. You need a Windows 11 x64 PC, a writable local folder and room for both source and export. The first edit needs no game, model weights, microphone, screen capture, OBS or GPU setup.

[Install](#1-install-one-build) · [Check the desktop](#2-check-the-desktop) · [Edit the demo](#3-make-your-first-edit) · [Export](#4-save-reopen-and-export) · [Record or import](#5-use-your-own-footage) · [Troubleshooting](#if-something-goes-wrong) · [Keyboard controls](editor.md#review-and-trim)

## 1. Install one build

For most people, use the single Windows installer. The optional Gaming Studio app has a [separate setup](../studio/README.md#install-and-start-windows-11).

### Published installer

1. Save [OpenCLIP-Setup-x64.exe](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe) and the [matching SHA-256 file](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest/download/OpenCLIP-Setup-x64.exe.sha256) in the same folder. Use the same [release](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest) for both. You do not need a GitHub account, separate Python or a ZIP extractor.
2. Open that folder in File Explorer. Right-click the background, choose **Open in Terminal** and use PowerShell. Run the following check.

```powershell
$expected = ((Get-Content -Raw .\OpenCLIP-Setup-x64.exe.sha256).Trim() -split '\s+')[0]
$actual = (Get-FileHash .\OpenCLIP-Setup-x64.exe -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw 'Checksum mismatch. Stop and download both files again.' }
Write-Output 'Installer checksum matches'
```

3. Continue only if the checksum matches. The installer is unsigned. A matching checksum checks file integrity. Follow your device policy and leave organizational protections in place.
4. Stop capture, back up named edits and close old Game Clip Master windows, including the tray app. Double-click **OpenCLIP-Setup-x64.exe**. It installs a private Python runtime and the desktop for your Windows account. Allow internet access for setup if FFmpeg or ffprobe is missing or incompatible.
5. Select **Open Game Clip Master** when setup finishes. Use **Start → Game Clip Master** next time. Check for version **0.13.0** or later in the default sidebar. If an older shortcut opens, see [installation and recovery](windows.md#windows-setup). Continue to [step 2](#2-check-the-desktop).

### Standalone installer for a preview

Use this route to test the latest changes in [pull request 3](https://github.com/Alex-Unnippillil/OpenCLIP/pull/3). Each build has its own checksum, even when the version label stays the same.

1. Sign in to GitHub. Follow the **Windows preview installer ZIP** link under **Latest build** in the pull request. If the link has expired, use a successful **Game Clip Master CI** run for the same commit and select **OpenCLIP-Windows-Setup** under **Artifacts** while available.
2. Choose **Extract All**. In the extracted folder, verify the EXE against the included checksum using the [PowerShell check above](#published-installer). Compare the result with the value in the pull request for that build.
3. Back up your library and close the current app, including the tray icon. Run **OpenCLIP-Setup-x64.exe** if your device policy permits unsigned software. Select **Open Game Clip Master**. Check for **0.13.1a1**, leave automatic updates off and follow the [preview walkthrough](editor.md#combine-recordings-in-the-preview-build).

### Windows kit

For offline installation, [prepare Python and the media tools](windows.md#install-the-offline-kit) in advance. For a candidate build, sign in to GitHub, open a successful [Game Clip Master CI run](https://github.com/Alex-Unnippillil/OpenCLIP/actions/workflows/ci.yml) and confirm its commit. In **Artifacts**, select **Game-Clip-Master-Windows-x64-Python312**. Use **Extract All** to an empty writable folder. Keep the tools and wheels beside **Setup.exe**, then run it from the extracted folder. The kit can need internet to install prerequisites. Leave automatic updates off while verifying a specific build.

### Source checkout

Use this route for development or a repeatable command-line check. Install Git and Python 3.12 x64 with the `py` launcher and Tcl/Tk. Open PowerShell in a writable parent folder. Use a fresh directory so you keep any previous checkout.

```powershell
git --version
py -3.12 -c "import struct, tkinter; print(8 * struct.calcsize('P'), tkinter.TkVersion)"
Get-Command ffmpeg,ffprobe
```

Expect Git's version, **64** followed by a Tk version, and two executable paths. If either media tool is missing, [install FFmpeg](windows.md#verify-the-media-tools) and reopen PowerShell. If you already have the media tools, continue here.

```powershell
git clone https://github.com/Alex-Unnippillil/OpenCLIP.git
Set-Location .\OpenCLIP
.\tools\Install-GCM.ps1
```

Wait for **Desktop and media check passed**. To check a specific revision, compare `git rev-parse HEAD` with the commit shown on GitHub. From the checkout root, launch the desktop.

```powershell
.\Game-Clip-Master.cmd
```

For future launches, double-click **Game-Clip-Master.cmd**. Leave `.venv-gcm` inside this checkout. Keep Studio in its own environment. If the system blocks a script, use an approved installation route. Do not disable the machine's script policy.

## 2. Check the desktop

1. Choose **Capture → Check this PC**. The System page opens. Wait for **MP4 passed** and an encoder name. A CPU result is fine. The test creates, inspects, decodes and deletes a temporary silent H.264/AAC movie. It also tries the encoders at 1080p30 and runs a small calculation on detected OpenVINO devices. Scroll below **Export performance** for separate results. No screen or microphone input is used. For a quicker repeat check, use **System → Test MP4 export**.
2. Choose **Customize** at the top. For easier reading try **High contrast**, a larger text size and a labelled sidebar. Select **Apply changes**. Scroll vertically on smaller windows. **Tab** and **Shift+Tab** move between controls. **Space** activates a focused button.
3. Under **Settings → Recording devices**, choose **Open library folder** to see the current location. Use **Change folder** if needed. Allow space for recordings, temporary previews and exports. A new location changes which library you see. Keep old recordings and their folders in place.
4. Leave optional models and score services off until your first export succeeds. For a first run on an RTX 5080, the same CPU check is useful. You can use NVENC later without installing PyTorch.

## 3. Make your first edit

1. Select **Capture → Try demo**. Wait for **Editor**. You should see **First light**, **Solar crossing** and **Night flight**. Each cut lasts four seconds.
2. Click the first cut. Press **K** to play and **K** to pause. Select **First light** again. Set **In** to `1` and **Out** to `3`. Choose **Apply** to see the new length immediately. These are times in the original recording. Switching cuts, previewing or exporting also applies valid points. To cancel a pending trim, press **Esc** in either field.
3. Keep the other two cuts unchanged. Your edit should now last **10 seconds**. To practise reordering, move the selected cut with **Ctrl+Down**, then restore it with **Ctrl+Z**.
4. Set **Frame** to **16:9**, **FPS** to **30** and **Size** to **720**. Open the codec button beside **Preview**, initially **H.264 · Auto**. Choose **H.264** and **CPU**, then **Apply settings**. The expected output is 1280 × 720.
5. Press **Ctrl+P** to render the entire sequence for review. Wait for **Sequence preview**, check both transitions and close the preview. Normal playback shows source footage. The rendered preview includes the chosen framing, style and mix at a lower resolution.

## 4. Save, reopen and export

1. Choose **Save a copy** (**Ctrl+S** or **Ctrl+Shift+S**). Use a new file such as `Skyline-edit.json` in Documents. This edit list refers to local files. It cannot play by itself.
2. Choose **Open edit** (**Ctrl+O**) and reopen that JSON. Check the first cut still spans seconds 1 to 3. If anything is missing, verify the source files remain at their original paths.
3. Choose **Export MP4** (**Ctrl+E**). Pick a new filename such as `Skyline-720p.mp4` in Videos. Wait for the completion message. **Stop** cancels a render.
4. Select **Play export** or **Show folder**. Watch the beginning and both cut boundaries. The finished ten-second MP4 is the file to share. Check every visible screen area and listen to the audio before sharing it.

**What to back up.** Close the app first. Keep the active library, source recordings, any added audio and named JSON edits together in your backup. The default data root is `%LOCALAPPDATA%\GameClipMaster`. The library uses `clips.sqlite3` and session folders. **Capture → Resume draft** opens the newest usable autosave in this library. In 0.13.0, **Editor → Drafts** lists up to ten usable drafts and opens the drafts folder. Restore moved recordings to their original paths first. In the preview, [search the complete list and reconnect missing recordings](editor.md#restore-an-edit-after-moving-videos). Switching libraries keeps existing files in place and sends the next edit to the new drafts folder. Applied edits autosave after a short delay. A failed autosave keeps your changes open. Save a copy to another writable location before closing or changing projects.

## 5. Use your own footage

| What you want | Where to start | What to expect |
| --- | --- | --- |
| Edit an existing file | **Import video → Edit full recording** | The full recording opens. Trim as above. **Add video** appends another source. |
| Select promising moments | **Import video → Auto highlights** | Review activity suggestions. **Ctrl+Z** restores the full edit after selection. Motion can include menus. |
| Keep a continuous recording | **Capture → Record** | The selected monitor is recorded, including other windows. Choose **Stop** when finished. |
| Keep the last few seconds | **Capture → Instant replay → Start buffering** | Use **Save moment** or **Ctrl+Alt+F8**. Stop to finish. Unmarked footage rolls out of the buffer. |
| Keep plays from a specific game | **Game events**, then **Capture → Enable auto capture** | Confirm the correct game and window. Switching away finishes a session. **Stop** disarms the watcher. [Detection limits](compatibility.md) |
| Already record with OBS | [Capture → OBS Replay](obs.md) | Configure the scene and audio in OBS. Select saved replays in the app. Avoid running two recorders. |

**Before recording.** Close private windows and notifications. In **Settings → Recording devices**, select the monitor, starting at zero. Choose **Test screen capture** and confirm the short silent test. This uses your real screen. Audio starts off. If needed, choose **Find inputs**, select the intended input, make a short test recording and listen back. Confirm **Stop** in the window or **Stop capture** from the tray before leaving.

**For a vertical clip.** Choose **9:16**. In **MP4 settings**, select **Full frame with blurred background** to retain the scoreboard, or use **Track** to follow a subject. Recheck **Preview**. At Size 720 the result is 720 × 1280. Use [Audio](editor.md#audio-mixer) to check multitrack material. **Copy original to MP4** retains all compatible audio tracks and skips edits.

**When ready for acceleration.** Try **Auto** in MP4 settings and compare **System → Test export speed** on the same settings. If a driver or hardware encoder fails, return to **H.264 · CPU**. The [optional model and hardware guide](windows.md#provision-the-engine) covers separate CUDA, OpenVINO and ONNX Runtime paths. [Captions](editor.md#captions), [automatic cuts](cut-tools.md), [event profiles](compatibility.md) and [local generation](editor.md#local-generation-setup) have their own setup and limitations.

## If something goes wrong

| Symptom | What to do next |
| --- | --- |
| No **Check this PC** | Close older builds and open the 0.13.0 or newer shortcut. Check **System** if you changed your startup page. |
| A draft seems missing | Confirm the library path and restore moved recordings to their original locations. Try **Editor → Open edit** for a named JSON file. |
| A trim prevents switching cuts | Set Out at least one frame after In and within the recording, or focus a time field and press **Esc**. |
| Setup stops or the app closes | Check the [startup log and safe mode](windows.md#if-the-desktop-fails-to-open). A manually installed kit needs a fresh extraction if its environment was only partially installed. |
| Media check fails | Read the result under **System**. Check both media tools, H.264 and AAC support, a writable temporary folder and free space. Reopen the app after a PATH change. |
| PowerShell shows command information instead of a scan | Use the full path to `gcm.exe`. The bare name `gcm` is a PowerShell alias. |
| `target_ready` is false | This is the separate RTX/CUDA configuration check. Use `media_check.passed` for the ordinary editor. |
| Controls are hard to reach | Use **Customize** and scroll the page. Try the [keyboard shortcuts](editor.md#review-and-trim). **F6** focuses the latest status for selection and copying. |
| A recording looks black or stutters | Verify the monitor, try **DXCam** or **Windows Capture**, and test 720p at 30 fps. Try OBS for incompatible games. [Performance guide](performance.md) |
| No sound or the wrong input | Confirm the recording input, player mute and **Audio** mix. Recording audio must be enabled before the session. Muting preview does not mute export. |
| No highlights | Check **Clip library**, the focused game and enabled events. Make a manual mark and verify the hotkey is available. A detector can legitimately return zero events. |
| A trim, save or export fails | Finish writing the source file. Apply a wider interval inside its duration. Choose a new writable filename, allow room for temporary files and retry H.264 on CPU. |
| A saved edit cannot find a recording | Restore the recording at its original path. Preserve the JSON and your backup. Import the moved source as a new edit if necessary. |

For a support request, open **System → Diagnostics** with **Ctrl+Shift+D**. Include the build commit, Windows version, action and exact error. Remove personal paths, account details and private footage. Never include an OBS password.

## Optional command-line check

Run in the root of a source checkout or a manually installed kit. It creates a new temporary directory and uses synthetic video. The first command prints the media check. Continue only if it passed.

```powershell
$gcm = ".\.venv-gcm\Scripts\gcm.exe"
& $gcm doctor --require-media
if ($LASTEXITCODE -ne 0) { throw "Repair the media tools before continuing." }
$demo = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $demo | Out-Null
ffmpeg -v error -f lavfi -i "testsrc2=size=640x360:rate=30:duration=6" -c:v libx264 "$demo\game.mp4"
if ($LASTEXITCODE -ne 0) { throw "Could not create the test video." }
$scan = & $gcm scan-file "$demo\game.mp4" --threshold 1 --mark-at 3 --pre 2 --post 2 --ratio 9:16 --home $demo | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$scan.edl) { throw "No edit list was created." }
& $gcm render-edl $scan.edl "$demo\vertical.mp4" --short-side 720 --encode-on cpu --home $demo
if ($LASTEXITCODE -ne 0) { throw "Render failed. Check the error above." }
ffprobe -v error -show_entries stream=width,height,avg_frame_rate,duration,nb_frames "$demo\vertical.mp4"
Write-Output $demo
```

Expect **720 × 1280**, **30/1**, **4 seconds** and **120 frames**. The mark at 3 seconds keeps seconds 1 through 5. The final line gives the temporary folder. Close any players before removing that test folder when you are done.
