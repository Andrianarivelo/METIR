@echo off
setlocal
cd /d "%~dp0"
echo METIR with local databases and supported analysis tools
echo.
echo This installs the app, both ion modes, SIRIUS, MIST and MS2Query where supported.
echo Allow several GB of downloads plus space for private tool environments.
echo HMDB is for noncommercial use. You can install just METIR with "Install METIR.cmd".
echo No study data is sent. METLIN and experimental HMDB spectra are separate imports.
echo.
choice /C YN /M "Download the missing components and start METIR"
if errorlevel 2 exit /b 0
call "Install METIR.cmd" --all
exit /b %errorlevel%
