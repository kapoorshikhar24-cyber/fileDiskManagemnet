@echo off
setlocal
cd /d "%~dp0"

:: 1. Search for virtual environments
if exist ".venv\Scripts\pythonw.exe" (
    set "PYTHON_EXE=.venv\Scripts\pythonw.exe"
    goto :RUN
)
if exist "venv\Scripts\pythonw.exe" (
    set "PYTHON_EXE=venv\Scripts\pythonw.exe"
    goto :RUN
)
if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
    goto :RUN
)
if exist "venv\Scripts\python.exe" (
    set "PYTHON_EXE=venv\Scripts\python.exe"
    goto :RUN
)

:: 2. Check for pythonw in PATH (silent windowed python)
where pythonw.exe >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PYTHON_EXE=pythonw.exe"
    goto :RUN
)

:: 3. Fallback to standard python in PATH
where python.exe >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PYTHON_EXE=python.exe"
    goto :RUN
)

echo [ERROR] Python was not found in your system PATH or local virtual environment.
echo Please install Python 3.12+ and try again.
pause
exit /b 1

:RUN
start "" "%PYTHON_EXE%" run_desktop.py %*
exit /b 0

