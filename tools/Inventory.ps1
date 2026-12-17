# Shared read-only collectors. Only Write-Report creates a file, always with CreateNew.
function Get-LegionFiles {
    param([string[]]$Roots, [switch]$HashModels, [switch]$Signatures)
    $models = @('.onnx','.xml','.bin','.safetensors','.pt','.pth','.tflite','.engine',
                '.plan','.gguf','.ckpt','.pb','.weights','.param','.ncnn')
    $binaries = @('.dll','.exe','.pyd')
    $extensions = $models + $binaries + @('.dat','.json','.zip','.7z','.pak')
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $seen = @{}
    foreach ($root in $Roots) {
        if ($root -and (Test-Path -LiteralPath $root -PathType Container)) {
            $pending.Push((Get-Item -LiteralPath $root).FullName)
        }
    }
    while ($pending.Count) {
        $base = $pending.Pop()
        if ($seen.ContainsKey($base)) { continue }
        $seen[$base] = $true
        $folder = Get-Item -LiteralPath $base -ErrorAction SilentlyContinue
        if (!$folder -or ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
        foreach ($item in (Get-ChildItem -LiteralPath $base -ErrorAction SilentlyContinue)) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
            if ($item.PSIsContainer) { $pending.Push($item.FullName); continue }
            if ($item.Extension -notin $extensions) { continue }
            $hash = $null
            $signer = $null
            $signature = $null
            $fileVersion = $null
            $failure = $null
            try {
                if ($item.Extension -in $binaries) {
                    $fileVersion = $item.VersionInfo.FileVersion
                    if ($Signatures) {
                        $sig = Get-AuthenticodeSignature -LiteralPath $item.FullName -ErrorAction Stop
                        $signature = [string]$sig.Status
                        if ($sig.SignerCertificate) { $signer = $sig.SignerCertificate.Subject }
                    }
                }
                if ($HashModels -and $item.Extension -in $models) {
                    $hash = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256 -ErrorAction Stop).Hash
                }
            } catch { $failure = $_.Exception.Message }
            [pscustomobject]@{
                Path = $item.FullName
                Bytes = $item.Length
                Version = $fileVersion
                SHA256 = $hash
                SignatureStatus = $signature
                Signer = $signer
                Error = $failure
            }
        }
    }
}

function Write-Report {
    param([string]$Path, [string]$Value)
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    $stream = [IO.File]::Open($full, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($Value)
        $stream.Write($bytes,0,$bytes.Length)
    } finally { $stream.Dispose() }
    Write-Host "Saved $full. Check for private paths and addresses before sharing."
}

function Write-Inventory {
    param($Data, [string]$Output, [string]$Format)
    if ([IO.Path]::GetExtension($Output) -notin @('.json','.csv')) {
        throw 'The report must use a .json or .csv extension.'
    }
    if ($Format -in @('Json','Both')) {
        Write-Report -Path ([IO.Path]::ChangeExtension($Output, 'json')) -Value (
            ConvertTo-Json -InputObject $Data -Depth 9
        )
    }
    if ($Format -in @('Csv','Both')) {
        foreach ($name in @('Registry','Processes','Modules','Files','TCP')) {
            $rows = @($Data.$name | Where-Object { $null -ne $_ })
            if (!$rows.Count) { continue }
            # Quote spreadsheet formula prefixes in the CSV view. JSON retains the original data.
            $safe = foreach ($row in $rows) {
                $fields = [ordered]@{}
                foreach ($prop in $row.PSObject.Properties) {
                    $v = $prop.Value
                    if ($v -is [string] -and $v -match '^\s*[=+@-]') { $v = "'" + $v }
                    $fields[$prop.Name] = $v
                }
                [pscustomobject]$fields
            }
            $path = [IO.Path]::ChangeExtension($Output, "$name.csv")
            Write-Report -Path $path -Value (($safe | ConvertTo-Csv -NoTypeInformation) -join [Environment]::NewLine)
        }
    }
}
