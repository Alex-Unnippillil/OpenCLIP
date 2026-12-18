# No Lenovo installation, GPU, network, audio or screen required.
$ErrorActionPreference = 'Stop'
$tools = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools'
foreach ($script in (Get-ChildItem $tools -Filter '*.ps1')) {
    $parseErrors = $null
    $tokens = $null
    [void][Management.Automation.Language.Parser]::ParseFile(
        $script.FullName, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count) { throw ($parseErrors | Out-String) }
}
$scratch = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
[void](New-Item -ItemType Directory -Path $scratch)
$fixture = Join-Path $scratch 'synthetic installation'
[void](New-Item -ItemType Directory -Path $fixture)
$inputFile = Join-Path $fixture 'dummy.onnx'
[IO.File]::WriteAllText($inputFile,'synthetic')
$original = (Get-FileHash $inputFile).Hash
$output = Join-Path $scratch 'report.json'
& (Join-Path $tools 'Inspect-LegionModels.ps1') -Roots $fixture -Output $output -HashModels -Format Both
$report = Get-Content $output -Raw | ConvertFrom-Json
if ($report.Files[0].SHA256 -ne $original) { throw 'Model hashing failed' }
if ((Import-Csv (Join-Path $scratch 'report.Files.csv')).SHA256 -ne $original) {
    throw 'Model CSV failed'
}
$failed = $false
try { & (Join-Path $tools 'Inspect-LegionModels.ps1') -Roots $fixture -Output $output }
catch { $failed = $true }
if (!$failed) { throw 'Unexpected report overwrite' }
foreach ($unsafe in @((Join-Path $fixture 'report.json'), '\\invalid.example\share\report.json')) {
    $rejected = $false
    try { & (Join-Path $tools 'Inspect-LegionModels.ps1') -Roots $fixture -Output $unsafe }
    catch { $rejected = $true }
    if (!$rejected) { throw 'Unsafe destination accepted' }
}
if (@(Get-ChildItem $fixture -Force).Count -ne 1) { throw 'Unexpected file in installation' }
& (Join-Path $tools 'Inspect-LegionGamingAI.ps1') -Roots $fixture -Output (
    Join-Path $scratch 'processes.json') -ProcessPattern '^NoSuchGameClipProcess$'
if ((Get-FileHash $inputFile).Hash -ne $original) { throw 'Source file changed' }

# Feed one explicit recording through the same executable and JSON path used for Studio.
$originalLocal = $env:LOCALAPPDATA
try {
    $env:LOCALAPPDATA = $scratch
    $sample = Join-Path $scratch 'demo recording.mp4'
    ffmpeg -v error -f lavfi -i 'testsrc2=size=96x64:rate=10:duration=2' -c:v libx264 $sample
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic video generation failed' }
    & (Join-Path $tools 'Scan-StudioRecording.ps1') -Source $sample -MarkAt 1
    $outputs = @(Get-ChildItem (Join-Path $scratch 'OpenCLIP-Gaming-Studio\exports') -Filter '*.mp4')
    if ($outputs.Count -ne 1) { throw 'Studio export handoff failed' }
} finally { $env:LOCALAPPDATA = $originalLocal }
