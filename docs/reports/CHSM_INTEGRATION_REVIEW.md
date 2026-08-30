# CHSM Integration, Comparison, UI/UX Review, and Fix Report

## Scope

This pass integrates a Pin Configurator-native **State Machine / CHSM** workbench based on the concepts in `xsession/chsm` branch `feature/multi_lang_sm_gen`, compared against `jszeman/chsm` upstream, and keeps it as one unified codebase inside this repository instead of a disconnected legacy sub-application.

## Source comparison

### `xsession/chsm` feature branch

Observed public repository structure and documentation show:

- The repository is a fork of `jszeman/chsm`.
- The feature branch contains a `gui/` application area with backend and web frontend pieces.
- The branch adds language-oriented generator/runtime directories for C, Java, JavaScript, and Python.
- The README describes a browser-style editor for hierarchical state machines, an HTML/application model, generated code, and CHSM runtime framework ideas such as run-to-completion dispatch and interrupt-safe event-generation concepts.

### `jszeman/chsm` upstream

Observed upstream structure and documentation show:

- `cgen/` and `crf/` are the canonical upstream pieces.
- Upstream focuses strongly on C/C99 embedded state-machine generation and a compact runtime framework.
- Important design ideas include precalculated transition paths, flattening, Jinja-driven generation, Draw.io export, job descriptor based output generation, run-to-completion behavior, event queues, deferral/recall, and Unity-oriented tests.

### Unified design decision

The Pin Configurator integration does **not** vendor the old Eel/standalone CHSM GUI as a second app. Instead it extracts the stable ideas into a repository-local unified architecture:

- Python backend model and generator: `src/chsm_unified.py`
- Browser editor tab: `web/chsm-editor.js`
- Project persistence field: `chsm_workspace`
- Flask API endpoints:
  - `POST /api/chsm/validate`
  - `POST /api/chsm/generate`
- Generated project files flow through the existing Pin Configurator output panel.
- VS Code runtime is synchronized through the existing runtime staging script.

This gives the project one state-machine data model, one save format, one test suite, and one UI shell.

## Functional issues found and fixed

| ID | Finding | Risk | Fix |
|---|---|---|---|
| CHSM-FUNC-001 | Legacy CHSM concepts were not represented in Pin Configurator project files. | State-machine work could not be saved with pin/LVGL/project configuration. | Added `chsm_workspace` to project model save/load. |
| CHSM-FUNC-002 | No state-machine tab existed in the main shell. | CHSM generator would remain a separate workflow. | Added a first-class `State Machine / CHSM` workspace tab. |
| CHSM-FUNC-003 | No unified JSON IR existed for CHSM concepts. | Multi-language generation would diverge by target. | Added normalized `model.chsm.json` schema with states, transitions, events, hooks, settings, and validation findings. |
| CHSM-FUNC-004 | Composite-state transitions must apply to descendant active states. | A transition on a parent state such as `active --STOP--> idle` would fail in generated reference targets. | C, Python, JavaScript, and Java generators now emit/expand transition source coverage. |
| CHSM-FUNC-005 | Guard hooks were initially classified using naming heuristics. | A guard like `door_closed` could be declared `void` in C but used as a boolean expression. | Header generation now derives guard return type from actual transition guard usage. |
| CHSM-FUNC-006 | No local codegen validation command existed. | Regression checks required knowing multiple internal test commands. | Added `scripts/validate_chsm_codegen.py`. |
| CHSM-FUNC-007 | Output was not integrated into the existing generated-files panel. | Users would have to manually copy artifacts from a CHSM-only preview. | `generatedFragments.chsm.files` now participates in normal output collection. |
| CHSM-FUNC-008 | Browser/static mode needed an offline fallback. | The tab would be unusable without Flask or inside static VS Code runtime mode. | Browser generator mirrors the backend artifact family and falls back when the API is unavailable. |

## UI/UX issues found and fixed

| ID | Finding | Risk | Fix |
|---|---|---|---|
| CHSM-UX-001 | A state-machine editor needs multiple coordinated views, not only text generation. | User cannot understand hierarchy, active state, or transition ownership. | Added three-pane workbench: outline, SVG canvas, inspector/simulator/code preview. |
| CHSM-UX-002 | State-machine changes need reversible editing. | Accidental graph edits are costly. | Added undo/redo history. |
| CHSM-UX-003 | Large machines require search/filtering. | Outline becomes slow to scan. | Added search box over state/transition outline. |
| CHSM-UX-004 | Validation must be visible during editing. | Users discover invalid machines only at build time. | Added live validation summary and findings list. |
| CHSM-UX-005 | Hierarchical transitions are easy to misunderstand. | A parent transition may look unused while active child states handle it. | Canvas/simulator uses expanded transition sources and highlights active state. |
| CHSM-UX-006 | Users need code-level feedback. | Generated output cannot be inspected before export. | Added code target selector and preview. |
| CHSM-UX-007 | Migration from existing diagrams/text should be possible. | Users must recreate state machines by hand. | Added JSON and loose `source -> target : EVENT` import. |
| CHSM-UX-008 | Keyboard users need basic interactions. | The tab would be mouse-only. | Canvas elements are focusable and Delete/Backspace/Undo/Redo keyboard paths are covered in the editor. |

## Added user-facing features

- New workspace: **State Machine / CHSM**.
- Sample hierarchical traffic-light controller.
- Add normal state, composite state, and transition.
- Select/edit state and transition properties.
- Hierarchy support through `parent` state IDs.
- Entry, exit, do, guard, and action hooks.
- Deferrable flags and notes fields in the model.
- Live validation for missing parents, cycles, missing endpoints, missing events, conflicts, unreachable states, and dead-end states.
- Run-to-completion simulator with event buttons.
- Generated C99 header/source and hook template.
- Generated Arduino, Python, JavaScript, and Java reference implementations.
- Generated PlantUML, Mermaid, and Graphviz DOT docs.
- Generated canonical `model.chsm.json`.

## Verification summary

Executed from the final working tree:

```text
python3 -m compileall -q .
find web -maxdepth 1 -name '*.js' -print0 | xargs -0 -n1 node --check
pytest -q tests/test_chsm_unified_codegen.py tests/test_chsm_frontend_contract.py tests/test_chsm_api.py
python3 scripts/validate_chsm_codegen.py
gcc -std=c99 -Wall -Wextra -Werror -c demo/chsm_state_machine_workbench/chsm/TrafficLightController.c
pytest -q -m "not browser and not slow and not integration"
python3 scripts/sync_vscode_runtime.py
```

External browser visual tests were not executed in this container. TypeScript package checks were not executed because the required `node_modules` directories are absent in this environment.

## Remaining future work

Full upstream CHSM parity would still require:

- Real graphical edge routing and drag editing for transition endpoints.
- Full Draw.io import/export compatibility.
- C runtime framework import or adapter layer for upstream CRF event queues, deferral queues, and generated job descriptors.
- Native simulator timeline and event queue visualization.
- Round-trip import of existing CHSM HTML applications.
- Template editor for custom target languages.
