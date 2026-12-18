# Compile using Microsoft's x64 C++ toolchain and exercise Setup without touching the user's Start menu.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Kit)
$ErrorActionPreference = 'Stop'
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'Install the MSVC x64 C++ build tools with a Windows SDK.' }
$sha = $env:GITHUB_SHA
if (!$sha -or $sha -notmatch '^[a-f0-9]{40}$' -or $env:GITHUB_REPOSITORY -ne 'Alex-Unnippillil/OpenCLIP') { $sha = 'local' }
@{sha=$sha} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Kit 'build.json') -Encoding UTF8
$work = Join-Path ([IO.Path]::GetTempPath()) ('gcm-setup-' + [guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $work)
Push-Location $work
try {
    $id = if ($sha -eq 'local') { 'local-' + [guid]::NewGuid().ToString('N').Substring(0,12) } else { $sha.Substring(0,12) }
    ('#define GCM_BUILD_ID L"' + $id + '"') | Set-Content 'build.h' -Encoding ASCII
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'setup.cpp') -Destination 'setup.cpp'
    $env:GCM_VC_ENV = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
    @'
@echo off
call "%GCM_VC_ENV%"
if errorlevel 1 exit /b 1
cl.exe /nologo /std:c++17 /EHsc /W4 /O2 /MT /FIbuild.h /DUNICODE /D_UNICODE setup.cpp /link /out:Setup.exe ole32.lib shell32.lib advapi32.lib uuid.lib
'@ | Set-Content 'compile.cmd' -Encoding ASCII
    & .\compile.cmd
    if ($LASTEXITCODE -ne 0) { throw 'Native setup build failed.' }
    $exe = Join-Path $Kit 'Setup.exe'
    Copy-Item -LiteralPath 'Setup.exe' -Destination $exe
    & $exe --smoke (Get-Command python).Source (Join-Path $work 'managed install')
    if ($LASTEXITCODE -ne 0) { throw 'Native setup smoke test failed.' }
    $acceptance = Join-Path (Split-Path -Parent $PSScriptRoot) 'tests\managed_update_smoke.py'
    & python -I $acceptance (Join-Path (Join-Path $work 'managed install') $id)
    if ($LASTEXITCODE -ne 0) { throw 'Managed update smoke test failed.' }
} finally {
    Pop-Location
    Remove-Item -LiteralPath $work -Recurse -Force
}
