@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call "Install METIR.cmd"
) else (
  ".venv\Scripts\python.exe" run_metir.py
  if errorlevel 1 pause
)
