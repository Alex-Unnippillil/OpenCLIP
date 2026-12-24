# Game Clip Master on Windows 11

Make a ten-second MP4 from the built-in Skyline demo, then use the same steps on a recording you own. You need a Windows 11 x64 PC, a writable local folder and room for both source and export. The first edit needs no game, model weights, microphone, screen capture, OBS or GPU setup.

[Install](#1-install-one-build) · [Check the desktop](#2-check-the-desktop) · [Edit the demo](#3-make-your-first-edit) · [Export](#4-save-reopen-and-export) · [Record or import](#5-use-your-own-footage) · [Troubleshooting](#if-something-goes-wrong) · [Keyboard controls](editor.md#review-and-trim)

## 1. Install one build

**To try the changes in [pull request #2](https://github.com/Alex-Unnippillil/OpenCLIP/pull/2), choose the review kit or source instructions below.** A standalone installer from a release built before the merge has the earlier interface. The optional Gaming Studio app has a [separate setup](../studio/README.md#install-and-start-windows-11).

### Review kit with the fixes

1. Sign in to GitHub. Open [Game Clip Master CI for the review branch](https://github.com/Alex-Unnippillil/OpenCLIP/actions/workflows/ci.yml?query=branch%3Aaudit%2Feditor-reliability). Match the latest commit on the pull request to a **successful** run. Open its **Summary**.
2. Under **Artifacts**, download **Game-Clip-Master-Windows-x64-Python312**. If it has expired, use the source instructions below. The separate Studio artifact has a different interface.
3. In File Explorer, right-click the ZIP and select **Extract All**. Use a new local folder, for example `%USERPROFILE%\GCM-Review`. Keep the **tools** and **wheels** folders beside **Setup.exe**. Do not run it inside the ZIP.
4. Stop any current recording, save your edit and close earlier Game Clip Master windows, including the tray app. Start **Setup.exe** from the extracted folder. This unsigned build requires a device that permits it. Leave organizational protections in place. Use an approved install method if Windows blocks it.
5. Allow the installer to finish. The kit includes Python packages. Setup can need internet to get Python 3.12 x64 with Tcl/Tk and FFmpeg with ffprobe. For an offline PC, [prepare both tools before installing from the extracted folder](windows.md#install-the-offline-kit).
6. Setup opens the app. For later launches, open **Game Clip Master** from Start. If you have several builds, close older instances first. Keep automatic updates off while reviewing a specific build.

### Published installer

Use this option for a released version. Check the commit on the [release page](https://github.com/Alex-Unnippillil/OpenCLIP/releases/latest) against the changes you need. Download **OpenCLIP-Setup-x64.exe** and its **.sha256** file. In PowerShell, open the folder containing the downloads and run the commands below.

```powershell
Get-FileHash .\OpenCLIP-Setup-x64.exe -Algorithm SHA256
Get-Content .\OpenCLIP-Setup-x64.exe.sha256
```

Compare all 64 hash characters, ignoring uppercase and lowercase. Stop if they differ. This checks the download against the published file. It does not certify the publisher. If allowed by your device policy, launch the unsigned installer. It includes its own Python and may download the media tools. Open **Game Clip Master** from Start. See [installation details and recovery](windows.md#windows-setup).

### Source checkout with the fixes

Use this route for development, an expired kit or a reproducible command-line check. Install Git and Python 3.12 x64 with the `py` launcher and Tcl/Tk. Open PowerShell in a writable parent folder. Use a fresh directory so you keep any previous checkout.

```powershell
git --version
py -3.12 -c "import struct, tkinter; print(8 * struct.calcsize('P'), tkinter.TkVersion)"
Get-Command ffmpeg,ffprobe
```

Expect Git's version, **64** followed by a Tk version, and two executable paths. If either media tool is missing, [install FFmpeg](windows.md#verify-the-media-tools) and reopen PowerShell. If you already have the media tools, continue here.

```powershell
git clone --branch audit/editor-reliability --single-branch https://github.com/Alex-Unnippillil/OpenCLIP.git OpenCLIP-review
Set-Location .\OpenCLIP-review
.\tools\Install-GCM.ps1
```

Wait for **Desktop and media check passed**. After this branch is merged and removed, use `main` in place of `audit/editor-reliability`. To check a specific revision, compare `git rev-parse HEAD` with the commit shown on GitHub. From the checkout root, launch the desktop.

```powershell
.\Game-Clip-Master.cmd
```

For future launches, double-click **Game-Clip-Master.cmd**. Leave `.venv-gcm` inside this checkout. Keep Studio in its own environment. If the system blocks a script, use an approved installation route. Do not disable the machine's script policy.

## 2. Check the desktop

1. In the review build choose **System → Test MP4 export**. The result should begin **MP4 check passed**. The app encodes a tiny silent H.264/AAC movie, inspects it, decodes it and removes the temporary files. This checks the media tools without touching a capture device. On an earlier release without this button, continue with the demo.
2. Choose **Customize** at the top. For easier reading try **High contrast**, a larger text size and a labelled sidebar. Select **Apply changes**. Scroll vertically on smaller windows. **Tab** and **Shift+Tab** move between controls. **Space** activates a focused button.
3. Under **Settings → Recording devices**, choose **Open library folder** to see the current location. Use **Change folder** if needed. Allow space for recordings, temporary previews and exports. A new location changes which library you see. Keep old recordings and their folders in place.
4. Leave optional models and score services off until your first export succeeds. For a first run on an RTX 5080, the same CPU check is useful. You can use NVENC later without installing PyTorch.

## 3. Make your first edit

1. Select **Capture → Try demo**. Wait for **Editor**. You should see **First light**, **Solar crossing** and **Night flight**. Each cut lasts four seconds.
2. Click the first cut. Press **K** to play and **K** to pause. Select **First light** again. Set **In** to `1` and **Out** to `3`. Choose **Apply** before changing selections. These are times in the original recording.
3. Keep the other two cuts unchanged. Your edit should now last **10 seconds**. To practise reordering, move the selected cut with **Ctrl+Down**, then restore it with **Ctrl+Z**.
4. Set **Frame** to **16:9**, **FPS** to **30** and **Size** to **720**. Open the codec button beside **Preview**, initially **H.264 · Auto**. Choose **H.264** and **CPU**, then **Apply settings**. The expected output is 1280 × 720.
5. Press **Ctrl+P** to render the entire sequence for review. Wait for **Sequence preview**, check both transitions and close the preview. Normal playback shows source footage. The rendered preview includes the chosen framing, style and mix at a lower resolution.

## 4. Save, reopen and export

1. Choose **Save a copy** (**Ctrl+Shift+S**). Use a new file such as `Skyline-edit.json` in Documents. This edit list refers to local files. It cannot play by itself.
2. Choose **Open edit** (**Ctrl+O**) and reopen that JSON. Check the first cut still spans seconds 1 to 3. If anything is missing, verify the source files remain at their original paths.
3. Choose **Export MP4** (**Ctrl+E**). Pick a new filename such as `Skyline-720p.mp4` in Videos. Wait for the completion message. **Stop** cancels a render.
4. Select **Play export** or **Show folder**. Watch the beginning and both cut boundaries. The finished ten-second MP4 is the file to share. Check every visible screen area and listen to the audio before sharing it.

**What to back up.** Close the app first. Keep the active library, source recordings, any added audio and named JSON edits together in your backup. The default data root is `%LOCALAPPDATA%\GameClipMaster`. The library uses `clips.sqlite3` and session folders. **Drafts** lists the ten most recent autosaves and opens their folder. Applied edits autosave after a short delay. A failed autosave keeps your changes open. Save a copy to another writable location before closing or changing projects.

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
| No **Test MP4 export** | Check the build. An earlier release can have the same version label. Match your kit to the review commit. |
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
