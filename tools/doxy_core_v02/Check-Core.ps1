[CmdletBinding()]
param([string]$Root='',[string]$Ntd='D:\Doxy_NTD',[string]$Work='D:\Doxy_Work')
$ErrorActionPreference='Stop'
if (-not $Root) { $Root=Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$python=Join-Path $Ntd 'runtime\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'NTD runtime missing' }
& $python -c 'import sys; from pathlib import Path; w=Path(sys.argv[3]).resolve(); ps=[Path(x).resolve() for x in sys.argv[1:3]]; sys.exit(1 if any(w.is_relative_to(p) or p.is_relative_to(w) for p in ps) else 0)' $Root $Ntd $Work
if ($LASTEXITCODE -ne 0) { throw 'Work must be separate from NTD and repository' }
$env:TEMP=Join-Path $Work 'temp'
$env:TMP=$env:TEMP
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
Push-Location $PSScriptRoot
try { & $python -m unittest -v test_core test_review; $testExit=$LASTEXITCODE } finally { Pop-Location }
if ($testExit -ne 0) { throw 'Core unit tests failed' }
& $python (Join-Path $PSScriptRoot 'check_core.py') --repo $Root --ntd $Ntd --work $Work
if ($LASTEXITCODE -ne 0) { throw 'Core integration check failed; inspect output' }
