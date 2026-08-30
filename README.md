# Zephyr Pin Configurator

A local-first visual configuration and code-generation tool for Zephyr RTOS and embedded projects.

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

## Overview

Zephyr Pin Configurator provides a browser-based interface for assigning MCU pins, configuring peripherals and clocks, importing existing Zephyr projects, and generating project artifacts. The repository includes a Python/Flask backend, a TypeScript backend used by the VS Code integration, a web frontend, Electron packaging, and automated test infrastructure.

The project is maintained independently in the `xsession/pin_configurator` repository and has no runtime, packaging, or documentation dependency on a parent project.

## Main capabilities

- Interactive pin assignment and conflict detection
- Zephyr devicetree overlay and `prj.conf` generation
- Zephyr, Arduino, PlatformIO, and bare-metal export targets
- MCU datasheet parsing and board-package generation
- Peripheral, clock-tree, and Kconfig module configuration
- Existing overlay and Zephyr-project import
- Zephyr driver scaffolding
- LVGL layout generation
- CHSM / hierarchical state-machine editor and multi-language generator
- CANopen Object Dictionary, PDO, EDS/DCF, and CANopenNode/Zephyr starter bundle editor
- FPGA bring-up, JTAG/programmer command planning, configuration-image inspection, and smoke-test bundle generation
- Renode and Robot Framework testbench integration
- Web, Electron, and VS Code user interfaces

## Requirements

- Python 3.10 or newer
- Node.js and npm for frontend, Electron, or VS Code extension development
- Zephyr SDK and a west workspace for compile-backed Zephyr validation
- Renode 1.15 or newer for simulation workflows
- openFPGALoader for live FPGA probe detection, SRAM configuration, flash programming, and diagnostics
- Vendor FPGA tools such as Vivado or Quartus when using generated vendor-native programming scripts

## Quick start

Clone the standalone repository:

```bash
git clone https://github.com/xsession/pin_configurator.git
cd pin_configurator
```

Create a Python environment and install the application:

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
python run.py
```

Linux or macOS:

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e '.[dev]'
python run.py
```

Open the URL printed by the launcher. The default Flask development URL is normally `http://127.0.0.1:5100/app`.

On Windows, the bundled launcher can prepare the environment and start the application:

```bat
start.bat
start.bat --port 5100
```

The launcher changes into the repository directory and sets `PYTHONPATH` before importing the Flask server. If startup reports `ModuleNotFoundError: No module named 'boards'`, re-extract the full archive and make sure the `boards/` directory is present next to `server.py`; the current launcher and runtime loader also fall back to that filesystem path when normal imports are unavailable.

### Windows Zephyr environment assistant

`start.bat` now checks the Zephyr environment before launching. If `ZEPHYR_BASE`, `ZEPHYR_TOOLCHAIN_VARIANT`, or the Zephyr-SDK-specific `ZEPHYR_SDK_INSTALL_DIR` value is missing, it starts an interactive assistant instead of only printing a warning. The assistant asks where each dependency is installed, shows default install locations, and writes `.pin_configurator_zephyr_env.bat` so the next launcher run can reuse the selected paths.

Recommended default Windows layout:

```text
%USERPROFILE%\zephyrproject\zephyr    -> ZEPHYR_BASE
%USERPROFILE%\zephyr-sdk                -> ZEPHYR_SDK_INSTALL_DIR
zephyr                                  -> ZEPHYR_TOOLCHAIN_VARIANT
```

If Zephyr or the SDK is not installed yet, type `skip` or choose offline/catalog mode. Pin Configurator will still run for editing, catalog browsing, and generated-artifact workflows; live `west build` flows remain unavailable until the paths are configured. Delete `.pin_configurator_zephyr_env.bat` to rerun the assistant.

You can also run the assistant directly:

```bat
.venv\Scripts\python.exe scripts\setup_zephyr_env.py --batch-out .pin_configurator_zephyr_env.bat
```

To persist the configured variables into your Windows user environment, add `--persist-user` or answer yes when the assistant asks about `setx`. Open a new terminal after persisting environment variables.

## Command-line entry point

After installation, start the application with:

```bash
pin-configurator
```

