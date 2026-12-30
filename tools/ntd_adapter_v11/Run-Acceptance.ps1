[CmdletBinding()]
param([ValidateRange(2,500)][int]$Count=100)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$workspace = 'D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $workspace = $env:DOXY_NTD_WORKSPACE }
$workspace = [System.IO.Path]::GetFullPath($workspace)
if ([System.IO.Path]::GetPathRoot($workspace) -eq "$env:SystemDrive\") { throw 'Choose a non-system drive' }
$env:DOXY_NTD_WORKSPACE = $workspace
$env:TEMP = Join-Path $workspace 'temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
$python = Join-Path $workspace 'runtime\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Setup.ps1 first' }
& $python (Join-Path $PSScriptRoot 'acceptance.py') --workspace $workspace --count $Count
if ($LASTEXITCODE -ne 0) { throw 'Acceptance failed; inspect report' }
