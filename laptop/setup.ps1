$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Output "=== JARVIS 10.0 Ultimate Setup ==="
Write-Output "Project Path: $root"

$py = $null
foreach ($candidate in @("C:\Python314\python.exe", "C:\Python312\python.exe")) {
    if (Test-Path $candidate) { $py = $candidate; break }
}
if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw "Python not found. Install Python 3.12 and run setup again." }
Write-Output "Using Python: $py"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Output "[1/4] Creating virtual environment (.venv)..."
    & $py -m venv .venv
}
$vpy = Join-Path $root ".venv\Scripts\python.exe"

Write-Output "[2/4] Installing core local dependencies (requirements.txt)..."
& $vpy -m pip install --upgrade pip --disable-pip-version-check -q
& $vpy -m pip install -r requirements.txt --disable-pip-version-check

Write-Output "[2b/4] Probing optional packages (faster-whisper, chromadb) for Python 3.14 wheel availability..."
$ErrorActionPreference = 'Continue'
foreach ($opt in @("faster-whisper", "chromadb")) {
    Write-Output "  Trying optional: $opt"
    & $vpy -m pip install $opt --only-binary=:all: --disable-pip-version-check -q 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Output "  INSTALLED optional: $opt"
    } else {
        Write-Output "  SKIPPED optional: $opt (no prebuilt Python 3.14 wheel yet; built-in local fallback active)"
    }
}
$ErrorActionPreference = 'Stop'

Write-Output "[3/4] Ensuring Ollama local service is running on 127.0.0.1:11434..."
$ollamaUp = $false
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
    $ollamaUp = $true
} catch {}

if (-not $ollamaUp) {
    $ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (-not (Test-Path $ollamaExe)) { $ollamaExe = "ollama" }
    Write-Output "  Starting Ollama server in background..."
    Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Seconds 2
        try {
            $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
            $ollamaUp = $true
            break
        } catch {}
    }
}
Write-Output ("  Ollama status: " + $(if ($ollamaUp) { "ONLINE" } else { "OFFLINE" }))

Write-Output "[4/4] Running JARVIS 10.0 smoke test..."
& $vpy jarvis.py --smoke-test
