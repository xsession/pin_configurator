# Reference

Command line, environment variables, file formats and the HTTP API. For a first tour see
[Getting started](getting-started.md); for the screen see the [user guide](user-guide.md).

## Command line

### run.py and pin-configurator

`python run.py` starts the server from a checkout. After `pip install -e .` the same launcher is on your path as
`pin-configurator`. Source of truth: `run.py`, and `python run.py --help`.

| Option | Default | What it does |
|---|---|---|
| `--port PORT` | `5100`, or `PIN_CONFIGURATOR_PORT` | the port to listen on |
| `--host HOST` | `127.0.0.1`, or `PIN_CONFIGURATOR_HOST` | the address to listen on |
| `--open` | off | open the browser |
| `--ui-path PATH` | `/`, or `PIN_CONFIGURATOR_UI_PATH` | the page that `--open` opens |
| `--debug` | off | Flask's development server with reload |
| `--allow-unauthenticated` | off | listen on a network interface without a token; only on a trusted network |
| `--version` | | print the version |

Without `--debug` the server is waitress when it is installed, and Flask's development server otherwise.

### start.sh and start.bat

They create `.venv`, install `requirements.txt`, check the Zephyr environment and start `run.py` with `--open`.
Their default port is **4124**. Every option they do not know is passed to `run.py`.

| Option of `start.sh` | What it does |
|---|---|
| `--no-open` | do not open the browser |
| `--reset-zephyr` | forget the saved Zephyr paths and ask again |
| `--help-run` | print the options of `run.py` |
| `-h`, `--help` | print the options of the script |

The Zephyr paths are kept in `.pin_configurator_zephyr_env.sh` (Linux, macOS) or
`.pin_configurator_zephyr_env.bat` (Windows) in the checkout. Delete the file to be asked again.

### Desktop app from a checkout

| Command | What it does |
|---|---|
| `./start_electron.sh` | the Electron app with the backend from source (`.venv`) |
| `./start_electron.sh --frozen` | the Electron app with the backend frozen by `scripts/build_backend.py` |
| `start_electron.bat` | the same on Windows |

### west configure

The repository has a west extension command in `scripts/west/`. Register `scripts/west/west-commands.yml` in the
manifest of your west workspace. Then:

| Option | Default | What it does |
|---|---|---|
| `-p`, `--port` | `5100` | the port to listen on |
| `-b`, `--board` | | choose a board package at start |
| `--headless` | off | do not open the browser |
| `--host` | `127.0.0.1` | the address to listen on |
| `--zephyr-base` | | use this path as `ZEPHYR_BASE` |
| `--ui-path` | `/` | the page to open |

```bash
west configure --board stm32l476_lqfp64
```

### Maintenance scripts

| Command | What it does |
|---|---|
| `python3 scripts/build_zephyr44_database.py --seed-only --summary` | write the packaged seed database again and print a JSON summary |
| `python3 scripts/build_zephyr44_database.py --zephyr-root <zephyr> --datasheet-dir <pdfs>` | rebuild it from a local Zephyr tree |
| `python scripts/setup_zephyr_env.py --shell-out <file>` | run the Zephyr environment assistant by hand (`--batch-out` on Windows) |

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `PIN_CONFIGURATOR_HOST` | `127.0.0.1` | address to listen on |
| `PIN_CONFIGURATOR_PORT` | `5100` | port to listen on |
| `PIN_CONFIGURATOR_UI_PATH` | `/` | page that `--open` opens |
| `PIN_CONFIGURATOR_API_TOKEN` | not set | when set, every request except `/api/health` needs this token |
| `PIN_CONFIGURATOR_ALLOW_UNAUTHENTICATED` | not set | `1` is the same as `--allow-unauthenticated` |
| `PIN_CONFIGURATOR_DATA_DIR` | the application folder | where uploads and board drafts are kept |
| `PIN_CONFIGURATOR_BOARDS_DIR` | `boards/` of the application | the board catalog, including boards made from datasheets |
| `PIN_CONFIGURATOR_PROJECTS` | `~/zephyr-projects` | Docker Compose only: the folder mounted as `/projects` |
| `ZEPHYR_BASE`, `ZEPHYR_TOOLCHAIN_VARIANT`, `ZEPHYR_SDK_INSTALL_DIR` | not set | the Zephyr environment, needed only for Zephyr builds |

The bare-metal projects that the tool generates find their SDK through `MSPM0_SDK_PATH`, `PICO_SDK_PATH`,
`STM32CUBE_L4_PATH` or `STM32CUBE_F4_PATH` when you build them.

### Access token

Without a token the server answers everyone who can reach the port. That is fine on `127.0.0.1`. On any other
address `run.py` refuses to start without `PIN_CONFIGURATOR_API_TOKEN`.

With a token:

