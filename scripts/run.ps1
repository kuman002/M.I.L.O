# Starts MILO with .\venv if it exists, otherwise with the active Python.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
$python = if (Test-Path "venv\Scripts\python.exe") { "venv\Scripts\python.exe" } else { "python" }

& $python scripts\check_deps.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Packages are missing. Run: .\scripts\setup.ps1" -ForegroundColor Red
    exit 1
}

& $python src\main.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "MILO exited with an error (code $LASTEXITCODE)." -ForegroundColor Red
    exit 1
}
