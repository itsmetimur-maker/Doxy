[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Id,[string]$Workspace='D:\Doxy_NTD')
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$adapter=Join-Path (Split-Path -Parent $PSScriptRoot) 'ntd_adapter_v11'
$python=Join-Path $Workspace 'runtime\venv\Scripts\python.exe'
& $python (Join-Path $PSScriptRoot 'curated_bridge.py') --workspace $Workspace --adapter $adapter evidence $Id
if ($LASTEXITCODE -ne 0) { throw 'Evidence verification failed' }
