# Releasing Zephyr Pin Configurator

## One-time setup (optional signing)

Releases build without any secrets, as unsigned installers. Add these repository secrets to sign them:

| Platform | Secrets |
|---|---|
| macOS (sign + notarize) | `CSC_LINK` (base64 .p12), `CSC_KEY_PASSWORD`, `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID` |
| Windows (Authenticode) | `WIN_CSC_LINK` (base64 .pfx), `WIN_CSC_KEY_PASSWORD` |

The Docker image is pushed to `ghcr.io/<owner>/<repo>` with the built-in `GITHUB_TOKEN`. No extra secret is needed.

Unsigned macOS builds open with right-click → Open the first time; unsigned
Windows installers show a SmartScreen prompt.

## Cutting a release

```bash
python scripts/sync_version.py 0.2.0    # VERSION, pyproject.toml, run.py, electron/ and vscode-extension/ package.json
git commit -am "Release 0.2.0"
git tag v0.2.0
git push origin main --follow-tags
```

The tag starts `.github/workflows/release.yml`:

1. **verify:** every version in the repository must equal the tag (`scripts/sync_version.py --check`).
2. **installers** (`.github/workflows/installers.yml`, see below):
   - Windows: NSIS installer (x64, per user) and a portable `.exe`.
   - Linux: `.deb` (Ubuntu/Debian), `.rpm` (Fedora/openSUSE), `.pacman` (Arch Linux), AppImage, `.tar.gz`.
   - Server archives for Linux x64 and Windows x64.
   - Each desktop package is installed, its backend started, and uninstalled on a clean system; the release is only published when all of them pass.
3. **macOS** (one runner per architecture): `.dmg` + `.zip` and a server archive, for Intel and Apple silicon.
4. **VS Code extension:** `pin-configurator-<version>.vsix`.
5. **docker:** a multi-arch server image (amd64 + arm64) tagged `<version>`, `<major>.<minor>` and `latest`.
6. **publish:** a GitHub Release with every file, `SHA256SUMS.txt` and generated notes. Tags like `v1.0.0-rc.1` become pre-releases.

To rebuild an existing tag, run the workflow manually ("Run workflow") and enter the tag.

## How the desktop app is built

The backend is Python (Flask), so each installer carries a self-contained,
PyInstaller-frozen copy of it; users need no Python.

```
scripts/build_backend.py          PyInstaller (packaging/backend/*.spec)
  -> build/backend/dist/pin-configurator-backend/   + start-up smoke test
  -> electron/backend/            shipped as resources/backend by electron-builder
```

At launch `electron/main.cjs` starts that backend on a free port with a
random access token (given to the window as a cookie), and points
`PIN_CONFIGURATOR_DATA_DIR` at the app's user-data folder. The frozen
backend's entry point (`packaging/backend/backend_main.py`) keeps a writable
copy of the board catalog there (`src/board_sync.py`): boards generated from
datasheets survive updates, and bundled boards are refreshed on each new
version.

The frozen backend is native code: it is built on each OS and architecture.
Linux builds run in a Debian 11 container (glibc 2.31) so the packages also
start on older distributions.

Not built: Windows ARM64 (the x64 build runs under emulation) and Linux ARM64
desktop packages (the Docker image covers ARM64 servers).

## Installers without a release

`.github/workflows/installers.yml` builds and tests the Windows and Linux
installers on its own. Run it from the Actions tab (**Installers → Run
workflow**, optionally with a branch, tag or commit) to get the installers as
build artifacts without publishing anything. It also runs on pull requests that
change the packaging, and `release.yml` calls it for every release.

| Job | What it does |
|---|---|
| Freeze backend (Linux x64) | PyInstaller in `python:3.12-bullseye`, smoke test, server archive |
| Build Linux | `electron-builder --linux --x64`: `.deb`, `.rpm`, `.pacman`, AppImage, `.tar.gz` |
| Build Windows | freezes the backend, server `.zip`, `electron-builder --win` (signed when `WIN_CSC_LINK` is set) |
| Install on Ubuntu 22.04, 24.04, Debian 12 | `apt-get install ./…amd64.deb` in a clean container, checks the files, starts the installed backend and waits for `/api/health`, then `apt-get remove` |
| Install on Fedora / Arch Linux | the same with `dnf` / `pacman` |
| Install on Windows | silent per-user install (`/S`), starts the installed backend, silent uninstall |

## CI on every push / pull request

`.github/workflows/ci.yml` runs:
- **Linux:** the test suite on Python 3.10 and 3.12 (browser tests excluded) and the version check.
- **Windows and macOS:** the runtime and packaging tests.
- **Linting:** shellcheck and actionlint.
- **Packaging checks:** a frozen backend with its smoke test, the server archive, an unpacked desktop build whose backend is started, the Docker image (checked to refuse starting without a token, and to answer 401 without it), and the VS Code `.vsix`.

Dependabot keeps pip, npm (electron), GitHub Actions and Docker dependencies current.

## Local packaging

```bash
pip install -r requirements.txt pyinstaller
python scripts/build_backend.py          # frozen backend -> electron/backend (+ smoke test)
python scripts/package_server.py         # release/pin-configurator-server-<v>-<os>-<arch>.tar.gz
cd electron && npm ci
npm run dist:deb                         # or dist:linux, dist:arch, dist:appimage, dist:win, dist:mac
docker build -t pin-configurator .       # headless server image
```

Output goes to `release/`. `./install-linux.sh` and
`install-windows.bat -Build` do all of this and install the result.

Package from a normal Linux filesystem: on a mount that reports every file
as world-writable (NTFS, exFAT, some network shares) the packages inherit
those permissions.

## Runtime settings

| Variable | Default | Used by |
|---|---|---|
| `PIN_CONFIGURATOR_HOST` | `127.0.0.1` | run.py, server archive, Docker (`0.0.0.0`) |
| `PIN_CONFIGURATOR_PORT` | `5100` | the same |
| `PIN_CONFIGURATOR_API_TOKEN` | none | required to listen on anything but loopback |
| `PIN_CONFIGURATOR_DATA_DIR` | the checkout (source), per-user data folder (frozen) | uploads, drafts |
| `PIN_CONFIGURATOR_BOARDS_DIR` | `<data>/boards` (frozen), `boards/` (source) | board catalog |
| `PIN_CONFIGURATOR_ALLOW_UNAUTHENTICATED` | unset | `1` = allow a network listen without a token |
