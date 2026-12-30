[CmdletBinding()]
param([string]$Workspace='D:\Doxy_NTD',[string]$PythonExe='',[switch]$RebuildRuntime)
$ErrorActionPreference='Stop'
if ($env:DOXY_NTD_WORKSPACE -and -not $PSBoundParameters.ContainsKey('Workspace')) { $Workspace=$env:DOXY_NTD_WORKSPACE }
$Workspace=[IO.Path]::GetFullPath($Workspace)
if ([IO.Path]::GetPathRoot($Workspace) -eq "$env:SystemDrive\") { throw 'Choose a non-system drive' }
if (-not $PythonExe) {
    $existing=Join-Path $Workspace 'runtime\venv\Scripts\python.exe'
    if ((Test-Path -LiteralPath $existing) -and -not $RebuildRuntime) { $PythonExe=$existing }
    else {
        $PythonExe=& py -3.12 -c 'import sys; print(sys.executable)'
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 x64 or pass -PythonExe with its full path' }
    }
}
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw 'Python executable not found' }
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$flags=@()
if ($RebuildRuntime) { $flags+='--rebuild' }
& $PythonExe (Join-Path $PSScriptRoot 'runtime_setup.py') --workspace $Workspace @flags
if ($LASTEXITCODE -ne 0) { throw 'Explicit runtime setup or tests failed' }
