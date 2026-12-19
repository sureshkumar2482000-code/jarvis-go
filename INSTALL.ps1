# Installs the merged JARVIS laptop system for the current Windows user.
# Does not enable live trading. Paper mode stays locked.
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$source = Join-Path $repo "laptop"
$target = Join-Path $env:USERPROFILE "JARVIS_10"

if (-not (Test-Path $source)) { throw "laptop folder missing in $repo" }

Write-Output "Installing JARVIS 10.0 to $target"
New-Item -ItemType Directory -Path $target -Force | Out-Null
Copy-Item -Path (Join-Path $source "*") -Destination $target -Recurse -Force

Set-Location $target
& powershell -ExecutionPolicy Bypass -File (Join-Path $target "setup.ps1")
if ($LASTEXITCODE -ne 0) { throw "JARVIS setup failed with exit code $LASTEXITCODE" }

Write-Output "Install finished."
Write-Output "Start: $target\.venv\Scripts\python.exe jarvis.py --api"
Write-Output "Open: http://127.0.0.1:8765"
Write-Output "Token file: $target\data\api_token.txt"
