# Pin Configurator CHSM Zephyr + HDL Output Upgrade Report

## Completed

Added State Machine / CHSM output support for:

- Zephyr-specific SMF projects
- SystemVerilog
- Verilog-2001
- VHDL

## Main changed areas

- `src/chsm_unified.py`
  - Zephyr SMF generators
  - HDL generators
  - artifact bundle expansion
  - README generation update
- `web/chsm-editor.js`
  - code-preview and static/offline generator support for Zephyr/HDL targets
- `web/index.html`
  - CHSM target selector additions and UI badges
- `tests/test_chsm_unified_codegen.py`
  - regression coverage for Zephyr/HDL artifacts, hierarchy, guard/action mapping
- `tests/test_chsm_frontend_contract.py`
  - frontend contract coverage for new generator functions
- `scripts/validate_chsm_codegen.py`
  - required artifact checks
  - C99 syntax check
  - Zephyr SMF syntax check with stub headers
  - HDL static checks
- `demo/chsm_state_machine_workbench/`
  - regenerated sample export fixture with 24 generated files
- `vscode-extension/runtime/`
  - synchronized runtime copy

## Generated Zephyr structure

```text
chsm/zephyr/
  CMakeLists.txt
  prj.conf
  README.md
  src/
    main.c
    <Machine>_smf.h
    <Machine>_smf.c
    <Machine>_hooks.c
```

## Generated HDL structure

```text
chsm/hdl/
  README.md
  systemverilog/<Machine>_fsm.sv
  verilog/<Machine>_fsm.v
  vhdl/<Machine>_fsm.vhd
```

## Verification

Passed:

```text
python3 -m compileall -q .
node --check for web/backend/runtime JavaScript
python3 scripts/validate_chsm_codegen.py
python3 scripts/sync_vscode_runtime.py
pytest -q -m "not integration and not browser and not slow"
```

Result:

```text
251 passed, 90 skipped, 1 deselected
```

Blocked / not executed here:

```text
west build
vendor HDL simulation/synthesis
npx tsc --noEmit
```

`npx tsc --noEmit` is blocked because `@types/node` is not installed in this container image.
