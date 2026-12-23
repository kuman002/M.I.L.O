# Shows missing packages and versions that differ from the tested ones.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
$python = if (Test-Path "venv\Scripts\python.exe") { "venv\Scripts\python.exe" } else { "python" }
& $python scripts\check_deps.py
if ($LASTEXITCODE -ne 0) { Write-Host "To install them, run: .\scripts\setup.ps1" -ForegroundColor Yellow }
exit $LASTEXITCODE
