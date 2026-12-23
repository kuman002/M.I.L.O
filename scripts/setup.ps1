# Installs the exact tested packages for MILO (Windows, Python 3.11).
# Uses the active conda or virtual environment. Otherwise creates .\venv.
param([string]$Python = "")

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Split-Path $PSScriptRoot)

function Test-Python311([string]$exe, [string[]]$prefix = @()) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
    # The Microsoft Store placeholder writes to stderr, which must not stop the script.
    $ErrorActionPreference = "SilentlyContinue"
    & $exe @prefix -c "import sys; sys.exit(sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32)" 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

if ($env:VIRTUAL_ENV -or ($env:CONDA_PREFIX -and $env:CONDA_DEFAULT_ENV -ne "base")) {
    $target = "python"
    if (-not (Test-Python311 $target)) {
        Write-Host "The active environment does not use 64-bit Python 3.11." -ForegroundColor Red
        exit 1
    }
    if ((Test-Path "venv\Scripts\python.exe") -and $env:VIRTUAL_ENV -ne (Join-Path $PWD.Path "venv")) {
        Write-Host "WARNING: MILO starts with .\venv while that folder exists. Delete it to use this environment." -ForegroundColor Yellow
    }
} else {
    $target = "venv\Scripts\python.exe"
    if (-not (Test-Path $target)) {
        if ($Python -and (Test-Python311 $Python)) { & $Python -m venv venv }
        elseif (-not $Python -and (Test-Python311 "py" @("-3.11"))) { & py -3.11 -m venv venv }
        elseif (-not $Python -and (Test-Python311 "python")) { & python -m venv venv }
        else {
            Write-Host "64-bit Python 3.11 was not found. Install it from https://www.python.org/downloads/" -ForegroundColor Red
            Write-Host "or pass its path: .\scripts\setup.ps1 -Python C:\path\to\python.exe"
            exit 1
        }
        if ($LASTEXITCODE -ne 0) { Write-Host "Could not create .\venv" -ForegroundColor Red; exit 1 }
    }
    if (-not (Test-Python311 $target)) {
        Write-Host "The existing .\venv does not use 64-bit Python 3.11. Delete that folder and run setup again." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Installing packages. The first run downloads about 1 GB." -ForegroundColor Cyan
& $target -m pip install --require-hashes -r requirements.lock
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installation failed. See Troubleshooting in INSTALLATION.md." -ForegroundColor Red
    exit 1
}

& $target scripts\check_deps.py
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host "Setup complete. Start MILO with: .\scripts\run.ps1" -ForegroundColor Green
