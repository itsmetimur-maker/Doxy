[CmdletBinding()]
param([string]$Model,[switch]$Disable)
$ErrorActionPreference='Stop'
$root='D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $root=$env:DOXY_NTD_WORKSPACE }
if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw 'Workspace not found; run Setup.ps1' }
if (-not $Disable -and ($Model -notmatch '^[A-Za-z0-9._:/-]{1,120}$' -or $Model -match 'cloud')) { throw 'Specify an already installed local multimodal Ollama model' }
$config=@{enabled=(-not $Disable);model=$Model;revision=[Guid]::NewGuid().ToString('N')}
$file=Join-Path $root 'vision_settings.json'
$temp="$file.tmp-$([Guid]::NewGuid().ToString('N'))"
try {
    $config | ConvertTo-Json | Set-Content -LiteralPath $temp -Encoding UTF8
    if (Test-Path -LiteralPath $file) { [System.IO.File]::Replace($temp,$file,[NullString]::Value,$true) }
    else { [System.IO.File]::Move($temp,$file) }
} finally { if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force } }
Write-Host 'Vision settings saved. No model downloaded. Prior reviews retained.'
