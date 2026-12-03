<#
.SYNOPSIS
  Install the Zephyr Pin Configurator desktop app on Windows (per user, no admin).

.DESCRIPTION
  Downloads a GitHub release (default), installs a setup .exe you already
  have, or builds this checkout first. The app bundles its own backend: no
  Python is needed to run it.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install-windows.ps1                 # latest release
  powershell -ExecutionPolicy Bypass -File install-windows.ps1 -Tag v0.2.0     # a given release
  powershell -ExecutionPolicy Bypass -File install-windows.ps1 -File .\PinConfigurator-Setup-0.2.0-x64.exe
  powershell -ExecutionPolicy Bypass -File install-windows.ps1 -Build          # build this checkout
  powershell -ExecutionPolicy Bypass -File install-windows.ps1 -Uninstall
#>
param(
  [string]$Tag = "",
  [string]$File = "",
  [switch]$Build,
  [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
$Repo = "xsession/pin_configurator"
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Pin Configurator"
$Here = $PSScriptRoot

function Step($text) { Write-Host ""; Write-Host "== $text ==" }

function Test-Running {
  Get-Process -Name "Pin Configurator" -ErrorAction SilentlyContinue
}

if ($Uninstall) {
  Step "Removing Zephyr Pin Configurator"
  $uninstaller = Join-Path $InstallDir "Uninstall Pin Configurator.exe"
  if (-not (Test-Path -LiteralPath $uninstaller)) { Write-Host "Zephyr Pin Configurator is not installed for this user."; exit 0 }
  if (Test-Running) { throw "Zephyr Pin Configurator is running. Close it and try again." }
  $p = Start-Process -FilePath $uninstaller -ArgumentList "/S" -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "the uninstaller exited with code $($p.ExitCode)" }
  Write-Host "Removed. Your data is kept in $env:APPDATA\pin-configurator."
  exit 0
}

$arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
if ($arch -eq "arm64") { Write-Host "note: installing the x64 build, which Windows on ARM runs through emulation." }

$setup = $null
if ($File) {
  if (-not (Test-Path -LiteralPath $File)) { throw "no such file: $File" }
  $setup = (Resolve-Path -LiteralPath $File).Path
} elseif ($Build) {
  if (-not (Test-Path (Join-Path $Here "run.py"))) { throw "run this from a Pin Configurator checkout, or leave out -Build" }
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js and npm are required to build" }
  $py = Get-Command py, python -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $py) { throw "Python 3.10+ is required to build" }
  $version = (Get-Content (Join-Path $Here "VERSION") -Raw).Trim()
  Step "Preparing the build environment (.venv-build)"
  $venvPy = Join-Path $Here ".venv-build\Scripts\python.exe"
  if (-not (Test-Path $venvPy)) { & $py.Source -m venv (Join-Path $Here ".venv-build"); if ($LASTEXITCODE) { throw "venv failed" } }
  & $venvPy -m pip install -q -r (Join-Path $Here "requirements.txt") pyinstaller
  if ($LASTEXITCODE) { throw "pip install failed" }
  Step "Freezing the backend"
  & $venvPy (Join-Path $Here "scripts\build_backend.py")
  if ($LASTEXITCODE) { throw "backend build failed" }
  Step "Packaging Zephyr Pin Configurator $version"
  Push-Location (Join-Path $Here "electron")
  try {
    npm ci --no-audit --no-fund; if ($LASTEXITCODE) { throw "npm ci failed" }
    $env:CSC_IDENTITY_AUTO_DISCOVERY = "false"
    npx electron-builder --win nsis --x64 --publish never; if ($LASTEXITCODE) { throw "electron-builder failed" }
  } finally { Pop-Location }
  $setup = Join-Path $Here "release\PinConfigurator-Setup-$version-x64.exe"
  if (-not (Test-Path $setup)) { throw "packaging finished but $setup is missing" }
} else {
  Step "Looking up the $(if ($Tag) { $Tag } else { 'latest' }) release of $Repo"
  $api = if ($Tag) { "https://api.github.com/repos/$Repo/releases/tags/$Tag" } else { "https://api.github.com/repos/$Repo/releases/latest" }
  $release = Invoke-RestMethod -UseBasicParsing -Uri $api -Headers @{ "User-Agent" = "pin-configurator-installer" }
  $asset = $release.assets | Where-Object { $_.name -match '^PinConfigurator-Setup-.*-x64\.exe$' } | Select-Object -First 1
  if (-not $asset) { throw "no Windows installer in the $($release.tag_name) release" }
  $tmp = Join-Path ([IO.Path]::GetTempPath()) ("pin-configurator-" + [guid]::NewGuid())
  New-Item -ItemType Directory -Path $tmp | Out-Null
  $setup = Join-Path $tmp $asset.name
  Write-Host "downloading $($asset.name)"
  Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $setup
  $sums = $release.assets | Where-Object { $_.name -eq "SHA256SUMS.txt" } | Select-Object -First 1
  if ($sums) {
    $lines = (Invoke-WebRequest -UseBasicParsing -Uri $sums.browser_download_url).Content -split "`n"
    $line = $lines | Where-Object { $_ -match ("\s\*?" + [regex]::Escape($asset.name) + "\s*$") } | Select-Object -First 1
    if ($line) {
      $expected = ($line -split '\s+')[0].ToLowerInvariant()
      $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $setup).Hash.ToLowerInvariant()
      if ($expected -ne $actual) { throw "checksum mismatch for $($asset.name)" }
      Write-Host "checksum OK"
    }
  }
}

if (Test-Running) { throw "Zephyr Pin Configurator is running. Close it and run this again." }
Step "Installing $(Split-Path -Leaf $setup)"
$p = Start-Process -FilePath $setup -ArgumentList "/S" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "setup exited with code $($p.ExitCode)" }
$exe = Join-Path $InstallDir "Pin Configurator.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "setup finished but $exe is missing" }
Write-Host ""
Write-Host "Zephyr Pin Configurator installed: $InstallDir (Start menu: Zephyr Pin Configurator)"
