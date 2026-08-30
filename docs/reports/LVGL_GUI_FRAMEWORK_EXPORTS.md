# Pin Configurator LVGL Studio GUI Framework Export Upgrade

Date: 2026-08-28

## Goal

Add Arduino and additional popular embedded GUI framework output support to the LVGL Studio-style editor while keeping the existing LVGL C export as the canonical lossless backend.

## Scope implemented

The editor now emits a multi-framework export bundle under `frameworks/` whenever LVGL Studio artifacts are generated. The bundle includes a normalized shared model plus framework-specific project or adapter files.

### Export target tiers

| Target | Tier | Purpose |
| --- | --- | --- |
| Zephyr LVGL | native | Existing Zephyr/LVGL app-oriented path remains supported. |
| Arduino LVGL | native | Arduino sketch wrapping generated LVGL C layout/hook files. |
| PlatformIO LVGL | native | Complete PlatformIO project with `platformio.ini`, `src/`, and `include/`. |
| Arduino_GFX | starter | Arduino draw-code sketch for color TFT-style displays. |
| TFT_eSPI | starter | Arduino draw-code sketch for TFT_eSPI-based displays. |
| U8g2 | starter | Monochrome/OLED-oriented Arduino sketch. |
| Slint | starter | `.slint` UI plus C++/CMake starter application. |
| SEGGER emWin | starter | C draw module skeleton for emWin integration. |
| Qt for MCUs | skeleton | QML-style screen skeleton and integration notes. |
| TouchGFX | skeleton | `View` header/source skeleton and integration notes. |
| Embedded Wizard | skeleton | JSON model export plus import/rebuild notes. |
| Portable C | native | Framework-neutral UI model and draw/update adapter basis. |

Tier meaning:

- **native**: generated layout/source can be used directly after wiring display/input drivers.
- **starter**: generated code covers geometry, colors, labels, common controls, and static values; hardware setup and advanced runtime behavior remain TODOs.
- **skeleton**: generated files are handoff/import adapters for proprietary designer/toolchain workflows, not complete buildable projects by themselves.

## Files changed or added

### Frontend/editor

- Added `web/lvgl-framework-export.js`.
- Loaded the new exporter from `web/index.html` after the LVGL Studio script.
- Extended the LVGL Studio export target selector with Arduino LVGL, PlatformIO LVGL, Arduino_GFX, TFT_eSPI, U8g2, Slint, Qt for MCUs, TouchGFX, emWin, Embedded Wizard, and portable C options.
- Patched the LVGL artifact builder so framework exports are attached as `generatedFragments.lvgl.frameworkExports`.
- Updated `web/main.js` and `web/main-live.js` so generated framework files are included in downloaded/exported projects.
- Added language grouping/detection for `.ino`, `.cpp`, `.hpp`, `.qml`, and `.slint` generated files.

### Scripts and fixtures

- Added `scripts/validate_lvgl_framework_exports.js`.
- Added `scripts/generate_lvgl_framework_fixtures.js`.
- Added generated example fixture tree at `demo/lvgl_gui_framework_exports/` with 27 files.

### Tests

- Added `tests/test_lvgl_gui_framework_exports.py` covering:
  - script load order,
  - export target visibility,
  - generated framework files being collected by both project exporters,
  - validator script behavior,
  - fixture contract.

## Generated fixture contents

The sample export fixture currently contains 27 files, including:

- `README_GUI_EXPORTS.md`
- `common/ui_model.gui.json`
- `arduino-lvgl/arduino_lvgl/arduino_lvgl.ino`
- `arduino-lvgl/arduino_lvgl/ui_layout.h`
- `arduino-lvgl/arduino_lvgl/ui_layout.c`
- `arduino-lvgl/arduino_lvgl/ui_layout_hooks.h`
- `arduino-lvgl/arduino_lvgl/ui_layout_hooks.c`
- `platformio-lvgl/platformio.ini`
- `platformio-lvgl/src/main.cpp`
- `platformio-lvgl/include/ui_layout.h`
- `arduino-gfx/arduino_gfx_ui/arduino_gfx_ui.ino`
- `tft-espi/tft_espi_ui/tft_espi_ui.ino`
- `u8g2/u8g2_ui/u8g2_ui.ino`
- `slint/ui.slint`
- `slint/main.cpp`
- `slint/CMakeLists.txt`
- `qt-for-mcus/Main.qml`
- `touchgfx/screen_mainView.hpp`
- `touchgfx/screen_mainView.cpp`
- `emwin/ui_layout_emwin.c`
- `embedded-wizard/ui_model.embedded_wizard.json`

## Verification performed

All commands below were run from the upgraded repository tree.

| Check | Result |
| --- | --- |
| `python3 -m compileall -q .` | PASS |
| `tsc -p web/tsconfig.json --noEmit` | PASS |
| `node scripts/validate_lvgl_framework_exports.js` | PASS, generated 27 files |
| `find web -maxdepth 2 -type f -name '*.js' ... node --check` | PASS |
| `python3 scripts/sync_vscode_runtime.py` | PASS |
| `pytest -q tests/test_vscode_runtime_sync.py` | PASS |
| `python3 scripts/validate_multitarget_codegen.py` | PASS |
| `python3 scripts/generate_lvgl_framework_fixtures.js` | PASS |
| `pytest -q -m "not integration and not browser and not slow"` | PASS, 244 passed, 84 skipped, 1 deselected |

## Not executed in this container

The following native external builds were not executed because the corresponding vendor/toolchain software is not installed in the execution container:

- `arduino-cli compile`
- `pio run`
- Slint compiler/native build
- Qt for MCUs build
- TouchGFX Designer/code-generation/build flow
- SEGGER emWin SDK build
- Embedded Wizard import/build flow
- live browser visual smoke test

## Design notes

The LVGL C generator remains the canonical high-fidelity path. The additional framework exporters intentionally separate framework-neutral model data from framework-specific starter code so unsupported features can still be represented in `common/ui_model.gui.json` even when a target framework needs manual adaptation.

For proprietary/commercial framework flows, this pass generates integration skeletons and documented handoff artifacts rather than claiming complete designer-project parity.

## Recommended next steps

1. Add a matrix of real hardware/display profiles, starting with Arduino_GFX ESP32 + ILI9341/ST7789, TFT_eSPI ESP32, and U8g2 SSD1306.
2. Add optional per-target dependency presets and board mappings for Arduino CLI and PlatformIO.
3. Add generated event/callback mapping for buttons, sliders, dropdowns, and navigation transitions.
4. Add a real live-preview backend for LVGL rendering so generated C can be compared against the editor canvas.
5. Add CI jobs that run `arduino-cli compile`, `pio run`, and Slint CMake builds when those toolchains are available.
