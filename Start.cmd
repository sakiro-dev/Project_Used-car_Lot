@echo off
setlocal
cd /d "%~dp0"
set "TRAINING_PYTHON="
for /f "delims=" %%P in ('py -3 -B -c "import sys, PySide6.QtWidgets; print(sys.executable)" 2^>nul') do set "TRAINING_PYTHON=%%P"
if not defined TRAINING_PYTHON (
    for /f "delims=" %%P in ('python -B -c "import sys, PySide6.QtWidgets; print(sys.executable)" 2^>nul') do set "TRAINING_PYTHON=%%P"
)
if not defined TRAINING_PYTHON (
    echo Python 3 and PySide6 are required. See README.md.
    pause
    exit /b 1
)
for %%P in ("%TRAINING_PYTHON%") do set "TRAINING_PYTHONW=%%~dpPpythonw.exe"
set "TRAINING_MODE="
if /i "%~1"=="--demo" set "TRAINING_MODE=--demo"
if exist "%TRAINING_PYTHONW%" (
    start "" "%TRAINING_PYTHONW%" -B "%~dp0app.py" %TRAINING_MODE%
) else (
    "%TRAINING_PYTHON%" -B app.py %TRAINING_MODE%
    if errorlevel 1 pause
)
