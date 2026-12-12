@echo off
setlocal
cd /d "%~dp0.."

echo ======================================================================
echo   Building Windows Drive Space Manager Standalone Executable
echo ======================================================================

where python.exe >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python not found in PATH.
    pause
    exit /b 1
)

python scripts/build_windows_app.py %*

if %ERRORLEVEL% equ 0 (
    echo.
    echo Application build completed successfully!
    echo Check the 'dist' directory for your executable.
) else (
    echo.
    echo [ERROR] Application build failed.
)

pause

