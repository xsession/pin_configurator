# Pin Configurator NeoPixel Matrix Simulator Upgrade Report

Date: 2026-08-28

## Completed

Expanded the existing NeoPixel Pattern Editor from strip-only support into a strip + matrix workflow.

Added:

- 2D NeoPixel matrix project model (`layout = matrix`).
- Common matrix presets:
  - 8 x 8
  - 16 x 16
  - 32 x 8
  - 8 x 32
  - 32 x 16
  - 32 x 32
  - 64 x 8
- Matrix wiring controls:
  - width / height
  - horizontal or vertical wiring orientation
  - serpentine / progressive wiring
  - first LED corner: top-left, top-right, bottom-left, bottom-right
- Matrix-aware segment editor:
  - `start` / `stop` as X columns
  - `startY` / `stopY` as Y rows
  - overlapping rectangular layers
- Deterministic matrix simulation:
  - logical top-left grid preview
  - physical LED index overlay
  - down-sampling for large panels
  - frame timeline
- New clean-room 2D effects:
  - 2D Plasma
  - 2D Radial
  - Matrix Rain
  - 2D Fire
- WLED-compatible matrix export:
  - `startY` / `stopY` in segment JSON
  - `ledmap: 0` in WLED state/preset for matrix projects
  - generated `wled/ledmap.json` with `map`, `width`, and `height`
- Generated code updates:
  - Zephyr starter includes matrix dimensions and generated LED map in the renderer
  - Arduino/FastLED starter includes `MATRIX_WIDTH`, `MATRIX_HEIGHT`, and `MATRIX_MAP`
- Documentation:
  - updated `docs/NEOPIXEL_PATTERN_EDITOR_CLEANROOM_SPEC.md`
  - added `docs/NEOPIXEL_MATRIX_SIMULATOR_RESEARCH.md`
  - updated `docs/INDEX.md`
  - updated `README.md`
- VS Code runtime synchronization.
- Regression tests for matrix preview, WLED 2D segment export/import, ledmap generation, matrix artifacts, frontend contract, and matrix dimension validation.

## Research notes

Public WLED behavior references were used only at the concept/API level. No WLED source code, UI, CSS, assets, or firmware code were copied.

Key behavior points reflected in the implementation:

- WLED JSON state uses segment objects and supports 2D segment fields `startY` and `stopY`.
- WLED mapping uses `ledmap.json` with a `map` array and optional `width` / `height` metadata.
- WLED 2D/mixed setup workflows revolve around matrix width, height, wiring orientation, serpentine wiring, and first LED position.
- Community simulator/editor tools show that offline preview and matrix-first editing are valuable separate workflows, so this increment adds deterministic offline simulation and generated files rather than live device control.

## Main changed files

- `src/neopixel_patterns.py`
- `web/neopixel-editor.js`
- `web/neopixel-editor.css`
- `web/index.html`
- `web/main.js`
- `README.md`
- `docs/INDEX.md`
- `docs/NEOPIXEL_PATTERN_EDITOR_CLEANROOM_SPEC.md`
- `docs/NEOPIXEL_MATRIX_SIMULATOR_RESEARCH.md`
- `tests/test_neopixel_patterns.py`
- `tests/test_neopixel_frontend_contract.py`
- `vscode-extension/runtime/*` synchronized copies

## Verification

Passed:

```text
python3 scripts/sync_vscode_runtime.py
python3 -m compileall -q .
node --check over web/backend/runtime JavaScript
pytest -q tests/test_neopixel_patterns.py tests/test_neopixel_frontend_contract.py tests/test_vscode_runtime_sync.py
pytest -q -m "not integration and not browser and not slow"
python3 scripts/validate_chsm_codegen.py
python3 scripts/validate_multitarget_codegen.py
node scripts/validate_lvgl_framework_exports.js
```

Focused NeoPixel/runtime result:

```text
15 passed, 1 skipped
```

Broad non-browser regression result:

```text
280 passed, 92 skipped, 1 deselected
```

## Not executed here

- Real WLED device upload or live preview.
- Real NeoPixel/WS2812/SK6812/APA102 hardware output.
- Zephyr `west build`.
- Arduino CLI / PlatformIO build.
- Browser screenshot regression.

These require hardware or toolchains that are not available in this container.

## Follow-up recommendations

1. Add a pixel-painter mode with brush, eraser, rectangle, line, flood-fill and text tools.
2. Add PNG/GIF import and frame timeline editing for WLED Image-effect workflows.
3. Add multi-tile matrix support with per-tile rotation, panel order, gaps and null LEDs.
4. Add optional live WLED device import/export using a guarded host field and explicit user action.
5. Add browser screenshot regression for 8x8, 16x16, 32x8 and 32x32 previews.
