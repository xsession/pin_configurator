# Zephyr Pin Configurator

A local-first visual configuration and code-generation tool for Zephyr RTOS and embedded projects.

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)

## Overview

Zephyr Pin Configurator provides a browser-based interface for assigning MCU pins, configuring peripherals and clocks, importing existing Zephyr projects, and generating project artifacts. The repository includes a Python/Flask backend, a TypeScript backend used by the VS Code integration, a web frontend, Electron packaging, and automated test infrastructure.

The project is maintained independently in the `xsession/pin_configurator` repository and has no runtime, packaging, or documentation dependency on a parent project.

## Main capabilities

- Interactive pin assignment and conflict detection
- Zephyr devicetree overlay and `prj.conf` generation
- Zephyr, Arduino, PlatformIO, bare-metal and TI SysConfig (MSPM0) export targets
- MCU datasheet parsing and board-package generation
- Peripheral, clock-tree, and Kconfig module configuration
- Existing overlay and Zephyr-project import
- Zephyr driver scaffolding
- CANopen Object Dictionary, PDO, EDS/DCF, and CANopenNode/Zephyr starter bundle editor
- Board builder: displays, sensors and other parts wired to the chip, in step with the pin assignment
- KiCad schematics read into the board builder and changes written back into them, in place and with a backup
- FPGA pins: package view, assignment, clocks and checks; QSF, SDC, XDC, PCF, LPF, UCF, CST and PDC
- FPGA bring-up, JTAG/programmer command planning, configuration-image inspection, and smoke-test bundle generation
- Renode and Robot Framework testbench integration
- Web, Electron, and VS Code user interfaces

### What the generated Zephyr files cover

- **Overlays** are written for STM32, nRF and MSPM0 with the pin nodes that Zephyr's own drivers read. For another
  family the tool says that it has no Zephyr output, instead of writing a file that does not build. Functions that
  could not be placed are named in the warnings.
- **Clocks** are checked against the limits of the chip (STM32L476, F411, F427, F429 and MSPM0): PLL input, VCO and
  output ranges and the bus limits. A clock tree without such data is a sketch and writes no overlay.
- `tests/test_zephyr_devicetree.py` puts the overlays through Zephyr's own devicetree parser when `ZEPHYR_BASE` is set.

State machines (CHSM) and display screens (LVGL) are designed in the embeddyn Lab's States and UI workspaces;
this tool no longer has its own editors for them. Project files that hold an old `chsm_workspace` or `lvgl_layout`
keep it when saved.

## Documentation

| Page | What it holds |
|---|---|
| [Getting started](docs/getting-started.md) | install, start, and a first pin plan step by step |
| [User guide](docs/user-guide.md) | the screen and every workspace |
| [Reference](docs/reference.md) | command line, environment variables, file formats, HTTP API |
| [Troubleshooting](docs/troubleshooting.md) | the messages you can meet and what to do |

## Requirements

- Python 3.10 or newer
- Node.js and npm for frontend, Electron, or VS Code extension development
- Zephyr SDK and a west workspace for compile-backed Zephyr validation
- Renode 1.15 or newer for simulation workflows
- openFPGALoader for live FPGA probe detection, SRAM configuration, flash programming, and diagnostics
- Vendor FPGA tools such as Vivado or Quartus when using generated vendor-native programming scripts

## Install

