[CmdletBinding()]
param([string]$Work='D:\Doxy_Work',[switch]$AllowPrevious)
$ErrorActionPreference='Stop'
$p=Join-Path $Work 'service.json'
if (-not (Test-Path -LiteralPath $p)) { Write-Host 'No Core service record'; return }
$s=Get-Content -LiteralPath $p -Raw -Encoding UTF8 | ConvertFrom-Json
if ($s.state -ne 'running') { Write-Host 'Core already stopped'; return }
$allowed=@('0.2')
if ($AllowPrevious) { $allowed+= '0.1' }
if ($s.app -ne 'Doxy Core' -or $s.version -notin $allowed -or $s.port -lt 1024 -or $s.port -gt 65535) { throw 'Invalid service record' }
if (-not (Get-Process -Id $s.pid -ErrorAction SilentlyContinue)) { Write-Host "Previous recorded process is absent"; return }
$uri="http://127.0.0.1:$($s.port)"
$h=Invoke-RestMethod -Uri "$uri/health" -TimeoutSec 5
if ($h.app -ne 'Doxy Core' -or $h.version -ne $s.version -or $h.pid -ne $s.pid) { throw 'Service identity mismatch; no process terminated' }
Invoke-RestMethod -Uri "$uri/admin/stop" -Method Post -Headers @{'X-Doxy-Admin'=[string]$s.admin_token} -TimeoutSec 10 | Out-Null
$deadline=(Get-Date).AddSeconds(15)
do {
    Start-Sleep -Milliseconds 500
    $state=Get-Content -LiteralPath $p -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($state.state -eq 'stopped') { Write-Host 'CORE STOPPED'; return }
} while ((Get-Date) -lt $deadline)
throw 'Stop requested; shutdown not confirmed'
