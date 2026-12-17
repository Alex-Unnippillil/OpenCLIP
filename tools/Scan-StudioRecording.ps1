# Opt-in handoff using only the engine CLI, an individual source file and JSON.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Source,
    [ValidateSet('motion','openclip','mobileclip2','openvino')][string]$Vision = 'motion',
    [ValidateSet('cpu','cuda')][string]$Device = 'cuda',
    [string]$Bundle,
    [ValidateSet('16:9','9:16')][string]$Ratio = '16:9',
    [double]$MarkAt = -1
)
$ErrorActionPreference = 'Stop'
$engine = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv-gcm\Scripts\gcm.exe'
if (!(Test-Path -LiteralPath $engine)) { throw 'Run tools\Install-GCM.ps1 first.' }
$arguments = @('scan-file',$Source,'--vision',$Vision,'--device',$Device,'--ratio',$Ratio,'--audio')
if ($Vision -eq 'openvino') {
    if (!$Bundle) { throw 'Supply the local OpenVINO bundle directory.' }
    $arguments += @('--bundle',$Bundle)
}
if ($MarkAt -ge 0) {
    $arguments += @('--mark-at',$MarkAt.ToString([Globalization.CultureInfo]::InvariantCulture))
}
$scan = & $engine @arguments
if ($LASTEXITCODE -ne 0) { throw 'Scan failed.' }
$plan = ($scan -join [Environment]::NewLine) | ConvertFrom-Json
if (!$plan.edl) { Write-Host 'No highlights detected. Try -MarkAt with a time in seconds.'; return }
$library = Join-Path $env:LOCALAPPDATA 'OpenCLIP-Gaming-Studio\exports'
$destination = Join-Path $library ("gcm-" + $plan.session + ".mp4")
& $engine render-edl $plan.edl $destination
if ($LASTEXITCODE -ne 0) { throw 'Render failed.' }
