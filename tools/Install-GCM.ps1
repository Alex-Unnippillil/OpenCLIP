# Run from a cloned checkout. Never activate or install into Studio's environment.
[CmdletBinding()]
param(
    [switch]$Cuda,
    [switch]$OpenVINO,
    [switch]$Dev,
    [ValidateSet('none','cpu','gpu','openvino')][string]$Runtime = 'none',
    [ValidateSet('3.11','3.12','3.13')][string]$PythonVersion = '3.12'
)
$ErrorActionPreference = 'Stop'
$env:OPENVINO_TELEMETRY_OPTOUT = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv-gcm\Scripts\python.exe'
function Invoke-GcmPython {
    param([string[]]$Arguments)
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'GCM installation or verification failed.' }
}
Push-Location $root
try {
    if (!(Test-Path -LiteralPath $python)) {
        & py "-$PythonVersion" -m venv .venv-gcm
        if ($LASTEXITCODE -ne 0) { throw "Install Python $PythonVersion x64 with the py launcher." }
    }
    $guard = @'
import importlib.metadata as md, sys, struct
if struct.calcsize('P') != 8:
    sys.exit('Install x64 Python and recreate the virtual environment.')
names = {'onnxruntime', 'onnxruntime-gpu', 'onnxruntime-openvino'}
active = {dist.name.lower().replace('_', '-') for dist in md.distributions()} & names
requested = dict(cpu='onnxruntime', gpu='onnxruntime-gpu', openvino='onnxruntime-openvino').get(sys.argv[1])
if len(active)>1 or (requested and active and requested not in active):
    sys.exit('Conflicting ORT distributions. Use a fresh virtual environment.')
if not (3,11) <= sys.version_info[:2] < (3,14):
    sys.exit('Python 3.11 to 3.13 is required.')
'@
    Invoke-GcmPython -Arguments @('-c', $guard, $Runtime)
    $extras = @('capture-win','inspect','desktop')
    if ($Cuda) {
        Invoke-GcmPython -Arguments @('-m','pip','install','--index-url','https://download.pytorch.org/whl/cu132',
            'torch==2.15.0+cu132','torchvision==0.29.2+cu132')
        $extras += 'cuda'
    }
    if ($OpenVINO) { $extras += 'openvino' }
    if ($Dev) { $extras += 'dev' }
    if ($Runtime -ne 'none') { $extras += "ort-$Runtime" }
    Invoke-GcmPython -Arguments @('-m','pip','install','-e',(".[" + ($extras -join ',') + "]"))
    Invoke-GcmPython -Arguments @('-m','pip','check')
    Invoke-GcmPython -Arguments @('-c','import game_clip_master.ui.main, PySide6.QtMultimedia')
    $health = @('-m','game_clip_master','doctor','--require-media')
    if ($Cuda) { $health += '--require-target' }
    Invoke-GcmPython -Arguments $health
    Write-Host 'Desktop and media check passed. Launch Game-Clip-Master.cmd.'
} finally { Pop-Location }
