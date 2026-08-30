@echo off
REM Launch Zephyr Pin Configurator
setlocal
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"
set PYTHONPATH=%SCRIPT_DIR%;%SCRIPT_DIR%src;%PYTHONPATH%
set DEFAULT_PORT=4124
set PORT_ARG=
set VENV_PYTHON=%SCRIPT_DIR%.venv\Scripts\python.exe
set VENV_PIP=%SCRIPT_DIR%.venv\Scripts\pip.exe
set ZEPHYR_ENV_CACHE=%SCRIPT_DIR%.pin_configurator_zephyr_env.bat

for %%I in (%*) do (
    if /I "%%~I"=="--port" set PORT_ARG=provided
)

if not exist "%SCRIPT_DIR%.venv" (
    echo [1/4] Creating virtual environment...
    python -m venv "%SCRIPT_DIR%.venv"
)

if not exist "%VENV_PYTHON%" (
    echo Virtual environment python not found at "%VENV_PYTHON%".
    exit /b 1
)

echo [2/4] Installing dependencies...
call "%SCRIPT_DIR%.venv\Scripts\activate.bat"
if errorlevel 1 (
    echo Failed to activate virtual environment at "%SCRIPT_DIR%.venv".
    exit /b 1
)
"%VENV_PIP%" install -q -r "%SCRIPT_DIR%requirements.txt"
if errorlevel 1 (
    echo Failed to install Python dependencies.
    exit /b 1
)

echo [3/4] Checking Zephyr environment...
if exist "%ZEPHYR_ENV_CACHE%" call "%ZEPHYR_ENV_CACHE%"

set NEED_ZEPHYR_ASSISTANT=0
if /I "%PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS%"=="offline" goto ZephyrEnvSummary
if not defined ZEPHYR_BASE set NEED_ZEPHYR_ASSISTANT=1
if not defined ZEPHYR_TOOLCHAIN_VARIANT set NEED_ZEPHYR_ASSISTANT=1
if /I "%ZEPHYR_TOOLCHAIN_VARIANT%"=="zephyr" if not defined ZEPHYR_SDK_INSTALL_DIR set NEED_ZEPHYR_ASSISTANT=1

if "%NEED_ZEPHYR_ASSISTANT%"=="1" (
    echo Some Zephyr environment variables are missing.
    echo The assistant will ask for each missing path. Type skip/offline to continue without Zephyr build support.
    "%VENV_PYTHON%" "%SCRIPT_DIR%scripts\setup_zephyr_env.py" --batch-out "%ZEPHYR_ENV_CACHE%"
    if errorlevel 1 (
        echo Zephyr environment assistant failed; continuing in offline/catalog mode.
    )
    if exist "%ZEPHYR_ENV_CACHE%" call "%ZEPHYR_ENV_CACHE%"
)

:ZephyrEnvSummary
if /I "%PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS%"=="offline" (
    echo Zephyr environment: offline/catalog mode. Delete "%ZEPHYR_ENV_CACHE%" to configure paths later.
) else (
    if defined ZEPHYR_BASE (echo Zephyr base: %ZEPHYR_BASE%) else echo Zephyr base: not configured
    if defined PIN_CONFIGURATOR_ZEPHYR_WORKSPACE echo Zephyr workspace: %PIN_CONFIGURATOR_ZEPHYR_WORKSPACE%
    if defined ZEPHYR_SDK_INSTALL_DIR (echo Zephyr SDK path: %ZEPHYR_SDK_INSTALL_DIR%) else echo Zephyr SDK path: not configured
    if defined ZEPHYR_TOOLCHAIN_VARIANT (echo Zephyr toolchain variant: %ZEPHYR_TOOLCHAIN_VARIANT%) else echo Zephyr toolchain variant: not configured
    if defined PIN_CONFIGURATOR_WEST_EXE echo west executable: %PIN_CONFIGURATOR_WEST_EXE%
)

echo [4/4] Starting Zephyr Pin Configurator...
if defined PORT_ARG (
    echo Launching with user-specified arguments: %*
    "%VENV_PYTHON%" "%SCRIPT_DIR%run.py" --open %*
) else (
    echo Launching on http://127.0.0.1:%DEFAULT_PORT% ...
    "%VENV_PYTHON%" "%SCRIPT_DIR%run.py" --port %DEFAULT_PORT% --open %*
)