- A browser is sent to a sign-in page (`/auth/login`) once. The page sets a cookie.
- A script sends the header `Authorization: Bearer <token>`.
- `GET /api/health` needs no token.

```bash
curl -H "Authorization: Bearer $PIN_CONFIGURATOR_API_TOKEN" http://127.0.0.1:5100/api/boards
```

## Addresses of the page

| Address | Opens |
|---|---|
| `/` | the application, on **Pins** |
| `/#clock`, `/#board-editor`, `/#fpga-pins`, ... | a workspace directly |
| `/?board=stm32l476_lqfp64` | **Pins** with this board package |
| `/?project=<path to .zpinproj>` | a project file on the server's computer |
| `/?board=...&pin=21` | the board with package pin 21 selected |
| `/?theme=light`, `/?theme=dark` | the page in that theme |
| `/fpga-pins.html` | the FPGA pins page alone, for other programs to frame |

The workspace names are `configurator` (Pins), `peripherals`, `clock`, `system`, `interrupts`, `modules`,
`board-editor`, `protocols`, `canopen-editor`, `neopixel-patterns`, `fpga-pins`, `fpga-bringup`,
`arduino-workspace`, `packages`, `sensors` and `zephyr-catalog`.

## File formats

### What the tool reads

| File | Where | Note |
|---|---|---|
| `.zpinproj` | **Load Project File** | the tool's own project file |
| `.overlay`, `prj.conf`, `.conf` | **Import Config**, **Arduino** | upload, paste, or scan a project folder |
| Zephyr board folder | **Board → More** | becomes a board of the board builder |
| Board JSON | **Board → More** | a board exported by the board builder |
| `.kicad_pro`, `.kicad_sch` | **Board → KiCad** | KiCad 6 and later |
| MCU or sensor datasheet, `.pdf` | **Packages**, **Sensors** | up to 100 MB per upload |
| EDS, DCF, XDD, XDC | **CANopen** | pasted as text |
| WLED JSON | **NeoPixel** | |
| `project.ohdl.json`, constraint files, Verilog or VHDL | **FPGA pins** | constraint files: QSF, SDC, XDC, PCF, LPF, UCF, CST, PDC |
| `.bit`, `.bin`, `.mcs`, `.sof`, `.pof`, `.jic`, `.fs`, `.jed` | **FPGA bring-up** | FPGA configuration images |

### What the tool writes

| Output | Files |
|---|---|
| Zephyr | `<board>.overlay` and `prj.conf`. **Write to Zephyr Project** puts them into the application folder; settings are merged into a `prj.conf` that is already there. |
| Arduino | a sketch, under `arduino/` |
| PlatformIO | a project, under `platformio/` |
| Bare metal | `baremetal/`: `pin_config` code with `pin_config_apply()`; with the scope *Full project* also `main.c`, a CMake project and a toolchain file. MSPM0 DriverLib, RP2040 pico-sdk, STM32L4/F4 Cube HAL; other boards get a generic pin table. |
| Microchip PIC and dsPIC | `mcc_generated_files/` and, for the full project, an MPLAB X project with `xc16.mk` or `xc8.mk` |
| Microchip AVR | `pin_config.c/h` and, for the full project, a CMake project with an avrdude `flash` target |
| TI SysConfig (MSPM0) | `ti-sysconfig/`: a `.syscfg` file and `ti_msp_dl_config.c/h` |
| Board package | a Python module in the boards folder, plus KiCad footprint and 3D model (**Packages**) |
| Sensor driver | register headers, driver source, Kconfig, CMake and samples (**Sensors**) |
| CANopen | EDS, DCF, XDD, XDC, and a starter bundle (zip) |
| NeoPixel | WLED JSON, `presets.json`, `ledmap.json`, Zephyr and Arduino starter code (zip) |
| FPGA | constraint files; a bring-up bundle (zip) with scripts and a smoke-test design |
| Used pins table | Markdown, Excel, CSV, SVG, PNG, draw.io |

### The project file (.zpinproj)

A `.zpinproj` file is JSON. Source of truth: `src/project_model.py`.

| Key | Content |
|---|---|
| `version` | format version, now `1` |
| `board_id` | the board package, as in the **Board** list |
| `pin_states` | per package pin number: the chosen function (`af`), the properties (`props`) and the custom name |
| `periph_states` | per peripheral: on or off |
| `periph_core_states` | on multi-core chips: which core a peripheral belongs to |
| `external_device_states` | external parts chosen for the board |
| `builder` | the board builder's drawing: parts and wires |
| `fpga_pins` | the FPGA pins workspace: device, signals, pins, clocks |
| `protocol_editor`, `arduino_workspace`, `tabs` | the state of those workspaces |
| `generated_overlay`, `generated_conf`, `generated_fragments` | the last generated Zephyr output |
| `mcu_jobs`, `sensor_jobs` | parsed datasheets |
| `renode` | Renode test bench settings: platform, UART, targets |
| `lvgl_layout`, `chsm_workspace` | kept from older files; not edited here any more |

