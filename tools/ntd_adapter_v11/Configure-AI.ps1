param([string]$Model, [ValidateRange(1,8)][int]$MaxCases=4, [switch]$Disable)
$ErrorActionPreference = 'Stop'
$root = 'D:\Doxy_NTD'
if ($env:DOXY_NTD_WORKSPACE) { $root = $env:DOXY_NTD_WORKSPACE }
if (-not (Test-Path $root -PathType Container)) { throw 'Workspace not found; run Setup.ps1' }
if (-not $Disable -and [string]::IsNullOrWhiteSpace($Model)) { throw 'Specify an already installed local Ollama model using -Model' }
$config = @{
    enabled = (-not $Disable)
    model = $Model
    max_cases = $MaxCases
    revision = [Guid]::NewGuid().ToString()
}
$file = Join-Path $root 'ai_settings.json'
$temp = "$file.tmp-$([Guid]::NewGuid().ToString())"
try {
    $config | ConvertTo-Json | Set-Content -LiteralPath $temp -Encoding UTF8
    if (Test-Path $file) {
        [System.IO.File]::Replace($temp,$file,[NullString]::Value,$true)
    } else {
        [System.IO.File]::Move($temp,$file)
    }
} finally {
    if (Test-Path $temp) { Remove-Item -LiteralPath $temp -Force }
}
Write-Host 'Local review configuration saved. No model was downloaded.'
