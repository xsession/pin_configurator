# CHSM Zephyr and HDL Output Support

## Summary

The State Machine / CHSM workbench now emits firmware and hardware-oriented state-machine targets in addition to the previous portable software targets.

## Added outputs

### Zephyr SMF

Generated under `chsm/zephyr/`:

- `CMakeLists.txt`
- `prj.conf`
- `README.md`
- `src/main.c`
- `src/<Machine>_smf.h`
- `src/<Machine>_smf.c`
- `src/<Machine>_hooks.c`

The Zephyr target uses Zephyr's State Machine Framework shape: `struct smf_ctx`, `SMF_CREATE_STATE`, `smf_set_initial()`, `smf_set_state()`, and `smf_run_state()`.

The generator enables `CONFIG_SMF=y` and automatically adds hierarchy-related Kconfig options when the model needs them:

- `CONFIG_SMF_ANCESTOR_SUPPORT=y` when the model contains parent/child states.
- `CONFIG_SMF_INITIAL_TRANSITION=y` when a composite state has generated initial child transitions.

### HDL

Generated under `chsm/hdl/`:

- `systemverilog/<Machine>_fsm.sv`
- `verilog/<Machine>_fsm.v`
- `vhdl/<Machine>_fsm.vhd`
- `README.md`

The HDL outputs are intentionally synthesizable flattened FSM views:

- CHSM states become encoded FSM states.
- CHSM events become an encoded `event` input sampled when `event_valid` is asserted.
- Guard hooks become input pins named `guard_<hook>`.
- Entry, exit, do, and action hooks become one-cycle pulse outputs named `pulse_<hook>`.
- Composite-state transitions are expanded to descendant states because synthesizable RTL does not have a direct runtime hierarchy mechanism.

## UI changes

The CHSM code-preview target selector now includes:

- Zephyr SMF source
- Zephyr SMF header
- Zephyr `prj.conf`
- SystemVerilog
- Verilog
- VHDL

The browser fallback generator also emits these targets so static/offline use keeps working when the Flask backend is unavailable.

## Verification

Executed from the final tree:

```text
python3 -m compileall -q .                                  PASS
node --check for web/backend/runtime JavaScript              PASS
python3 scripts/validate_chsm_codegen.py                    PASS
pytest -q -m "not integration and not browser and not slow"  251 passed, 90 skipped, 1 deselected
python3 scripts/sync_vscode_runtime.py                      PASS
```

`validate_chsm_codegen.py` now performs:

- portable C99 syntax check with GCC when available,
- Zephyr SMF generated C syntax check using minimal local stub Zephyr headers when the real Zephyr SDK is unavailable,
- static checks for SystemVerilog, Verilog, VHDL, and Zephyr generated artifacts.

## Not executed in this container

- `west build` against a real Zephyr workspace and target board.
- Vendor HDL simulation/synthesis tools such as Verilator, Icarus Verilog, GHDL, Questa, Vivado, Quartus, or Yosys.
- TypeScript `npx tsc --noEmit` because the container has TypeScript but lacks the required `@types/node` dependency.

