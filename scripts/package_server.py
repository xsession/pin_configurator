# SPDX-License-Identifier: Apache-2.0
"""Package the frozen backend as the headless server archive.

    python scripts/build_backend.py --no-electron   # first
    python scripts/package_server.py

Writes release/pin-configurator-server-<version>-<os>-<arch>.tar.gz
(.zip on Windows) containing:

    backend/                    the self-contained server (no Python needed)
    installers/server/          systemd / Scheduled Task / Docker Compose setup
    README-server.md, LICENSE

Run it:  ./backend/pin-configurator-backend            (127.0.0.1:5100)
or install it as a service: installers/server/install-linux-service.sh
"""

from __future__ import annotations

import platform
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "build" / "backend" / "dist" / "pin-configurator-backend"

README = """# Pin Configurator server {version}

Self-contained headless server (web UI + API). No Python installation needed.

Run in the foreground (http://127.0.0.1:5100):

    ./backend/pin-configurator-backend               # Linux / macOS
    backend\\pin-configurator-backend.exe             # Windows

Install as a service that starts at login:

    installers/server/install-linux-service.sh [--port N] [--remote]
    powershell -ExecutionPolicy Bypass -File installers\\server\\install-windows-service.ps1 [-Port N] [-Remote]

Settings (environment variables):

| Variable | Default | |
|---|---|---|
| PIN_CONFIGURATOR_HOST | 127.0.0.1 | 0.0.0.0 to listen on the network |
| PIN_CONFIGURATOR_PORT | 5100 | |
| PIN_CONFIGURATOR_API_TOKEN | (none) | required when listening on the network |
| PIN_CONFIGURATOR_DATA_DIR | per-user data folder | uploads, drafts, generated boards |

The API reads and writes files as the user running the server, so never
expose it without a token, and put a TLS reverse proxy in front for remote use.
"""


def _platform_tag() -> str:
    system = {"linux": "linux", "darwin": "mac", "win32": "win"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine, machine)
    return f"{system}-{arch}"


def main() -> None:
    exe = FROZEN / ("pin-configurator-backend.exe" if sys.platform == "win32" else "pin-configurator-backend")
    if not exe.is_file():
        raise SystemExit(f"{exe.relative_to(ROOT)} is missing: run scripts/build_backend.py first")
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    name = f"pin-configurator-server-{version}-{_platform_tag()}"
    release = ROOT / "release"
    stage = release / name
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.copytree(FROZEN, stage / "backend", symlinks=True)
    shutil.copytree(ROOT / "installers" / "server", stage / "installers" / "server")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    (stage / "README-server.md").write_text(README.format(version=version), encoding="utf-8")

    if sys.platform == "win32":
        archive = release / f"{name}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(stage.rglob("*")):
                zf.write(path, path.relative_to(release))
    else:
        archive = release / f"{name}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(stage, arcname=name)
    shutil.rmtree(stage)
    print(f"wrote {archive.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
