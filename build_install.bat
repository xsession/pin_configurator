@echo off
REM Build a packaged Zephyr Pin Configurator executable
setlocal
set SCRIPT_DIR=%~dp0
set VENV_PYTHON=%SCRIPT_DIR%.venv\Scripts\python.exe
set VENV_PIP=%SCRIPT_DIR%.venv\Scripts\pip.exe
set BUILD_SCRIPT=%SCRIPT_DIR%scripts\python\build_install.py
set PYTHON_EXE=
set PIP_CMD=

if exist "%VENV_PYTHON%" (
    set PYTHON_EXE=%VENV_PYTHON%
    set PIP_CMD="%VENV_PIP%"
    echo Using local virtual environment.
) else (
    echo Local virtual environment not found, falling back to system Python.
    set PYTHON_EXE=python
    set PIP_CMD=python -m pip
)

"%PYTHON_EXE%" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
if errorlevel 1 (
    echo [1/2] Installing PyInstaller...
    call %PIP_CMD% install pyinstaller
    if errorlevel 1 (
        echo Failed to install PyInstaller for %PYTHON_EXE%.
        exit /b 1
    )
)

echo [2/2] Building installer...
"%PYTHON_EXE%" "%BUILD_SCRIPT%" %*

exit /b %ERRORLEVEL%
