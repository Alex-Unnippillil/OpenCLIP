# Inventory the current installation. No admin elevation, service actions or module loading.
[CmdletBinding()]
param(
    [string]$Output = (Join-Path $PWD 'LegionGamingAI-report.json'),
    [ValidateSet('Json','Csv','Both')][string]$Format = 'Json',
    [string[]]$Roots = @(),
    [string]$ProcessPattern = 'Legion|GamingAI|GAAgent|EditorAgent|ClipMaster|GameAssistant',
    [switch]$HashModels,
    [switch]$Signatures,
    [switch]$IncludeTCP
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Inventory.ps1')
$keys = @()
foreach ($view in @('Registry64','Registry32')) {
    $base = $null
    $key = $null
    try {
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
            [Microsoft.Win32.RegistryHive]::LocalMachine,[Microsoft.Win32.RegistryView]$view)
        $key = $base.OpenSubKey('Software\Lenovo\GamingAI\0', $false)
        if ($key) {
            $path = [string]$key.GetValue('InstallPath')
            $keys += [pscustomobject]@{ View=$view; InstallPath=$path }
            if ($path) { $Roots += [Environment]::ExpandEnvironmentVariables($path.Trim('"')) }
        }
    } catch {
        Write-Warning $_.Exception.Message
    } finally {
        if ($key) { $key.Dispose() }
        if ($base) { $base.Dispose() }
    }
}
$Roots = @($Roots | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Container) } |
    ForEach-Object { (Get-Item -LiteralPath $_).FullName } | Sort-Object -Unique)
$all = @(Get-CimInstance Win32_Process -Property @('Name','ProcessId','ParentProcessId','ExecutablePath'))
$parents = @(foreach ($p in $all) {
    $selected = $p.Name -match $ProcessPattern
    foreach ($root in $Roots) {
        $prefix = $root.TrimEnd('\') + '\'
        if ($p.ExecutablePath -and $p.ExecutablePath.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {
            $selected = $true
        }
    }
    if ($selected) { $p.ProcessId }
})
$modules = @()
$processes = @(foreach ($p in $all) {
    if ($p.ProcessId -notin $parents -and $p.ParentProcessId -notin $parents) { continue }
    $failure = $null
    try {
        foreach ($module in (Get-Process -Id $p.ProcessId -Module -ErrorAction Stop)) {
            $modules += [pscustomobject]@{
                ProcessId = $p.ProcessId
                ModuleName = $module.ModuleName
                FileName = $module.FileName
            }
        }
    } catch { $failure = $_.Exception.Message }
    [pscustomobject]@{
        Name = $p.Name
        ProcessId = $p.ProcessId
        ParentProcessId = $p.ParentProcessId
        ExecutablePath = $p.ExecutablePath
        ModuleError = $failure
    }
})
$connections = @()
if ($IncludeTCP -and $processes.Count) {
    try {
        $connections = @(Get-NetTCPConnection | Where-Object {
            $_.OwningProcess -in $processes.ProcessId
        } | Select-Object -Property @('OwningProcess','RemoteAddress','RemotePort','State'))
    } catch { Write-Warning 'TCP snapshot unavailable.' }
}
$report = [pscustomobject]@{
    CollectedUTC = (Get-Date).ToUniversalTime().ToString('o')
    Registry = $keys
    Roots = $Roots
    Processes = $processes
    Modules = $modules
    Files = @(Get-LegionFiles -Roots $Roots -HashModels:$HashModels -Signatures:$Signatures)
    TCP = $connections
}
Write-Inventory -Data $report -Output $Output -Format $Format