A small example:

```json
{
  "version": 1,
  "board_id": "stm32l476_lqfp64",
  "pin_states": {
    "21": {
      "af": { "function_id": 5, "name": "SPI1_SCK", "peripheral": "spi1", "signal": "sck", "direction": "io" },
      "props": { "bias_pull_up": false },
      "custom_name": "DISPLAY_SCK"
    }
  },
  "periph_states": { "spi1": true }
}
```

!!! note
    Write such a file with **Save Project File** and edit that, instead of writing one by hand. The values inside
    `af` come from the board package.

### Board packages

A board package is a Python module in `boards/`: the pins with their functions, the SoC, the package, memory sizes,
clock and peripherals. It is registered in `boards/__init__.py`. The **Packages** workspace makes one from a
datasheet; `GET /api/boards` lists all of them.

## HTTP API

The page talks to the server over HTTP with JSON. You can use the same API from scripts. Source of truth:
`server.py`; every route has a comment with its request body. Errors come back as `{"error": "..."}` with a
4xx or 5xx status.

### Basics

| Method and path | What it does |
|---|---|
| `GET /api/health` | `{"status": "ok", "version": ..., "auth": true/false}`; needs no token |
| `GET /api/boards` | list of board packages: `id`, `name`, `board`, `package`, `pin_count` |
| `GET /api/board/<id>` | one board with pins, functions and peripherals |
| `POST /api/generate` | generate files; body: `board`, `assignments`, `peripherals`, optional `targets` and `target_options` |
| `POST /api/import-config` | parse an overlay and `prj.conf`; body: `overlay`, `conf`, `board_name` |
| `POST /api/scan-project` | find overlay and conf files; body: `project_path` |
| `POST /api/save-project` | write overlay and `prj.conf` into a folder; body: `project_path`, `overlay`, `prj_conf`, `board` |
| `POST /api/project-file/save` | write a `.zpinproj`; body: `file_path` and the project keys |
| `POST /api/project-file/load` | read a `.zpinproj`; body: `file_path` |
| `POST /api/path-dialog` | open the operating system's file dialog on the server's computer; body: `dialog_kind` = `open-file`, `save-file` or `directory` |

The targets of `/api/generate` are `zephyr`, `arduino`, `platformio`, `baremetal` and `ti-sysconfig`. Without
`targets`, all are generated. `target_options` is an object keyed by target name, for example
`{"baremetal": {"scope": "init"}}`.

```bash
curl http://127.0.0.1:5100/api/health
curl http://127.0.0.1:5100/api/boards
```

### By area

| Area | Paths |
|---|---|
| Export to folders | `/api/save-arduino-project`, `/api/save-platformio-project`, `/api/save-generated-target`, `/api/demo-app/export` |
| Peripherals | `/api/peripheral-templates`, `/api/peripheral-instances/<board>`, `/api/generate-peripheral-config` |
| Clock | `/api/clock-trees`, `/api/clock-tree/<id>`, `/api/clock-frequencies`, `/api/generate-clock-config` |
| Modules | `/api/modules`, `/api/generate-module-config` |
| Board builder | `/api/board-editor/drafts`, `/api/board-editor/draft/<file>`, `/api/board-editor/save`, `/api/board-editor/delete`, `/api/board-editor/import-zephyr-folder` |
| KiCad | `/api/kicad/read`, `/api/kicad/stamps`, `/api/kicad/write` |
| MCU datasheets | `/api/parse-pdf`, `/api/parse-jobs`, `/api/generate-package`, `/api/generated-packages`, `/api/identify-mcu`, `/api/fetch-datasheet` |
| Sensors and drivers | `/api/parse-sensor-pdf`, `/api/sensor-jobs`, `/api/sensor-job/<id>`, `/api/sensor-job/<id>/header`, `/api/sensor-job/<id>/driver`, `/api/identify-sensor`, `/api/driver-templates`, `/api/generate-driver` |
| Zephyr catalog | `/api/zephyr/catalog`, `/api/zephyr/database` |
| CANopen | `/api/canopen/capabilities`, `validate`, `import-eds`, `import-xdd`, `export-eds`, `export-dcf`, `export-xdd`, `export-xdc`, `apply-profile`, `network-report`, `artifacts`, `bundle` |
| NeoPixel | `/api/neopixel/capabilities`, `preview`, `wled-state`, `import-wled`, `artifacts`, `bundle` |
| FPGA | `/api/fpga/capabilities`, `tools`, `plan`, `upload-bitstream`, `inspect`, `execute`, `artifacts`, `bundle`, `design/read`, `design/write` |

!!! warning
    The API reads and writes files with the rights of the user who runs the server. Keep the server on
    `127.0.0.1`, or set an access token.

## Licence

Apache License 2.0. See `LICENSE` in the repository root.
