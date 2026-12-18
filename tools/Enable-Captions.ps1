# Explicit one-time online setup. Transcription itself only uses local files.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv-gcm\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Install Game Clip Master first.' }
$env:OPENVINO_TELEMETRY_OPTOUT = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'

function Invoke-CaptionPython {
    param([string[]]$Arguments)
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'Caption setup stopped. Review the output above.' }
}

# The voice activity detector requires CPU ONNX Runtime. Never install a second variant.
$guard = @'
from game_clip_master.doctor import require_single_runtime
if set(require_single_runtime()) - {'onnxruntime'}:
    raise SystemExit('This environment uses a different ONNX runtime. Use a fresh kit folder for captions.')
'@
Invoke-CaptionPython -Arguments @('-c', $guard)
Write-Host 'Installing local speech recognition and downloading the English Whisper model (78 MB).'
Invoke-CaptionPython -Arguments @('-m','pip','install','faster-whisper==1.2.1','onnxruntime>=1.32,<1.33')
Invoke-CaptionPython -Arguments @('-m','pip','check')
Invoke-CaptionPython -Arguments @('-m','game_clip_master','prepare-speech')
Write-Host 'Ready. Reopen the editor and select Captions > Transcribe.'
