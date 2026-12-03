@echo off
REM Install the Zephyr Pin Configurator desktop app (see install-windows.ps1 for options).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-windows.ps1" %*
exit /b %ERRORLEVEL%
