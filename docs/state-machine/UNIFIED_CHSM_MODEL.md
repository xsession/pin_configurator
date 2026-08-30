# Unified CHSM Model

The State Machine / CHSM tab stores one canonical JSON model and derives all generated outputs from it.

## Top-level fields

```json
{
  "version": 1,
  "name": "TrafficLightController",
  "displayName": "Traffic Light Controller",
  "description": "Sample CHSM model",
  "initial": "idle",
  "settings": {
    "dispatch": "run_to_completion",
    "queue": "single_consumer",
    "languageProfile": "embedded-c"
  },
  "states": [],
  "transitions": [],
  "events": [],
  "hooks": []
}
```

## State fields

| Field | Meaning |
|---|---|
| `id` | Stable symbol-safe state ID. |
| `name` | Human-readable state label. |
| `type` | `normal`, `composite`, `final`, or target-specific extension. |
| `parent` | Optional parent state ID for hierarchy. |
| `entry` | Optional entry hook. |
| `exit` | Optional exit hook. |
| `do` | Optional do/during hook. |
| `defer` | Events deferred by this state. |
| `notes` | Design note shown in documentation outputs. |
| `x`, `y`, `width`, `height` | Editor layout geometry. |

## Transition fields

| Field | Meaning |
|---|---|
| `id` | Stable symbol-safe transition ID. |
| `source` | Source state ID. Composite sources apply to descendant active states during generation. |
| `target` | Target state ID. |
| `event` | Event/trigger symbol. |
| `guard` | Optional boolean hook. |
| `action` | Optional action hook. |
| `internal` | If true, dispatch does not change state. |
| `defer` | Marks a deferred transition for future runtime integration. |
| `notes` | Design note shown in documentation outputs. |

## Generated files

`src/chsm_unified.py` emits:

- `chsm/model.chsm.json`
- `chsm/<Machine>.h`
- `chsm/<Machine>.c`
- `chsm/<Machine>_hooks.template.c`
- `chsm/<Machine>.ino`
- `chsm/<Machine>.py`
- `chsm/<Machine>.js`
- `chsm/<Machine>.java`
- `chsm/state_machine.puml`
- `chsm/state_machine.mmd`
- `chsm/state_machine.dot`
- `chsm/validation_report.md`
- `chsm/README.md`

The C output is deliberately small and deterministic so it can be embedded into Zephyr, Arduino, PlatformIO, or bare-metal projects.
