@echo off
cd /d "%~dp0"
setlocal
set "METIR_PYTHON=.venv\Scripts\python.exe"
if not exist "%METIR_PYTHON%" set "METIR_PYTHON=%USERPROFILE%\miniconda3\envs\metir\python.exe"
if not exist "%METIR_PYTHON%" (
  call "Install METIR.cmd"
) else (
  "%METIR_PYTHON%" run_metir.py %*
  if errorlevel 1 pause
)
