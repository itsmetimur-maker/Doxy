$ErrorActionPreference = 'Stop'
$workspace = 'D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $workspace = $env:DOXY_NTD_WORKSPACE }
if (-not (Test-Path $workspace -PathType Container)) { throw 'Workspace not found' }
New-Item -ItemType File -Force -Path (Join-Path $workspace 'stop.request') | Out-Null
Write-Host 'Stop requested. Current work will be completed, then the worker will exit.'
