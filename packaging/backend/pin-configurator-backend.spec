# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: Apache-2.0
#
# PyInstaller spec for the self-contained backend (no Python needed on the
# target machine). Build it with:  python scripts/build_backend.py
#
# Output: build/backend/dist/pin-configurator-backend/ (one folder: the
# executable plus its _internal/ files). The Electron installers ship this
# folder as resources/backend, and the server tarball wraps it.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]

# Read-only data the server serves or loads at runtime, at the same paths
# relative to the bundle root as in the checkout.
_IGNORE = {"__pycache__", "node_modules", ".pytest_cache"}


def tree(folder: str, *, skip=()):
    out = []
    base = ROOT / folder
    for path in base.rglob("*"):
        if not path.is_file() or _IGNORE.intersection(path.parts) or path.suffix == ".pyc":
            continue
        rel = path.relative_to(ROOT)
        if any(str(rel).startswith(s) for s in skip):
            continue
        out.append((str(path), str(rel.parent)))
    return out


datas = (
    tree("web", skip=("web/ts", "web/package.json", "web/tsconfig.json"))
    # The board catalog stays as source files: generated boards are added to
    # it at runtime (see src/board_sync.py).
    + tree("boards")
    + tree("src/data")
    + tree("testbench")
    + tree("demo")
    + [(str(ROOT / "VERSION"), ".")]
    + collect_data_files("pdfplumber")
    + collect_data_files("pdfminer")
)

hiddenimports = (
    collect_submodules("src")
    + ["server", "run", "waitress", "yaml"]
)

a = Analysis(
    [str(ROOT / "packaging" / "backend" / "backend_main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "playwright", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="pin-configurator-backend",
    console=True,
    upx=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="pin-configurator-backend",
)
