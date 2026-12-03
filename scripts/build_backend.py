# SPDX-License-Identifier: Apache-2.0
"""Freeze the Flask backend with PyInstaller.

    python scripts/build_backend.py            # build + smoke test
    python scripts/build_backend.py --no-test  # build only

Output: build/backend/dist/pin-configurator-backend/ — copied to
electron/backend/ for the desktop installers (--electron, the default) .
Needs: pip install -r requirements.txt pyinstaller
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "packaging" / "backend" / "pin-configurator-backend.spec"
WORK = ROOT / "build" / "backend"
OUT = WORK / "dist" / "pin-configurator-backend"
ELECTRON_BACKEND = ROOT / "electron" / "backend"
EXE = "pin-configurator-backend" + (".exe" if os.name == "nt" else "")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def smoke_test(folder: Path) -> None:
    """Start the frozen backend in an empty data folder and check it serves."""
    port = _free_port()
    with tempfile.TemporaryDirectory() as data:
        env = {**os.environ, "PIN_CONFIGURATOR_DATA_DIR": data, "PIN_CONFIGURATOR_PORT": str(port)}
        env.pop("PIN_CONFIGURATOR_BOARDS_DIR", None)
        proc = subprocess.Popen([str(folder / EXE)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(120):
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(f"{base}/api/health", timeout=2) as r:
                        health = json.load(r)
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                health = None
            if proc.poll() is not None or not health:
                proc.kill()
                print(proc.stdout.read().decode(errors="replace"), file=sys.stderr)
                raise SystemExit("frozen backend did not start")
            with urllib.request.urlopen(f"{base}/", timeout=5) as r:
                assert b"Zephyr Pin Configurator" in r.read(), "UI not served"
            with urllib.request.urlopen(f"{base}/api/boards", timeout=30) as r:
                boards = json.load(r)
            assert boards, "board catalog is empty"
            assert (Path(data) / "boards" / "__init__.py").is_file(), "writable board catalog missing"
            print(f"smoke test passed: version {health['version']}, {len(boards)} boards")
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-test", action="store_true", help="skip the smoke test")
    parser.add_argument("--no-electron", action="store_true", help="do not copy the result to electron/backend")
    args = parser.parse_args()

    shutil.rmtree(OUT, ignore_errors=True)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--workpath", str(WORK / "work"), "--distpath", str(WORK / "dist"), str(SPEC)],
        cwd=ROOT, check=True,
    )
    if not args.no_test:
        smoke_test(OUT)
    if not args.no_electron:
        shutil.rmtree(ELECTRON_BACKEND, ignore_errors=True)
        shutil.copytree(OUT, ELECTRON_BACKEND, symlinks=True)
        print(f"copied to {ELECTRON_BACKEND.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
