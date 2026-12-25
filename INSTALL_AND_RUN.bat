@echo off
setlocal
cd /d "%~dp0"
if not exist "ui\index.html" (
    echo ERROR: The ui folder is missing. Extract jarvis_ui.zip into this folder and replace the files.
    pause
    exit /b 1
)
title Jarvis - Setup and Run

rem Always invoke the environment's python.exe directly. Do not call activate.bat:
rem copied Windows activation scripts can contain an obsolete absolute project path.
set "VENV_PY=%CD%\venv\Scripts\python.exe"

rem A copied/broken environment is recreated when its interpreter cannot start.
if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys; print(sys.executable)" >nul 2>&1
    if errorlevel 1 (
        echo The existing virtual environment cannot start. Recreating it...
        rmdir /s /q "%CD%\venv"
    )
)

if not exist "%VENV_PY%" (
    echo Creating a clean Jarvis virtual environment...
    where py >nul 2>&1
    if not errorlevel 1 (
        py -3.12 -m venv venv >nul 2>&1
        if errorlevel 1 py -3.11 -m venv venv >nul 2>&1
        if errorlevel 1 py -3.13 -m venv venv >nul 2>&1
    ) else (
        where python >nul 2>&1
        if not errorlevel 1 python -m venv venv
    )
)

if not exist "%VENV_PY%" (
    echo.
    echo ERROR: No usable Python installation was found.
    echo Install Python 3.11, 3.12, or 3.13 and enable the Python launcher.
    echo Then run this file again.
    pause
    exit /b 1
)

echo.
echo Using this Python interpreter:
"%VENV_PY%" -c "import sys; print(sys.executable); print(sys.version)"
if errorlevel 1 goto :python_failed

echo.
echo Ensuring pip is available...
"%VENV_PY%" -m ensurepip --upgrade
if errorlevel 1 goto :install_failed

echo.
echo Updating pip and installing all Jarvis dependencies into that exact interpreter...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :install_failed
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :install_failed

if not exist .env (
    copy .env.example .env >nul
    echo Created .env from .env.example. You can customize it later.
)

echo.
echo Checking the Jarvis environment...
"%VENV_PY%" main.py --doctor
if errorlevel 1 (
    echo.
    echo WARNING: One or more required packages are still missing. Review the diagnostics above.
    pause
    exit /b 1
)

echo.
echo Starting Jarvis...
"%VENV_PY%" app.py
set "JARVIS_EXIT=%ERRORLEVEL%"
echo.
echo Jarvis exited with code %JARVIS_EXIT%.
pause
exit /b %JARVIS_EXIT%

:python_failed
echo.
echo ERROR: The Jarvis virtual-environment Python could not start.
pause
exit /b 1

:install_failed
echo.
echo ERROR: Dependency installation failed. Check the pip error above.
pause
exit /b 1
