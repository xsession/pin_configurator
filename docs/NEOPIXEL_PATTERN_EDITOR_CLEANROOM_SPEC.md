# NeoPixel Pattern Editor clean-room specification

Date: 2026-08-28
Scope: Pin Configurator addressable-LED pattern design, preview, and code/export generation.

## Source-facing compatibility target

This feature intentionally does **not** copy WLED source code or UI implementation. It uses a clean-room product model that is compatible with public WLED concepts documented by the WLED project:

- WLED JSON API state uses `bri`, `mainseg`, and `seg`; segment objects include `start`, `stop`, `col`, `fx`, `sx`, `ix`, `pal`, `rev`, `mi`, grouping, spacing, offset, selection, and per-segment on/brightness fields.
- WLED recommends the JSON API for new integrations because it handles newer features such as segments, presets, and playlists better than the older HTTP API.
- WLED presets are saved scenes and may store all segment setup in `/presets.json`.
- WLED custom palettes are gradient stop arrays with position plus red/green/blue stop values; newer WLED builds include an editor for palette stops and real-time preview.

Public references used for behavior-level compatibility only:

- https://kno.wled.ge/interfaces/json-api/
- https://kno.wled.ge/interfaces/http-api/
- https://kno.wled.ge/features/presets/
- https://kno.wled.ge/features/palettes/

## Product goals

1. Provide an offline pattern editor inside Pin Configurator.
2. Allow embedded developers to prototype LED feedback without flashing hardware.
3. Export reusable artifacts for Zephyr, Arduino/FastLED, and WLED.
4. Keep the renderer deterministic so generated previews are testable.
5. Keep hardware-safety information visible: current budget, pin/level-shift notes, low-brightness test workflow.

## Data model

### Project

```json
{
  "schema_version": 2,
  "name": "NeoPixel Pattern",
  "description": "...",
  "driver": "zephyr | arduino-fastled | arduino-adafruit | wled-json",
  "layout": "strip | matrix",
  "led_count": 60,
  "matrix_width": 16,
  "matrix_height": 16,
  "matrix_orientation": "horizontal | vertical",
  "matrix_serpentine": true,
  "matrix_first_led": "top-left | top-right | bottom-left | bottom-right",
  "chipset": "ws2812b | ws2812 | sk6812 | apa102 | dotstar | generic",
  "color_order": "grb | rgb | brg | rbg | gbr | bgr | grbw | rgbw",
  "data_pin": "GPIO/package pin",
  "clock_pin": "optional for clocked LEDs",
  "brightness": 160,
  "fps": 30,
  "power_limit_ma": 0,
  "segments": [],
  "custom_palettes": [],
  "playlists": []
}
```

### Segment

A segment is a contiguous strip range or a rectangular matrix region with its own effect, palette, colors, speed, intensity and transforms. In matrix mode, the local model follows WLED's 2D segment convention: `start`/`stop` are X columns and `startY`/`stopY` are Y rows from the logical top-left matrix origin.

Required normalized fields:

- `id`: zero-based integer
- `name`: user-visible label
- `start`: inclusive LED index for strips, inclusive X column for matrices
- `stop`: exclusive LED index for strips, exclusive X column for matrices
- `startY`: inclusive Y row for matrices, 0 for strips
- `stopY`: exclusive Y row for matrices, 1 for strips
- `enabled`, `selected`, `reverse`, `mirror`
- `effect`: clean-room local effect ID
- `palette`: built-in or custom palette ID
- `speed`, `intensity`, `brightness`: 0-255
- `grouping`, `spacing`, `offset`
- `colors`: three hex colors, matching WLED primary/secondary/tertiary color slots

Overlapping segments are permitted; later segments override earlier segments in the offline preview. This supports masks, overlays and temporary alerts.

### Effects

Initial clean-room local effect set:

- Solid
- Gradient
- Breathe
- Chase
- Rainbow
- Twinkle
- Scanner
- Wipe
- Sparkle
- 2D Plasma
- 2D Radial
- Matrix Rain
- 2D Fire

The implementation must remain deterministic for tests: no real random numbers in preview output. Random-looking effects use stable hashes of LED index and frame index.

### Palettes

Built-ins:

- Default
- Rainbow
- Fire
- Ocean
- Forest
- Candy
- Warm

Custom palettes use gradient stops of `{pos: 0..255, color: "#RRGGBB"}` and export to WLED-style `paletteN.json` files.

## UI requirements

The tab must include:

1. Strip/matrix configuration panel:
   - Layout selection, LED count, brightness, FPS, current limit, chipset, color order, data/clock pins.
   - Matrix presets for 8x8, 16x16, 32x8, 8x32, 32x16, 32x32 and 64x8.
   - Matrix width/height, orientation, serpentine toggle and first-LED corner.
2. Segment editor:
   - Add/remove segment.
   - Edit range, effect, palette, speed, intensity, brightness, grouping, spacing, offset, colors, reverse and mirror.
3. Preview panel:
   - Render a matrix simulator with logical cells and physical LED indices when layout is matrix.
   - Render a linear/physical sample strip immediately.
   - Render a frame timeline.
   - Show current-budget warnings and preview down-sampling warnings.
4. WLED compatibility panel:
   - Export WLED JSON state.
   - Import WLED JSON state into the local model.
5. Generated output panel:
   - Preview files and download bundle.
   - Include hardware safety checklist.

## API requirements

Flask and TypeScript backends must expose matching routes:

- `GET /api/neopixel/capabilities`
- `POST /api/neopixel/preview`
- `POST /api/neopixel/wled-state`
- `POST /api/neopixel/import-wled`
- `POST /api/neopixel/artifacts`
- `POST /api/neopixel/bundle`

The TypeScript backend delegates generation to `backend_ts/job_runtime.py`, matching the existing FPGA backend pattern.

## Generated artifacts

Bundle contents:

- `pattern/neopixel_pattern.project.json`
- `pattern/preview_frames.json`
- `wled/state.json`
- `wled/presets.json`
- `wled/ledmap.json` when layout is matrix
- optional `wled/paletteN.json`
- `zephyr/` starter application using Zephyr `led_strip`
- `arduino/fastled_pattern/fastled_pattern.ino`
- bundle `README.md`

## Validation and safety rules

- Reject control characters in text/token fields.
- Clamp LED count to 1..4096.
- Clamp matrix dimensions to 1..128 and reject width x height above 4096.
- Clamp preview frames to 1..96.
- Down-sample previews above 512 LEDs.
- Clamp brightness, speed, intensity and WLED-compatible sliders to 0..255.
- Warn when estimated full-white current exceeds configured limit.
- Generated Zephyr overlay remains annotated because LED strip bindings differ by SoC and board.

## Non-goals for this increment

- No live network calls to WLED devices from the browser.
- No copied WLED source, UI layout, CSS or icons.
- No full WLED effect parity yet; offline simulation approximates a bounded clean-room subset.
- No live audio-reactive preview yet.
- No board-specific automatic Zephyr pinctrl synthesis for every LED bus yet.
