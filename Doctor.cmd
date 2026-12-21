@echo off
cd /d "%~dp0"
setlocal
set "PYTHONUTF8=1"
set "METIR_PYTHON=.venv\Scripts\python.exe"
if not exist "%METIR_PYTHON%" set "METIR_PYTHON=%USERPROFILE%\miniconda3\envs\metir\python.exe"
if exist "%METIR_PYTHON%" (
    "%METIR_PYTHON%" run_metir.py --doctor %*
) else (
    where py >nul 2>&1
    if errorlevel 1 (
        python run_metir.py --doctor %*
    ) else (
        py -3 run_metir.py --doctor %*
    )
)
set "METIR_RESULT=%errorlevel%"
echo.
echo For missing packages run "Install METIR.cmd".
echo For missing libraries run "Doctor.cmd" --databases or --all for tools too.
pause
exit /b %METIR_RESULT%
