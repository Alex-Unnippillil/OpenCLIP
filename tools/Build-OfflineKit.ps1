# Build on x64 Windows using Python 3.12. No recordings or models.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$kit = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $kit) { throw 'Choose an unused output directory.' }
$wheels = Join-Path $kit 'wheels'
$helpers = Join-Path $kit 'tools'
[void](New-Item -Path $wheels -ItemType Directory)
[void](New-Item -Path $helpers -ItemType Directory)
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python -m pip wheel --wheel-dir $wheels '.[capture-win,inspect,openvino,desktop]'
    if ($LASTEXITCODE -ne 0) { throw 'Failed to build offline wheels.' }
    Copy-Item -LiteralPath 'Game-Clip-Master.cmd','README.md','LICENSE','NOTICE','THIRD_PARTY_NOTICES.txt','pyproject.toml' -Destination $kit
    Copy-Item -LiteralPath 'docs' -Destination $kit -Recurse
    # Keep Studio modules separate from the Apache-licensed package. No ML stack is imported by the helper.
    $studio = Join-Path $kit 'studio'
    [void](New-Item -Path $studio -ItemType Directory)
    foreach ($module in @('core.py','cinematic.py','director.py','profiles.py','vision_companion.py')) {
        Copy-Item -LiteralPath (Join-Path 'studio' $module) -Destination $studio
    }
    foreach ($file in @('setup_windows.py','launch_windows.py','windows_check.py','studio_bridge.py','Enable-SearchAI.ps1','Enable-Captions.ps1','Install-Offline.ps1','Inventory.ps1','Inspect-LegionGamingAI.ps1',
                          'Inspect-LegionModels.ps1','inspect_onnx.py','Scan-StudioRecording.ps1','doctor.py')) {
        Copy-Item -LiteralPath (Join-Path 'tools' $file) -Destination $helpers
    }
    $hashes = foreach ($file in Get-ChildItem -LiteralPath $wheels -File) {
        if ($file.Extension -ne '.whl') { throw 'Offline kits require wheel distributions.' }
        [pscustomobject]@{Name=$file.Name; SHA256=(Get-FileHash -LiteralPath $file.FullName).Hash}
    }
    $hashes | ConvertTo-Json | Set-Content -Path (Join-Path $kit 'wheels.json') -Encoding UTF8
    & (Join-Path $PSScriptRoot 'Build-Setup.ps1') -Kit $kit
} finally { Pop-Location }