Use `python run.py --help` or `pin-configurator --help` for available launcher options.

## Frontend development

```bash
cd web
npm install
npm run check
npm run build
```

Generated JavaScript must remain synchronized with its TypeScript sources. Do not edit generated frontend files without updating their source files.

## VS Code extension

```bash
cd vscode-extension
npm install
npm run build
npm run package:vsix
```

The extension build stages the React frontend and TypeScript backend runtime under `vscode-extension/runtime/`.

## Electron desktop application

On Windows:

```bat
start_electron.bat
```

For direct Electron development, use the scripts defined in the `electron` package.



## CANopen Object Dictionary / PDO Editor

The **CANopen Editor** tab provides a dense three-pane workflow for embedded CANopen node bring-up. It edits node identity, heartbeat/SYNC settings, object dictionary entries, access/data types, RPDO/TPDO mapping, and classic CANopen 64-bit PDO payload budgets. It can import EDS/DCF text, import/export clean-room XDD/XDC XML, insert reusable communication/CiA 401/CiA 402 starter profile templates, generate single-node or network PDO reports, create a python-canopen SDO startup script, emit a readable CANopenNode OD snapshot, and package Zephyr CANopenNode starter notes.

The tab is intentionally offline-first and clean-room. It models public CANopen concepts such as EDS, DCF, XDD, XDC, Object Dictionary, SDO, PDO, NMT, heartbeat, SYNC, and communication/profile index ranges, but the UI, validator, importer, XML round-tripper, profile inserter, and generated files are local Pin Configurator implementations. See `docs/CANOPEN_EDITOR_LAYOUT_RESEARCH.md` and `docs/CANOPENEDITOR_CLEANROOM_IMPLEMENTATION.md` for the researched layout model and implementation boundaries.

## FPGA Bring-up / Configure workflow

The **FPGA Bring-up** tab provides a safe-first lab workflow for board configuration and early hardware validation. It can discover installed programmer tools, inspect uploaded configuration images, generate reproducible openFPGALoader command plans, run allowlisted live operations, and build a downloadable bring-up bundle. The generated bundle contains shell and PowerShell scripts, a manifest, optional Vivado/Quartus command files, and a tiny LED/loopback smoke-test design in SystemVerilog, Verilog, and VHDL with XDC, QSF/SDC, LPF, CST, and PCF constraints.

The default generated scripts intentionally avoid nonvolatile flash programming. Use volatile SRAM configuration first, then run flash program/erase actions only after the detected JTAG chain and flash device match the board schematic/BOM.

## State Machine / CHSM workbench

The **State Machine / CHSM** tab provides a Pin Configurator-native editor for hierarchical state machines inspired by the CHSM projects. It stores a unified `chsm_workspace` model inside the project file, validates hierarchy and transition rules, simulates event dispatch, and generates a portable CHSM bundle:

- C99 header/source plus hook template
- Arduino sketch starter
- Zephyr SMF starter project with `prj.conf`, `CMakeLists.txt`, and generated `src/` files
- synthesizable SystemVerilog, Verilog-2001, and VHDL FSM modules
- Python, JavaScript, and Java reference implementations
- PlantUML, Mermaid, and Graphviz DOT diagrams
- canonical `model.chsm.json` for round-trip editing

Run the standalone generator check with:

```bash
python scripts/validate_chsm_codegen.py
```

## West extension

The repository contains a west command implementation under `scripts/west/`. Register its command descriptor from the repository path in your workspace manifest, then use:

```bash
west configure
west configure --port 5200
west configure --headless
west configure --board <board-name>
```

Keep west manifest paths relative to the standalone `pin_configurator` checkout rather than a former parent-repository layout.

## Testing

Run the Python tests:

```bash
pytest
```

Run tests with coverage:

```bash
pytest --cov=. --cov-report=term-missing
```

Run only tests that do not require external integration services:

```bash
pytest -m "not integration and not browser and not slow"
```

Frontend checks:

```bash
cd web
npm run check
npm test --if-present
```

Backend and extension checks should be run from their respective package directories using the scripts declared in their `package.json` files.

## Repository layout

