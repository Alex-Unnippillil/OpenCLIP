# Stage without ambient site-packages, then test the actual installer and Start menu entry.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Kit,
      [Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$kitPath = (Resolve-Path -LiteralPath $Kit).Path
$build = (Get-Content (Join-Path $kitPath 'build.json') -Raw | ConvertFrom-Json).sha
if ($build -notmatch '^[0-9a-f]{40}$') { throw 'Expected a CI build receipt' }
$id = $build.Substring(0,12)
$iscc = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
if (!(Test-Path $iscc)) { $iscc = (Get-Command iscc.exe).Source }
$work = Join-Path $env:RUNNER_TEMP ("windows-" + [guid]::NewGuid().ToString('N').Substring(0,7))
$stage = Join-Path $work 'payload'
$test = Join-Path $work ('Trial install ' + [char]0x00E9)
New-Item -Path $work -ItemType Directory | Out-Null
New-Item -Path $Destination -ItemType Directory | Out-Null
python -I "$PSScriptRoot\windows_runtime.py" stage $kitPath $stage
if ($LASTEXITCODE) { throw 'Could not stage the Windows application' }
& $iscc '/Qp' "/DStage=$stage" "/DBuild=$id" "/O$Destination" "$PSScriptRoot\Windows.iss"
if ($LASTEXITCODE) { throw "Inno Setup failed with $LASTEXITCODE" }
$installer = Join-Path $Destination 'OpenCLIP-Setup-x64.exe'
# Exercise the same path as a user with neither Python nor FFmpeg installed.
$env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
$setup = Start-Process -FilePath $installer -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=""$test"" /LOG=""$work\install.log""" -Wait -PassThru
if ($setup.ExitCode -or !(Test-Path "$test\installed.json")) {
    Get-Content "$work\install.log" -Tail 32 -ErrorAction SilentlyContinue
    Get-Content "$test\setup.log" -Tail 32 -ErrorAction SilentlyContinue
    throw "Installer failed with $($setup.ExitCode)"
}
foreach ($mediaTool in 'ffmpeg.exe','ffprobe.exe') {
    if (!(Test-Path "$test\bin\$mediaTool")) { throw "Missing private media tool $mediaTool" }
}
Write-Host "Verified private media tools without system Python or FFmpeg on PATH"
$shell = New-Object -ComObject WScript.Shell
$programs = [Environment]::GetFolderPath('Programs')
$env:QT_QPA_PLATFORM = 'windows'
foreach ($name in 'Game Clip Master','Game Clip Master - Safe mode','Game Clip Master - Restore original') {
    $link = $shell.CreateShortcut((Join-Path $programs "$name.lnk"))
    if ($link.TargetPath -ne "$test\.venv-gcm\Scripts\pythonw.exe") { throw "Broken shortcut $name" }
    $process = Start-Process -FilePath $link.TargetPath -WorkingDirectory $link.WorkingDirectory -ArgumentList ($link.Arguments + ' --smoke') -PassThru
    if (!$process.WaitForExit(120000)) { throw "Desktop timeout in $name" }
    if ($process.ExitCode -or !(Test-Path "$test\smoke.json")) {
        Get-Content "$test\startup.log" -Tail 30 -ErrorAction SilentlyContinue
        throw "Installed desktop failed in $name"
    }
    Write-Host "$name Windows desktop verified $(Get-Content "$test\smoke.json" -Raw)"
    Remove-Item -LiteralPath "$test\smoke.json"
}
$hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  OpenCLIP-Setup-x64.exe" | Set-Content "$installer.sha256" -Encoding ascii
Write-Host "Installer verified $hash"
