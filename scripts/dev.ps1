# Start Connecttr locally: MongoDB (Docker), backend (:8000) and frontend (:3000).
# First run: copy back-end/.env.example to back-end/.env and fill it in.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts/dev.ps1 [-NoMongo]
param([switch]$NoMongo)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "back-end"
$frontend = Join-Path $root "front-end"

if (-not (Test-Path (Join-Path $backend ".env"))) {
    Copy-Item (Join-Path $backend ".env.example") (Join-Path $backend ".env")
    Write-Host "Created back-end/.env from .env.example. Fill in GOOGLE_CLIENT_*, LLM_API_KEY and BOOTSTRAP_ADMIN_EMAILS, then run this again."
    exit 1
}

if (-not $NoMongo) {
    Write-Host "Starting MongoDB (docker compose)..."
    docker compose -f (Join-Path $root "docker-compose.yml") up -d mongo
}

$venvPy = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "Creating back-end/.venv..."
    python -m venv (Join-Path $backend ".venv")
    & $venvPy -m pip install -q -r (Join-Path $backend "requirements-dev.txt")
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Installing frontend packages..."
    Push-Location $frontend; npm install; Pop-Location
}

Write-Host "Backend  -> http://localhost:8000  (new window)"
Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoExit", "-Command", "& '$venvPy' -m uvicorn app.main:app --reload --port 8000"
Write-Host "Frontend -> http://localhost:3000  (new window)"
Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoExit", "-Command", "npm start"
