<#
.SYNOPSIS
  Run the Pin Configurator server at logon as a per-user Scheduled Task (no admin needed).

.DESCRIPTION
  Run it from an extracted pin-configurator-server-<version>-win-x64 archive
  (it runs the bundled backend, no Python needed) or from a checkout (it runs
  run.py with the checkout's .venv, created when missing).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install-windows-service.ps1
  powershell -ExecutionPolicy Bypass -File install-windows-service.ps1 -Port 5200
  powershell -ExecutionPolicy Bypass -File install-windows-service.ps1 -Remote
  powershell -ExecutionPolicy Bypass -File install-windows-service.ps1 -Uninstall
#>
param([int]$Port = 5100, [switch]$Remote, [switch]$Uninstall)
$ErrorActionPreference = "Stop"
$taskName = "Pin Configurator Server"
$envVars = "PIN_CONFIGURATOR_HOST", "PIN_CONFIGURATOR_PORT", "PIN_CONFIGURATOR_API_TOKEN", "PIN_CONFIGURATOR_DATA_DIR"

if ($Uninstall) {
  Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
  foreach ($name in $envVars) { [Environment]::SetEnvironmentVariable($name, $null, "User") }
  Write-Host "Pin Configurator server task removed (data kept in $env:LOCALAPPDATA\PinConfigurator)."
  exit 0
}

$appDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$exe = Join-Path $appDir "backend\pin-configurator-backend.exe"
if (Test-Path -LiteralPath $exe) {
  $action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $appDir
} elseif (Test-Path -LiteralPath (Join-Path $appDir "run.py")) {
  $python = Join-Path $appDir ".venv\Scripts\python.exe"
  if (-not (Test-Path -LiteralPath $python)) {
    $sys = Get-Command py, python -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $sys) { throw "Python 3.10+ is required" }
    Write-Host "Creating $appDir\.venv ..."
    & $sys.Source -m venv (Join-Path $appDir ".venv")
    if ($LASTEXITCODE -ne 0) { throw "could not create the virtual environment" }
  }
  & $python -m pip install -q -r (Join-Path $appDir "requirements.txt")
  if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit code $LASTEXITCODE)" }
  $entry = Join-Path $appDir "packaging\backend\backend_main.py"
  $action = New-ScheduledTaskAction -Execute $python -Argument "`"$entry`"" -WorkingDirectory $appDir
} else {
  throw "no backend found in $appDir (expected backend\pin-configurator-backend.exe or run.py)"
}

$listenHost = if ($Remote) { "0.0.0.0" } else { "127.0.0.1" }
$token = [Environment]::GetEnvironmentVariable("PIN_CONFIGURATOR_API_TOKEN", "User")
if ($Remote -and -not $token) {
  $bytes = New-Object byte[] 24
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $token = -join ($bytes | ForEach-Object { $_.ToString("x2") })
}
$dataDir = Join-Path $env:LOCALAPPDATA "PinConfigurator"
[Environment]::SetEnvironmentVariable("PIN_CONFIGURATOR_HOST", $listenHost, "User")
[Environment]::SetEnvironmentVariable("PIN_CONFIGURATOR_PORT", "$Port", "User")
[Environment]::SetEnvironmentVariable("PIN_CONFIGURATOR_DATA_DIR", $dataDir, "User")
if ($token) { [Environment]::SetEnvironmentVariable("PIN_CONFIGURATOR_API_TOKEN", $token, "User") }

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit 0
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description "Zephyr Pin Configurator server" -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
$shown = if ($Remote) { "<this-host>" } else { "127.0.0.1" }
Write-Host "Pin Configurator server started: http://${shown}:$Port (runs at every logon)"
if ($token) { Write-Host "Access token: stored in the user environment variable PIN_CONFIGURATOR_API_TOKEN" }
