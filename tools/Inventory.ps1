# Shared read-only collectors. Only Write-Report creates a file, always with CreateNew.
function Resolve-InventoryPath {
    param([Parameter(Mandatory=$true)][string]$Path)
    # Check raw input before Test-Path or provider resolution can touch a share.
    if ($Path -match '^[\\/]{2}' -or $Path -match '::' -or $Path -match '^[^:]{2,}:') {
        throw 'Supply a local filesystem path.'
    }
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    if ($full -notmatch '^[A-Za-z]:\\[^:]*$') { throw 'Use a local Windows drive.' }
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($full))
    if ($drive.DriveType -notin @('Fixed','Removable','Ram')) {
        throw 'Network and non-local drives are unsupported.'
    }
    $ancestor = $drive.RootDirectory.FullName
    foreach ($part in $full.Substring($ancestor.Length).Split('\')) {
        if (!$part) { continue }
        $ancestor = [IO.Path]::Combine($ancestor,$part)
        if ([IO.Directory]::Exists($ancestor) -and
            ([IO.File]::GetAttributes($ancestor) -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Choose a directory without links or junctions.'
        }
    }
    return $full
}

function Resolve-InventoryRoots {
    param([string[]]$Roots, [string]$Output)
    $destination = Resolve-InventoryPath $Output
    foreach ($entry in $Roots) {
        if (!$entry) { continue }
        $root = Resolve-InventoryPath $entry
        if ($destination.StartsWith($root.TrimEnd('\') + '\',[StringComparison]::OrdinalIgnoreCase)) {
            throw 'Save the report outside all scanned folders.'
        }
        if ([IO.Directory]::Exists($root)) { $root }
    }
}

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
    $full = Resolve-InventoryPath $Path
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