```text
pin_configurator/
├── src/                   Python implementation modules: parsers, generators, registries
├── server.py              Thin Flask API entry point using src/ modules
├── run.py                 Python launcher and CLI entry point
├── boards/                Board definitions and board registry data
├── backend_ts/            TypeScript backend and generated TS snapshots
├── web/                   Browser frontend and TypeScript sources
├── vscode-extension/      VS Code integration and synchronized runtime bundle
├── electron/              Desktop wrapper
├── docs/                  User/dev docs, reports, notes, and generated-review evidence
│   ├── reports/           Review, merge, verification, and completion reports
│   └── notes/             Handoff notes and design templates
├── scripts/               Release, west, Python maintenance, validation, and debug tooling
│   ├── python/            Datasheet/package maintenance scripts
│   ├── debug/             Parser/debug helper scripts
│   ├── maintenance/       One-off maintenance scripts kept out of repository root
│   └── west/              Zephyr west command extension
├── review_artifacts/      Reproducible review logs, screenshots, and generated fixtures
├── testbench/             Renode and Robot Framework integration
├── tests/                 Automated tests; manual checks live in tests/manual/
├── pyproject.toml         Python package metadata
└── VERSION                Project version
```

## Generated artifacts

Depending on the selected workflow, the configurator can generate:

- Zephyr `.overlay` files
- `prj.conf` fragments
- board-definition packages
- peripheral and clock configuration
- driver skeletons
- LVGL C sources and headers
- state-machine C/Arduino/Python/JavaScript/Java and diagram outputs
- Arduino CLI sketches
- PlatformIO projects
- bare-metal pin configuration files
- simulation and testbench assets
- FPGA bring-up bundles with programmer scripts, manifests, smoke-test HDL, and constraints

Review generated output before using it in production firmware, and validate Zephyr output with a real `west build` for the intended board and Zephyr revision.

## Contributing

1. Create a focused branch.
2. Add or update tests for behavioral changes.
3. Run Python and TypeScript checks relevant to the changed components.
4. Keep documentation, generated artifacts, and package metadata synchronized.
5. Submit changes against `https://github.com/xsession/pin_configurator`.

Use the issue tracker for defects and feature proposals:

- https://github.com/xsession/pin_configurator/issues

## Security

Do not report security-sensitive findings in a public issue. Use GitHub's private vulnerability-reporting feature when enabled for the repository, or contact the repository owner privately.

## License

Licensed under the Apache License 2.0. See [LICENSE](LICENSE).


### NeoPixel Pattern Editor

The web UI now includes a clean-room WLED-like NeoPixel Pattern / Matrix Editor tab. It supports segmented addressable-LED strips and 2D matrices, common matrix presets such as 8x8, 16x16, 32x8, 32x32 and 64x8, deterministic strip/matrix simulation, WLED JSON import/export, generated `presets.json`, matrix `ledmap.json`, Zephyr `led_strip` starter code, and Arduino/FastLED starter sketches. See `docs/NEOPIXEL_PATTERN_EDITOR_CLEANROOM_SPEC.md` and `docs/NEOPIXEL_MATRIX_SIMULATOR_RESEARCH.md` for the compatibility model, research notes and implementation boundaries.

### Zephyr 4.4 MCU/Sensor Database

Pin Configurator now includes a packaged Zephyr 4.4 MCU/sensor/display database and a reproducible builder for exact local refreshes. The database is generated from Zephyr board, SoC, and devicetree binding metadata, with optional indexing/enrichment of locally supplied datasheet PDFs. Vendor datasheet PDFs are not redistributed in the repo; records keep provenance, compatible strings, buses, binding properties, and datasheet lookup/cache metadata.

Use the **Zephyr Catalog** tab with an empty root path to browse the packaged database immediately, or point it at a local Zephyr 4.4 checkout to regenerate from upstream source. For CLI refresh:

```bash
python3 scripts/build_zephyr44_database.py --seed-only --summary
python3 scripts/build_zephyr44_database.py --zephyr-root /path/to/zephyr --datasheet-dir /path/to/datasheets
```

See `docs/reports/ZEPHYR44_DATABASE_REPORT.md` for the design, counts, and limitations.
