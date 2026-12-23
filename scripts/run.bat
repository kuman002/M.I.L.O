@echo off
cd /d "%~dp0.."
echo Starting MILO - Managing Information ^& Lifestyle Optimizer...
if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" src\main.py
) else (
    python src\main.py
)
pause
