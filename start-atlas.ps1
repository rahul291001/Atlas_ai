# Starts ATLAS locally: checks the local AI, builds the UI if needed, runs the
# backend on http://127.0.0.1:8000 and opens it in your browser.
param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    Write-Host 'Setting up the Python environment (first run)...' -ForegroundColor Cyan
    Push-Location $backend
    uv venv --python 3.14 .venv
    uv pip install --python $python -e '.[dev]'
    Pop-Location
}

if (-not (Test-Path (Join-Path $frontend 'dist\index.html'))) {
    Write-Host 'Building the interface (first run)...' -ForegroundColor Cyan
    Push-Location $frontend
    npm install
    npm run build
    Pop-Location
}

try {
    Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 3 | Out-Null
    Write-Host 'Local AI (Ollama) is running.' -ForegroundColor Green
} catch {
    $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
    if (Test-Path $ollama) {
        Write-Host 'Starting Ollama...' -ForegroundColor Cyan
        Start-Process $ollama
    } else {
        Write-Host 'Ollama is not installed - ATLAS will run without the local AI (built-in commands still work).' -ForegroundColor Yellow
    }
}

$busy = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host 'ATLAS already appears to be running on port 8000 - opening it.' -ForegroundColor Yellow
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8000' }
    exit 0
}

Write-Host 'Starting ATLAS on http://127.0.0.1:8000 (close this window to stop it)...' -ForegroundColor Cyan
if (-not $NoBrowser) { Start-Job -ScriptBlock { Start-Sleep -Seconds 4; Start-Process 'http://127.0.0.1:8000' } | Out-Null }
Push-Location $backend
& $python -m atlas serve
Pop-Location
