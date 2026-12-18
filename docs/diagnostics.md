# Read-only diagnostics

Run in an ordinary 64-bit Windows PowerShell session from the checkout. Choose an existing report directory outside every scanned installation folder. The PowerShell tools reject network drives, links and junctions in the supplied paths. They skip reparse points during traversal. The tools never start proprietary executables, inject code, take process dumps, attach a debugger, change services or registry entries, or load discovered DLLs or model weights. They create new reports and refuse to replace existing files. The installation helper is separate and does install packages.

```powershell
$reports = Join-Path $env:LOCALAPPDATA ("GCM-reports-" + [guid]::NewGuid().ToString())
New-Item -ItemType Directory $reports | Out-Null
.\tools\Inspect-LegionGamingAI.ps1 -Output "$reports\inventory.json" -Format Both
```

The collector reads both HKLM registry views at `Software\Lenovo\GamingAI\0`, looks for known process names and paths below discovered roots, and includes direct children. Use `-ProcessPattern` to narrow names or `-Roots` to supplement missing registry entries. No installation is required. Unavailable modules are recorded under `ModuleError`. Output tables cover registry entries, processes, modules and candidate files. Empty CSV tables are omitted. The JSON contains the complete report. CSV escapes spreadsheet formula prefixes.

To inventory a known installation folder only, set `$root` to that local directory. This example uses a common candidate path. Confirm it exists on your machine first.

```powershell
$root = Join-Path $env:ProgramFiles "Lenovo\LegionSpace"
if (Test-Path -LiteralPath $root) {
    .\tools\Inspect-LegionModels.ps1 -Roots $root -Output "$reports\models.json" -HashModels -Format Both
}
```

Model extensions are leads. An XML or BIN file alone does not establish any architecture. `-HashModels` streams candidate files through SHA-256 and can take time. The optional `-Signatures` uses Windows Authenticode checks which can trigger certificate retrieval. Leave it off for strict offline use. `-IncludeTCP` on the full collector includes a point-in-time connection inventory. It sends no probes. Paths, user names, internal addresses and metadata may be sensitive. Keep reports private and redact before sharing.

## ONNX metadata

The offline kit and the source installer both include the inspector dependency. Only examine files you are authorized to inspect. The Python tool parses the protobuf in memory, leaves external tensor files unopened and does not instantiate an inference session.

```powershell
.\.venv-gcm\Scripts\python.exe .\tools\inspect_onnx.py .\model.onnx --output "$reports\graph.json"
```

Check the producer, opsets, operator counts, input and output types and symbolic dimensions, external initializer names and metadata. For a visual inspection, open a trusted local copy in [Netron Desktop](https://github.com/lutzroeder/netron). Keep sensitive graphs off web viewers. Desktop tools can follow references to external weights. For metadata-only analysis use the script above. No tool here decrypts protected files or bypasses access controls.
