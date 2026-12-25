# From an extracted Windows kit. Creates a per-folder environment without the package index.
[CmdletBinding()]
param([string]$Python)
$ErrorActionPreference = 'Stop'
$env:OPENVINO_TELEMETRY_OPTOUT = '1'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $hashes = Get-Content -Raw -LiteralPath 'wheels.json' | ConvertFrom-Json
    $wheels = @(Get-ChildItem -LiteralPath 'wheels' -File -Force)
    if (!$wheels.Count -or $wheels.Count -ne $hashes.Count) { throw 'Incomplete wheel set.' }
    foreach ($file in $wheels) {
        $expected = @($hashes | Where-Object { $_.Name -eq $file.Name })
        if ($file.Extension -ne '.whl' -or $expected.Count -ne 1 -or
            (Get-FileHash -LiteralPath $file.FullName).Hash -ne $expected[0].SHA256) {
            throw "Unexpected or damaged wheel $($file.Name)"
        }
    }
    if (Test-Path -LiteralPath '.venv-gcm') { throw 'Extract into a fresh folder before installation.' }
    if ($Python) { & $Python -m venv .venv-gcm }
    else { & py -3.12 -m venv .venv-gcm }
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 x64 with Tcl/Tk and the py launcher.' }
    $py = '.\.venv-gcm\Scripts\python.exe'
    $version = & $py -I -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
    if ($LASTEXITCODE -ne 0 -or !$version) { throw 'Missing kit version. Extract a fresh kit.' }
    & $py -m pip --isolated install --no-index --no-cache-dir --find-links wheels "game-clip-master[capture-win,inspect,openvino,desktop]==$version"
    if ($LASTEXITCODE -ne 0) { throw 'Offline installation failed.' }
    & $py -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Invalid dependencies.' }
    & $py -c 'import tkinter, game_clip_master.desktop, game_clip_master.ui.main, onnx, winrt.windows.media.ocr'
    if ($LASTEXITCODE -ne 0) { throw 'Desktop or inspector import failed.' }
    & $py -c 'from game_clip_master.cinema import bridge_path; print(bridge_path())'
    if ($LASTEXITCODE -ne 0) { throw 'The Studio helper is missing from this kit.' }
    foreach ($file in @('core.py','cinematic.py','director.py','profiles.py','vision_companion.py')) {
        if (!(Test-Path -LiteralPath (Join-Path 'studio' $file))) { throw "Missing Studio module $file" }
    }
    & $py -m game_clip_master doctor --require-media
    if ($LASTEXITCODE -ne 0) {
        throw 'Wheels installed. Fix the media tools, then retry .\.venv-gcm\Scripts\gcm.exe doctor --require-media in a new terminal.'
    }
    Write-Host 'Desktop and media check passed. Launch Game-Clip-Master.cmd.'
} finally { Pop-Location }
