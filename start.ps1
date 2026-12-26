# Installs what is missing, builds the screens and starts the app. Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
# Add -Mock to also start the mock AI in a second window.
param([switch]$Mock)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Check($step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed. Read the message above." }
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    Check "Creating the virtual environment"
}
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

& $python -m pip install -q -r backend\requirements.txt
Check "Installing Python packages"
& $python -m playwright install chromium
Check "Installing the browser"

Push-Location frontend
npm ci
Check "npm ci"
npm run build
Check "Building the screens"
Pop-Location

if ($Mock) {
    Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "main:app", "--port", "8000" `
        -WorkingDirectory (Join-Path $PSScriptRoot "mock_ai")
}

Set-Location backend
Write-Host "Open http://127.0.0.1:8080"
& $python -m uvicorn app.main:app --port 8080
