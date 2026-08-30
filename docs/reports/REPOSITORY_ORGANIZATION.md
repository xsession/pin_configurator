# Repository organization pass

Date: 2026-08-28

## Goal

Clean up the final merged tree so it follows the live GitHub repository direction while removing the remaining flat-layout clutter from the repository root.

## Final top-level policy

The repository root now contains only project entry points, package metadata, launchers, and essential metadata:

- `README.md`, `LICENSE`, `VERSION`, `pyproject.toml`, `requirements.txt`, `Dockerfile`
- `run.py` and `server.py`
- Windows helper scripts: `start.bat`, `start_electron.bat`, `build_install.bat`, `build_install.py`
- repository settings such as `.gitignore`, `.dockerignore`, and `COPILOT_INSTRUCTIONS.md`

Implementation modules live under `src/`. Manual/debug scripts live under `scripts/`. Manual tests live under `tests/manual/`. Historical review/completion reports live under `docs/reports/`. Handoff notes and templates live under `docs/notes/`.

## Changes made

### Python implementation modules

Moved the remaining flat-layout compatibility modules out of the root policy. Imports now target the organized source package directly:

- Application and tests use `from src.<module> import ...`.
- Internal modules under `src/` use relative imports.
- Board definition files import `src.board_schema` directly.
- The TypeScript backend Python runtime imports parser modules from `src`.

Removed root compatibility shims for:

- `board_schema.py`
- `clock_registry.py`
- `config_merge.py`
- `datasheet_fetcher.py`
- `demo_app_generator.py`
- `driver_generator.py`
- `dts_generator.py`
- `file_utils.py`
- `kconfig_values.py`
- `module_registry.py`
- `overlay_parser.py`
- `package_artifacts.py`
- `package_generator.py`
- `pdf_parser.py`
- `pdf_parser_backup.py`
- `peripheral_registry.py`
- `project_bridge.py`
- `project_model.py`
- `request_utils.py`
- `sensor_parser.py`
- `zephyr_catalog.py`
- `zephyr_kconfig_modules.py`

### Scripts and manual tests

- Kept manual tests under `tests/manual/`.
- Kept parser/debug helpers under `scripts/debug/`.
- Kept Python maintenance tools under `scripts/python/`.
- Moved `.tmp_normalize_ascii_ui.ps1` to `scripts/maintenance/normalize_ascii_ui.ps1`.

### Documentation and reports

- Moved root review/completion reports into `docs/reports/`.
- Moved handoff notes and templates into `docs/notes/`.
- Moved `refactor_v2.patch` into `docs/reports/patches/`.
- Updated `README.md` so its repository layout section matches the organized tree.

### Packaging and runtime sync

- Updated `pyproject.toml` to package `src` and `boards` instead of many flat root modules.
- Updated package metadata to the `xsession/pin_configurator` repository URL.
- Kept both command aliases:
  - `pin-configurator`
  - `pyontrust`
- Updated `scripts/sync_vscode_runtime.py` so the VS Code runtime copies `src/`, `boards/`, `server.py`, `run.py`, backend generated files, and the web frontend.
- Regenerated `vscode-extension/runtime/` from the organized layout.

### Regression guard

Added `tests/test_repository_layout.py` to prevent the old root-level module clutter from returning.

## Verification

Executed from the organized final tree:

| Check | Result |
| --- | --- |
| Python compileall | PASS |
| Non-browser pytest suite | PASS: 233 passed, 84 skipped, 1 deselected |
| Multi-target codegen validator | PASS |
| VS Code runtime sync | PASS |
| JavaScript syntax check | PASS: 52 files checked |
| Editable Python install | PASS |
| Repository layout regression test | PASS, included in full pytest result |

External toolchain builds remain outside this environment and were not re-run here:

- `west build`
- `arduino-cli compile`
- `pio run`

## Result

The root is now substantially cleaner than the previous merged package while retaining the same major GitHub repository sections: `src`, `boards`, `backend_ts`, `web`, `vscode-extension`, `electron`, `docs`, `scripts`, `testbench`, and `tests`.
