# Inspect selected local folders without starting a process or loading model data.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string[]]$Roots,
    [string]$Output = (Join-Path $PWD 'LegionModels.json'),
    [ValidateSet('Json','Csv','Both')][string]$Format = 'Json',
    [switch]$HashModels,
    [switch]$Signatures
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Inventory.ps1')
$Roots = @(Resolve-InventoryRoots -Roots $Roots -Output $Output | Sort-Object -Unique)
if (!$Roots.Count) { throw 'No existing local installation folders were supplied.' }
$report = [pscustomobject]@{
    CollectedUTC = (Get-Date).ToUniversalTime().ToString('o')
    Roots = $Roots
    Files = @(Get-LegionFiles -Roots $Roots -HashModels:$HashModels -Signatures:$Signatures)
}
Write-Inventory -Data $report -Output $Output -Format $Format
