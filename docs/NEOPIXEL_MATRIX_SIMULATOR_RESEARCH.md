# NeoPixel matrix simulator/editor research and implementation notes

Date: 2026-08-28

## Public behavior references reviewed

- WLED JSON API documentation: `/json/state` accepts segment arrays, and 2D setups use `start`/`stop` for columns plus `startY`/`stopY` for rows. It also exposes `ledmap` selection in state/presets.
- WLED mapping documentation: `ledmap.json` uses a `map` array, optional `width` and `height`, zero-based positions, `-1` gaps, and can represent serpentine 2D grids.
- WLED 2D/mixed setup documentation and guides: useful matrix setup controls are width, height, horizontal/vertical orientation, serpentine wiring and first LED corner.
- WLED Visualizer: useful clean-room inspiration for offline simulation, drawn runs, project import/export, effect/palette lists, and future live mirror workflows.
- WLED Matrix Tool / Pixel Painter class tools: useful clean-room inspiration for matrix-first pixel editing, automatic matrix dimensions, real-time preview and GIF/Image-effect workflows.

## Product decisions

1. Add matrix support to the existing NeoPixel tab instead of making a disconnected second tab.
2. Keep strips and matrices under one normalized project model with `layout = strip | matrix`.
3. Make matrix dimensions authoritative: `led_count = width * height`.
4. Use logical top-left coordinates for the editor and simulator.
5. Generate WLED-compatible `startY`/`stopY` segment fields and `wled/ledmap.json` for matrix wiring.
6. Add common preset sizes: 8x8, 16x16, 32x8, 8x32, 32x16, 32x32 and 64x8.
7. Add deterministic 2D effects: 2D Plasma, 2D Radial, Matrix Rain and 2D Fire.
8. Keep live WLED networking out of this increment; generated JSON/ledmap files are offline-safe artifacts.

## Implementation summary

- `src/neopixel_patterns.py` schema upgraded to version 2.
- Backend now normalizes strip and matrix projects, rectangular 2D segments and matrix wiring metadata.
- Preview frames include both `leds` and a `matrix` object with grid colors and physical LED indices.
- WLED export adds 2D segment bounds and `ledmap: 0` for matrix presets/state.
- Bundle generation includes `wled/ledmap.json` when layout is matrix.
- Zephyr and FastLED generated code include a generated LED map for matrix layouts.
- The web editor now exposes layout/preset/dimension/orientation/serpentine/first-corner controls and a matrix simulator.

## Follow-up ideas

- Add pixel-painter mode with brush, eraser, line, rectangle and text tools.
- Import PNG/GIF frames into matrix cells and export WLED Image-effect assets.
- Optional live WLED device probe/import using a user-provided host, guarded by browser/network permissions and CORS notes.
- Add multiple matrix tiles/panels with per-tile rotation and gap/null LED support.