Prebuilt packages are attached to every [GitHub release](https://github.com/xsession/pin_configurator/releases). The desktop app bundles its own backend, so no Python is needed to run it.

| Platform | How |
|---|---|
| Ubuntu / Debian, Fedora, Arch, any Linux | `./install-linux.sh --release` (picks the .deb, .rpm, .pacman or AppImage; `--user` for a no-sudo AppImage install) |
| Windows | `install-windows.bat` (latest release, per-user, no admin), or run `PinConfigurator-Setup-<version>-x64.exe` |
| macOS | `PinConfigurator-<version>-mac-<arch>.dmg` |
| Headless server | `docker compose -f installers/server/docker-compose.yml up -d`, or the `pin-configurator-server-<version>-<os>-<arch>` archive |
| VS Code | `pin-configurator-<version>.vsix` (Extensions → … → Install from VSIX) |

The installers can also build from a checkout: `./install-linux.sh` or `install-windows.bat -Build`.

### Headless server

The server writes files for the user it runs as, so it refuses to listen on a network interface without an access token:

```bash
PIN_CONFIGURATOR_API_TOKEN=$(openssl rand -hex 24) docker compose -f installers/server/docker-compose.yml up -d
# or, from an extracted server archive:
installers/server/install-linux-service.sh --remote     # systemd user service with a generated token
```

Open the server in a browser and enter the token once; scripts send `Authorization: Bearer <token>`. `GET /api/health` needs no token. Settings: `PIN_CONFIGURATOR_HOST`, `PIN_CONFIGURATOR_PORT`, `PIN_CONFIGURATOR_API_TOKEN`, `PIN_CONFIGURATOR_DATA_DIR`. Put a TLS reverse proxy in front for remote use.

Releasing and packaging are described in [docs/RELEASING.md](docs/RELEASING.md).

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

Open the URL printed by the launcher. With `python run.py` it is `http://127.0.0.1:5100/`.

On Linux and macOS, `./start.sh` does the same as `start.bat` below: it creates `.venv`, installs the requirements, asks once for the Zephyr paths (kept in `.pin_configurator_zephyr_env.sh`; `./start.sh --reset-zephyr` asks again) and opens the browser.

```bash
./start.sh                        # http://127.0.0.1:4124, opens the browser
./start.sh --port 5100 --no-open
```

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

From a checkout, on Windows / on Linux and macOS:

```bat
start_electron.bat
```

```bash
./start_electron.sh            # backend from source (.venv)
./start_electron.sh --frozen   # backend frozen by scripts/build_backend.py
```

Installed builds run the PyInstaller-frozen backend from `resources/backend`, on a free port with a per-launch access token, and keep uploads, drafts and generated boards in the app's user-data folder. Packaging: [docs/RELEASING.md](docs/RELEASING.md).



## CANopen Object Dictionary / PDO Editor

The **CANopen Editor** tab provides a dense three-pane workflow for embedded CANopen node bring-up. It edits node identity, heartbeat/SYNC settings, object dictionary entries, access/data types, RPDO/TPDO mapping, and classic CANopen 64-bit PDO payload budgets. It can import EDS/DCF text, import/export clean-room XDD/XDC XML, insert reusable communication/CiA 401/CiA 402 starter profile templates, generate single-node or network PDO reports, create a python-canopen SDO startup script, emit a readable CANopenNode OD snapshot, and package Zephyr CANopenNode starter notes.

The tab is intentionally offline-first and clean-room. It models public CANopen concepts such as EDS, DCF, XDD, XDC, Object Dictionary, SDO, PDO, NMT, heartbeat, SYNC, and communication/profile index ranges, but the UI, validator, importer, XML round-tripper, profile inserter, and generated files are local Pin Configurator implementations. See `docs/CANOPEN_EDITOR_LAYOUT_RESEARCH.md` and `docs/CANOPENEDITOR_CLEANROOM_IMPLEMENTATION.md` for the researched layout model and implementation boundaries.

## KiCad schematics in the board builder

**KiCad** in the board builder opens a `.kicad_pro` or `.kicad_sch` (KiCad 6 and later). `web/kicad.js` reads and edits the
files, `web/kicad-link.js` is the page's side, and the server only carries the text (`/api/kicad/read`, `/stamps`, `/write`).
Before anything is written the edited files are read again: every connection that was not to change must be as it was.
The files as they were go to `embeddyn-backups/<time>/` beside them; a file that was changed since it was read is not
written. The PCB follows with KiCad's own *Update PCB from Schematic*.

## FPGA pins

`web/fpga-pins.js` is the workspace; `web/fpga-pins.html` is the same page for other programs, without a server of its own.
openhdl_designer shows it as its Pins view and talks to it with `postMessage` (described in that file).

- `web/fpga-parts/*.json`: packages and pins of the devices. `tools/fpga_parts.py` makes them from the icestorm, Project
  Trellis, Project Combine and Project X-Ray databases (ISC, MIT, 0BSD and CC0).
- `web/fpga-constraints.js`: the readers and writers of the constraint files, compiled from openhdl_designer's
  `constraints.ts` by `tools/fpga_constraints.sh`. A test tells when the two differ.

## FPGA Bring-up / Configure workflow

The **FPGA Bring-up** tab provides a safe-first lab workflow for board configuration and early hardware validation. It can discover installed programmer tools, inspect uploaded configuration images, generate reproducible openFPGALoader command plans, run allowlisted live operations, and build a downloadable bring-up bundle. The generated bundle contains shell and PowerShell scripts, a manifest, optional Vivado/Quartus command files, and a tiny LED/loopback smoke-test design in SystemVerilog, Verilog, and VHDL with XDC, QSF/SDC, LPF, CST, and PCF constraints.

**Browse** beside *openFPGALoader executable override* picks the program when it is not on `PATH`.

Every Browse button of the page asks the server for the operating system's own dialog (`POST /api/path-dialog` with
`dialog_kind` `open-file`, `save-file` or `directory`), so the path is one on the computer the server runs on, also
when the page is shown in the embeddyn Lab. `tests/test_path_browse_contract.py` fails when a path field has no Browse
button.

