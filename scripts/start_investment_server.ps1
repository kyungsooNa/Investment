param(
    [string]$PythonPath = (Join-Path $env:USERPROFILE "anaconda3\envs\py310\python.exe")
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$entrypoint = Join-Path $projectRoot "main.py"

if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python executable not found: $PythonPath"
}
if (-not (Test-Path -LiteralPath $entrypoint -PathType Leaf)) {
    throw "Application entrypoint not found: $entrypoint"
}

$env:OPEN_BROWSER = "0"
Set-Location -LiteralPath $projectRoot

& $PythonPath -m scripts.web_process_supervisor
exit $LASTEXITCODE
