# Explicit, online provisioning for an existing kit or source installation.
[CmdletBinding()]
param(
    [ValidateSet('cpu','cuda')][string]$Device = 'cpu',
    [ValidateSet('mobileclip2','openclip')][string]$Model = 'mobileclip2'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv-gcm\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Install Game Clip Master first.' }
$env:OPENVINO_TELEMETRY_OPTOUT = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
function Invoke-SearchPython {
    param([string[]]$Arguments)
    & $python @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'Search setup stopped. Review the output above.' }
}

Write-Host "Setting up $Model for $Device. This downloads Python packages and model weights."
$installed = & $python -c "import importlib.util; print('yes' if importlib.util.find_spec('torch') else 'no')"
if ($LASTEXITCODE -ne 0) { throw 'Cannot check the Python installation.' }
if ($installed -eq 'no') {
    $build = if ($Device -eq 'cuda') { 'cu132' } else { 'cpu' }
    Invoke-SearchPython -Arguments @('-m','pip','install','--index-url',"https://download.pytorch.org/whl/$build",
        "torch==2.15.0+$build","torchvision==0.29.2+$build")
}
# Preserve an existing CUDA installation when provisioning an additional checkpoint.
Invoke-SearchPython -Arguments @('-m','pip','install','open_clip_torch>=4.2.1,<5')
Invoke-SearchPython -Arguments @('-m','pip','check')
if ($Device -eq 'cuda') {
    Invoke-SearchPython -Arguments @('-m','game_clip_master','doctor','--require-target')
}
$prepare = @('-m','game_clip_master','prepare-model','--model',$Model)
if ($Model -eq 'mobileclip2') {
    # timm/MobileCLIP2-S0-OpenCLIP, open_clip_model.safetensors
    $prepare += @('--sha256','ab91a1a0c4330d6b1913e24d5035dfdea15423316aaec649610c6b1c6ddd0e95')
}
Invoke-SearchPython -Arguments $prepare
Invoke-SearchPython -Arguments @('-m','game_clip_master','models','--verify')
Write-Host "Ready. Reopen the desktop, choose $Device in Settings and use Editor > Find highlights."