The default generated scripts intentionally avoid nonvolatile flash programming. Use volatile SRAM configuration first, then run flash program/erase actions only after the detected JTAG chain and flash device match the board schematic/BOM.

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
├── electron/              Desktop wrapper and electron-builder configuration
├── packaging/backend/     PyInstaller spec and entry point of the frozen backend
├── installers/server/     Docker Compose, systemd and Windows Scheduled Task setup
├── .github/workflows/     CI, installer and release pipelines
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
├── VERSION                Project version (scripts/sync_version.py keeps the others in step)
├── Dockerfile             Headless server image (Dockerfile.dev: toolchain image)
└── install-linux.sh       Desktop installer for Linux (install-windows.ps1/.bat: Windows)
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
- bare-metal (Zephyr-free) code on the vendor SDKs (`baremetal/`, see `src/baremetal_codegen.py`):
  MSPM0 DriverLib, RP2040 pico-sdk and STM32L4/F4 Cube HAL. `pin_config_apply()` sets up the assigned
  pins and peripherals. Pick the scope in the output panel, or send `target_options.baremetal.scope`:
  `project` (default) adds `main.c`, a CMake project, the toolchain file and, for STM32, a linker script;
  `init` writes only the init code. The projects find the SDK through `MSPM0_SDK_PATH`, `PICO_SDK_PATH`,
  `STM32CUBE_L4_PATH` or `STM32CUBE_F4_PATH`. Other boards get a generic pin table.
  **Save to folder** in the output panel writes the files into a folder on the computer the server runs on;
  **Browse** beside its path field picks that folder.
- MPLAB-style bare-metal code for Microchip dsPIC30F, dsPIC33F/E/C and PIC24 (`src/mplab_codegen.py`,
  XC16) and for 8-bit PIC12F, PIC16F and PIC18F (`src/xc8_codegen.py`, XC8): MCC-like
  `mcc_generated_files/` (`SYSTEM_Initialize()`, pins with PPS, config bits, UART/SPI/I2C) and, for the
  `project` scope, an MPLAB X project plus `xc16.mk` / `xc8.mk` for command-line builds. The parts (one
  board each, e.g. `dspic33ep512gm710`, `pic18f47q43`) come from the MPLAB X device packs:
  `scripts/maintenance/extract_microchip_pins.py` writes `src/data/microchip_pic.json.gz` (PIC10F and
  the low-voltage "LF" twins are left out). They are served by the Python backend only (not exported
  to the TypeScript snapshot).
- Bare-metal code for Microchip AVR (`src/avr_codegen.py`, avr-gcc): 162 ATmega, AT90CAN and ATtiny parts with their
  packages (339 boards, e.g. `atmega328p`, `atmega328p_pdip28`, `attiny85`, `attiny1614`). It writes `pin_config.c/h`
  with clock, pins, PORTMUX routes, USART, SPI and TWI host, 8-bit PWM and ADC, and for the `project` scope a CMake
  project with an avrdude `flash` target. `target_options.baremetal` takes `f_cpu` and `uart_baud`. The Arduino and
  PlatformIO targets know the board and pin numbers of the ATmega328P (Uno), ATmega2560 (Mega) and ATmega32U4
  (Leonardo); other parts need `fqbn` / `board` in the target options.
  `scripts/maintenance/extract_avr_pins.py` builds `src/data/microchip_avr.json.gz` from the ATmega and ATtiny device
  packs; parts whose ATDF has no pin data (AT90PWM, AT90USB, the RF parts) are left out. Not exported to the
  TypeScript snapshot, and no Zephyr output: Zephyr has no AVR port.
- TI SysConfig projects for MSPM0 (`ti-sysconfig/`): a `.syscfg` file to open in SysConfig, plus the
  `ti_msp_dl_config.c/h` DriverLib start-up code (`SYSCFG_DL_init()`), checked against TI's device data
  (see `src/ti_sysconfig.py`; `scripts/maintenance/extract_mspm0_pinmux.py` refreshes the pin table)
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
