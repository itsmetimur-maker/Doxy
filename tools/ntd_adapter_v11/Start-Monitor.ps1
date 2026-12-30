# Same independent worker, no second monitoring loop.
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$workspace = 'D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $workspace = $env:DOXY_NTD_WORKSPACE }
$workspace = [System.IO.Path]::GetFullPath($workspace)
$env:DOXY_NTD_WORKSPACE = $workspace
$env:TEMP = Join-Path $workspace 'temp'
$env:TMP = $env:TEMP
$python = Join-Path $workspace 'runtime\venv\Scripts\pythonw.exe'
if (-not (Test-Path $python)) { throw 'Run Setup.ps1 first' }
Start-Process -FilePath $python -ArgumentList ('"' + (Join-Path $PSScriptRoot 'background.py') + '" --workspace "' + $workspace + '"') -WorkingDirectory $PSScriptRoot
