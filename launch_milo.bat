@echo off
REM MILO - Managing Information & Lifestyle Optimizer
REM Uses .\venv if scripts\setup.ps1 created it, otherwise the conda environment milo_stable

cd /d "%~dp0"

echo ========================================
echo   MILO - Voice-Controlled Dashboard
echo ========================================
echo.

if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" src\main.py
    pause
    exit /b
)

call conda activate milo_stable
if errorlevel 1 (
    echo Error: no .\venv folder and no conda environment 'milo_stable'.
    echo Run scripts\setup.ps1 first, or see INSTALLATION.md for conda.
    pause
    exit /b 1
)

python src\main.py
pause
