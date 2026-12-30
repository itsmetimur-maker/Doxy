[CmdletBinding()]
param([string]$Root='',[string]$Ntd='D:\Doxy_NTD',[string]$Work='D:\Doxy_Work',[int]$Port=8765)
$ErrorActionPreference='Stop'
if (-not $Root) { $Root=Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
$Root=(Resolve-Path -LiteralPath $Root).Path
$Ntd=(Resolve-Path -LiteralPath $Ntd).Path
$Work=[IO.Path]::GetFullPath($Work)
foreach ($p in @($Root,$Ntd,$Work)) {
    if ([IO.Path]::GetPathRoot($p) -eq "$env:SystemDrive\") { throw 'Use non-system drives for Doxy Core' }
}
if ($Port -lt 1024 -or $Port -gt 65535) { throw 'Invalid port' }
$python=Join-Path $Ntd 'runtime\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'NTD runtime missing' }
$service=Join-Path $Work 'service.json'
$uri="http://127.0.0.1:$Port"
function Get-Health([string]$url) {
    try { Invoke-RestMethod -Uri "$url/health" -TimeoutSec 2 } catch { $null }
}
if (Test-Path -LiteralPath $service) {
    $old=Get-Content -LiteralPath $service -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($old.state -eq 'running' -and (Get-Process -Id $old.pid -ErrorAction SilentlyContinue)) {
        $oldUri="http://127.0.0.1:$($old.port)"
        $h=Get-Health $oldUri
        if ($h -and $h.app -eq 'Doxy Core' -and $h.version -eq '0.2' -and $h.pid -eq $old.pid) {
            Start-Process $oldUri
            Write-Host "ALREADY RUNNING: $oldUri"
            return
        }
        throw 'Existing service state is ambiguous; no new process started'
    }
}
if (Get-Health $uri) { throw 'Port is occupied. No new process started.' }
& $python -c 'import sys; from pathlib import Path; w=Path(sys.argv[3]).resolve(); ps=[Path(x).resolve() for x in sys.argv[1:3]]; sys.exit(1 if any(w.is_relative_to(p) or p.is_relative_to(w) for p in ps) else 0)' $Root $Ntd $Work
if ($LASTEXITCODE -ne 0) { throw 'Work must be separate from NTD and repository' }
$env:PYTHONUTF8='1' 
$env:PYTHONDONTWRITEBYTECODE='1'
$env:TEMP=Join-Path $Work 'temp'
$env:TMP=$env:TEMP
$logs=Join-Path $Work 'logs'
New-Item -ItemType Directory -Force -Path $logs,$env:TEMP | Out-Null
$stamp=[Guid]::NewGuid().ToString('N')
$stdout=Join-Path $logs "core-$stamp.out.log"
$stderr=Join-Path $logs "core-$stamp.err.log"
$script=Join-Path $PSScriptRoot 'server.py'
$arguments='"{0}" --repo "{1}" --ntd "{2}" --work "{3}" --port {4} --launch-id {5}' -f $script,$Root,$Ntd,$Work,$Port,$stamp
$proc=Start-Process -FilePath $python -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
$deadline=(Get-Date).AddSeconds(180)
do {
    Start-Sleep -Seconds 2
    $proc.Refresh()
    if ($proc.HasExited) { Get-Content -LiteralPath $stderr -ErrorAction SilentlyContinue; throw "Core exited. Log: $stderr" }
    $h=Get-Health $uri
    if ($h -and $h.app -eq 'Doxy Core' -and $h.version -eq '0.2' -and (Test-Path -LiteralPath $service)) {
        $current=Get-Content -LiteralPath $service -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($current.launch_id -ne $stamp -or $current.pid -ne $h.pid -or $current.state -ne 'running') { continue }
        Start-Process $uri
        Write-Host "CORE RUNNING: $uri"
        return
    }
} while ((Get-Date) -lt $deadline)
throw "Core startup not confirmed. Inspect $stderr and run Stop-Core.ps1 if running."
