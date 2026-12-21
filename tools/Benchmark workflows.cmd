@echo off
setlocal
cd /d "%~dp0.."
if not defined METIR_REFERENCE_STUDY set "METIR_REFERENCE_STUDY=%~d0\METIR_dataset"
set "METIR_PYTHON=.venv\Scripts\python.exe"
if not exist "%METIR_PYTHON%" set "METIR_PYTHON=%USERPROFILE%\miniconda3\envs\metir\python.exe"
set "PLOT_PYTHON=%METIR_PYTHON%"
"%PLOT_PYTHON%" -c "import matplotlib" 2>nul
if errorlevel 1 set "PLOT_PYTHON=%USERPROFILE%\miniconda3\python.exe"
set "RAW="
for /d %%D in ("%METIR_REFERENCE_STUDY%\00*RAW") do set "RAW=%%~fD"
if defined RAW (
    "%METIR_PYTHON%" tools\benchmark_workflows.py --no-figures --raw-folder "%RAW%"
) else (
    "%METIR_PYTHON%" tools\benchmark_workflows.py --no-figures
)
if errorlevel 1 goto failed
"%PLOT_PYTHON%" tools\benchmark_workflows.py --figures-only
if errorlevel 1 goto failed
echo Figures ready in outputs\MalePlasma.
exit /b 0
:failed
echo Check the project and installed METIR models. Plotting also requires Matplotlib.
pause
exit /b 1
