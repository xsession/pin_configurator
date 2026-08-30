# Zephyr SMF export for TrafficLightController

This folder is a Zephyr-specific State Machine Framework (SMF) starter project.

## Files

- `src/TrafficLightController_smf.h` / `src/TrafficLightController_smf.c`: generated SMF machine adapter.
- `src/TrafficLightController_hooks.c`: editable hook implementations.
- `src/main.c`: minimal demo dispatcher.
- `prj.conf`: enables Zephyr SMF and required hierarchy options.

## Model notes

- Hierarchy detected: yes
- Initial child transition support requested: yes
- Events: START, STOP, TIMER

Build from this folder in a Zephyr workspace, for example:

```sh
west build -b <your_board> .
```
