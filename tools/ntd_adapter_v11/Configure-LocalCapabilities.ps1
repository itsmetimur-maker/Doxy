[CmdletBinding()]
param([string]$TessdataDir,[string]$TextModel,[string]$VisionModel)
$ErrorActionPreference='Stop'
$root='D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $root=$env:DOXY_NTD_WORKSPACE }
$root=[System.IO.Path]::GetFullPath($root)
if ([System.IO.Path]::GetPathRoot($root) -eq "$env:SystemDrive\") { throw 'Choose a non-system drive' }
$python=Join-Path $root 'runtime\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Setup.ps1 first' }
if ($TessdataDir) {
    $source=(Resolve-Path -LiteralPath $TessdataDir).Path
    $dst=Join-Path $root 'runtime\tessdata'
    foreach ($n in @('rus.traineddata','eng.traineddata')) {
        if (-not (Test-Path -LiteralPath (Join-Path $source $n) -PathType Leaf)) { throw "Missing $n" }
        if ((Get-Item -LiteralPath (Join-Path $source $n)).Length -lt 1024) { throw "Invalid $n" }
    }
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($n in @('rus.traineddata','eng.traineddata')) {
        $p=Join-Path $dst $n
        $q=Join-Path $source $n
        if (Test-Path -LiteralPath $p) {
            if ((Get-FileHash -LiteralPath $p).Hash -ne (Get-FileHash -LiteralPath $q).Hash) { throw "Existing OCR file differs: $p; not overwritten" }
        } else { Copy-Item -LiteralPath $q -Destination $p }
    }
}
foreach ($m in @($TextModel,$VisionModel)) {
    if ($m) {
        & $python (Join-Path $PSScriptRoot 'check_local_model.py') $m
        if ($LASTEXITCODE -ne 0) { throw "Local model unavailable: $m" }
    }
}
if ($TextModel) { & (Join-Path $PSScriptRoot 'Configure-AI.ps1') -Model $TextModel }
if ($VisionModel) { & (Join-Path $PSScriptRoot 'Configure-Vision.ps1') -Model $VisionModel }
& $python (Join-Path $PSScriptRoot 'diagnostics.py') --workspace $root
if ($LASTEXITCODE -ne 0) { throw 'Workspace integrity verification failed' }
