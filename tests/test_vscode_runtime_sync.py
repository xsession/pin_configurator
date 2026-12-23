# SPDX-License-Identifier: Apache-2.0
"""Regression checks for the packaged VS Code extension runtime."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "vscode-extension" / "runtime"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_vscode_runtime_contains_required_backend_and_web_artifacts():
    required = [
        RUNTIME / "backend_ts" / "dist" / "server_entry.js",
        RUNTIME / "backend_ts" / "dist" / "server.js",
        RUNTIME / "backend_ts" / "src" / "generated" / "modules.json",
        RUNTIME / "web" / "index.html",
        RUNTIME / "src" / "dts_generator.py",
        RUNTIME / "src" / "module_registry.py",
        RUNTIME / "src" / "neopixel_patterns.py",
    ]
    missing = [str(path.relative_to(RUNTIME)) for path in required if not path.exists()]
    assert missing == []


def test_vscode_runtime_is_synchronized_with_root_sources():
    for relative in [
        "src/dts_generator.py",
        "src/data/device_drivers.json",
        "src/module_registry.py",
        "backend_ts/dist/module_registry.js",
        "backend_ts/dist/dts_generator.js",
        "backend_ts/dist/server.js",
        "backend_ts/src/generated/modules.json",
        "web/index.html",
        "web/neopixel-editor.js",
        "web/neopixel-editor.css",
        "src/neopixel_patterns.py",
    ]:
        if relative.startswith("backend_ts/dist/") and not (ROOT / relative).is_file():
            continue  # backend_ts is not built here; packaging builds it and copies it
        assert _sha256(ROOT / relative) == _sha256(RUNTIME / relative), relative


def test_prepare_package_targets_active_web_frontend_not_missing_legacy_frontend_only():
    prepare = (ROOT / "vscode-extension" / "scripts" / "prepare-package.mjs").read_text(encoding="utf-8")
    assert 'const webDir = path.join(repoRoot, "web");' in prepare
    assert 'copyDirectory(webDir, path.join(runtimeRoot, "web"));' in prepare
    assert 'if (existsSync(frontendDir))' in prepare
