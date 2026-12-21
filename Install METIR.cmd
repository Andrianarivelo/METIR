@echo off
cd /d "%~dp0"
setlocal
set "PYTHONUTF8=1"
where py >nul 2>&1
if errorlevel 1 (
    python install.py %*
) else (
    py -3.12 -V >nul 2>&1
    if errorlevel 1 (
        py -3 install.py %*
    ) else (
        py -3.12 install.py %*
    )
)
if errorlevel 1 (
    pause
    exit /b 1
)
