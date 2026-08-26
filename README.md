# Zephyr Pin Configurator

A local-first visual configuration and code-generation tool for Zephyr RTOS and embedded projects.

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

## Overview

Zephyr Pin Configurator provides a browser-based interface for assigning MCU pins, configuring peripherals and clocks, importing existing Zephyr projects, and generating project artifacts. The repository includes a Python/Flask backend, a TypeScript backend used by the VS Code integration, a web frontend, Electron packaging, and automated test infrastructure.

The project is maintained independently in the `xsession/pin_configurator` repository and has no runtime, packaging, or documentation dependency on a parent project.

## Main capabilities

- Interactive pin assignment and conflict detection
- Zephyr devicetree overlay and `prj.conf` generation
- Arduino and bare-metal export targets
- MCU datasheet parsing and board-package generation
- Peripheral, clock-tree, and Kconfig module configuration
- Existing overlay and Zephyr-project import
- Zephyr driver scaffolding
- LVGL layout generation
- Renode and Robot Framework testbench integration
- Web, Electron, and VS Code user interfaces

## Requirements

- Python 3.10 or newer
- Node.js and npm for frontend, Electron, or VS Code extension development
- Zephyr SDK and a west workspace for compile-backed Zephyr validation
- Renode 1.15 or newer for simulation workflows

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

Build a packaged Windows application:

```bat
build_install.bat
```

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

## Python maintenance scripts

Repository maintenance and refactor scripts are organized under `scripts/python/`.

Examples:

```bash
python scripts/python/generate_package.py path/to/MSPM0G3507.pdf
python scripts/python/check_independence.py
python scripts/python/independence_refactor.py --root .
```

## Repository layout

```text
pin_configurator/
├── src/                    Shared Python modules (parsers, generators, registries)
├── server.py              Flask API and application server
├── run.py                 Python launcher and CLI entry point
├── build_install.bat       Windows packaging launcher
├── boards/                Board definitions and registry
├── backend_ts/            TypeScript backend
├── web/                   Browser frontend and TypeScript sources
├── vscode-extension/      VS Code integration
├── electron/              Desktop wrapper
├── docs/                  Project documentation and images
├── scripts/               Release, west, Python maintenance, and validation tooling
├── testbench/             Renode and Robot Framework integration
├── tests/                 Python tests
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
- Arduino pin definitions
- bare-metal pin configuration files
- simulation and testbench assets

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
