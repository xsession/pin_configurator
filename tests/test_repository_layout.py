# SPDX-License-Identifier: Apache-2.0
"""Repository layout regression tests.

The project intentionally keeps implementation modules under ``src/`` and
manual/debug utilities under ``scripts/`` or ``tests/manual/``.  These checks
prevent old flat-layout compatibility files from reappearing in the repository
root.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_ALLOWED_ROOT_FILES = {
    ".dockerignore",
    ".gitignore",
    "COPILOT_INSTRUCTIONS.md",
    "Dockerfile",
    "Dockerfile.dev",
    "LICENSE",
    "README.md",
    "VERSION",
    "build_install.bat",
    "build_install.py",
    "install-linux.sh",
    "install-windows.bat",
    "install-windows.ps1",
    "pyproject.toml",
    "requirements.txt",
    "run.py",
    "server.py",
    "start.bat",
    "start.sh",
    "start_electron.bat",
    "start_electron.sh",
}

_REQUIRED_ROOT_DIRS = {
    "src",
    "boards",
    "backend_ts",
    "web",
    "vscode-extension",
    "electron",
    "docs",
    "scripts",
    "tests",
    "testbench",
    "installers",
    "packaging",
}

_LEGACY_FLAT_MODULES = {
    "board_schema.py",
    "clock_registry.py",
    "config_merge.py",
    "datasheet_fetcher.py",
    "demo_app_generator.py",
    "driver_generator.py",
    "dts_generator.py",
    "file_utils.py",
    "kconfig_values.py",
    "module_registry.py",
    "overlay_parser.py",
    "package_artifacts.py",
    "package_generator.py",
    "pdf_parser.py",
    "pdf_parser_backup.py",
    "peripheral_registry.py",
    "project_bridge.py",
    "project_model.py",
    "request_utils.py",
    "sensor_parser.py",
    "zephyr_catalog.py",
    "zephyr_kconfig_modules.py",
}


def test_repository_root_contains_only_intentional_files():
    root_files = {path.name for path in ROOT.iterdir() if path.is_file()}
    unexpected = sorted(root_files - _ALLOWED_ROOT_FILES)
    assert unexpected == []


def test_core_implementation_modules_live_under_src():
    for module_name in _LEGACY_FLAT_MODULES:
        assert not (ROOT / module_name).exists(), module_name
        if module_name != "pdf_parser_backup.py":
            assert (ROOT / "src" / module_name).exists(), module_name


def test_main_repository_sections_are_present():
    missing = sorted(name for name in _REQUIRED_ROOT_DIRS if not (ROOT / name).is_dir())
    assert missing == []
