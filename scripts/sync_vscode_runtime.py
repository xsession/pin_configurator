#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Synchronize the VS Code extension runtime with the repository runtime.

The packaged extension launches ``runtime/backend_ts/dist/server_entry.js`` and
serves the browser UI from ``runtime/web``.  This script makes that runtime a
clean copy of the current Python generator modules, board catalog, compiled
TypeScript backend, generated TypeScript snapshots, and static web app.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "vscode-extension" / "runtime"

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "node_modules")

ROOT_PY_MODULES = [
    "run.py",
    "server.py",
]

SOURCE_TREES = [
    "src",
    "boards",
]

BACKEND_RUNTIME_FILES = [
    "job_runtime.py",
    "state_runtime.py",
]


def copy_file(relative: str, destination_root: Path = RUNTIME) -> None:
    source = ROOT / relative
    if not source.is_file():
        raise FileNotFoundError(source)
    destination = destination_root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def copy_tree(relative: str, destination_relative: str | None = None) -> None:
    source = ROOT / relative
    if not source.is_dir():
        raise FileNotFoundError(source)
    destination = RUNTIME / (destination_relative or relative)
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination, ignore=IGNORE)


def sync_runtime(runtime: Path = RUNTIME) -> None:
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True)

    for module in ROOT_PY_MODULES:
        copy_file(module, runtime)

    for tree in SOURCE_TREES:
        copy_tree(tree)
    copy_tree("web")
    copy_tree("backend_ts/dist")
    copy_tree("backend_ts/scripts")
    copy_tree("backend_ts/src/generated")
    for file_name in BACKEND_RUNTIME_FILES:
        copy_file(f"backend_ts/{file_name}", runtime)

    required = [
        runtime / "src" / "dts_generator.py",
        runtime / "src" / "module_registry.py",
        runtime / "backend_ts" / "dist" / "server_entry.js",
        runtime / "backend_ts" / "src" / "generated" / "modules.json",
        runtime / "web" / "index.html",
    ]
    missing = [str(path.relative_to(runtime)) for path in required if not path.exists()]
    if missing:
        raise RuntimeError(f"VS Code runtime sync incomplete; missing: {missing}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, default=RUNTIME)
    args = parser.parse_args()
    sync_runtime(args.runtime.resolve())
    print(f"Synchronized VS Code runtime at {args.runtime.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
