# CANopenEditor clean-room implementation in Pin Configurator

Date: 2026-08-30

## Scope

This update implements the useful workflow ideas from the public CANopenNode/CANopenEditor project without copying its C# source or UI implementation. The integration extends the existing Pin Configurator CANopen tab from a single-node EDS/DCF editor into a broader clean-room CANopen authoring workflow.

## Public behavior model used

The clean-room model is based on public project documentation and CANopen/CANopenNode behavior, not on direct source reuse:

- CANopenEditor is documented as an Object Dictionary editor that imports EDS/XDD and exports EDS/XDD, documentation, CANopenNode C files and related formats.
- Its GUI documentation highlights multiple devices, EDS/DCF/XDC open/save, OD exploration, adding/deleting OD entries, profile insertion, PDO mapping from dropdown-compatible objects, network object saving, network PDO reports, modules, and DCF value editing.
- CANopenNode documentation describes XDD as the XML device-description format, XDC as configured-device data, and CANopenNode using XML as a data source for Object Dictionary generation.

## Implemented Pin Configurator features

### Single-node object dictionary authoring

Already-present functionality was retained and hardened:

- Node identity, vendor/product/revision/serial fields.
- Node-ID, bitrate, heartbeat and SYNC values.
- Object Dictionary entries with index/sub-index, object type, data type, access type, default value, description and PDO mapping flags.
- RPDO/TPDO mapping with 64-bit classic CANopen payload validation.
- Synthesized PDO communication and mapping objects under `0x1400/0x1600` and `0x1800/0x1A00`.

### New XDD/XDC XML support

Added clean-room XML export/import:

- `export_xdd(project)` emits `xdd/device.xdd`.
- `export_xdc(project)` emits `xdc/device.xdc` with commissioning data such as Node-ID and bitrate.
- `import_xdd_text(text)` round-trips the generated XML back into the internal project model.
- The XML follows the public ISO15745/CANopen XML shape at a practical level and stores Pin Configurator round-trip metadata in explicit `pincfg` properties.

### Profile/template insertion

Added reusable profile helpers inspired by the editor workflow where profiles can be inserted into a project:

- `communication-minimal`
- `cia-401-digital-io`
- `cia-402-minimal-drive`

The web tab exposes these through an **Insert profile template** selector and **Apply template** action.

### Network PDO reporting

Added a network-report path so a single node or a future multi-device payload can produce a network PDO matrix:

- Node summary table.
- Per-node PDO table with direction, COB-ID, byte use and mapped objects.
- Generated into `reports/network_pdo_report.md`.
- Exposed through `/api/canopen/network-report` and the **Network PDO report** button.

### Documentation and generated bundle expansion

Generated bundles now include:

- `eds/device.eds`
- `dcf/device.dcf`
- `xdd/device.xdd`
- `xdc/device.xdc`
- `project/canopen_project.json`
- `reports/pdo_report.md`
- `reports/network_pdo_report.md`
- `docs/object_dictionary.md`
- `scripts/sdo_init.py`
- `canopennode/*_od_snapshot.h`
- `canopennode/*_od_snapshot.c`
- `canopennode/README_CANopenNode_export.md`
- `zephyr_canopen/` starter notes and config fragment

The CANopenNode C output remains intentionally labeled as a review-friendly snapshot, not an exact copy of upstream CANopenEditor's stack-specific generator.

## API additions

Flask and TypeScript backend routes were extended with:

- `POST /api/canopen/import-xdd`
- `POST /api/canopen/export-xdd`
- `POST /api/canopen/export-xdc`
- `POST /api/canopen/apply-profile`
- `POST /api/canopen/network-report`

Existing routes remain compatible:

- `GET /api/canopen/capabilities`
- `POST /api/canopen/validate`
- `POST /api/canopen/import-eds`
- `POST /api/canopen/export-eds`
- `POST /api/canopen/export-dcf`
- `POST /api/canopen/artifacts`
- `POST /api/canopen/bundle`

## Files changed

Primary implementation:

- `src/canopen_editor.py`
- `server.py`
- `backend_ts/job_runtime.py`
- `backend_ts/src/python_jobs.ts`
- `backend_ts/src/server.ts`
- `backend_ts/dist/server.js`
- `web/index.html`
- `web/canopen-editor.js`
- `vscode-extension/runtime/`

Tests and docs:

- `tests/test_canopen_editor.py`
- `tests/test_canopen_frontend_contract.py`
- `README.md`
- `docs/INDEX.md`
- `docs/CANOPENEDITOR_CLEANROOM_IMPLEMENTATION.md`

## Verification

Focused checks:

```text
python3 -m compileall -q .
node --check web/canopen-editor.js
node --check web/main.js
node --check backend_ts/dist/server.js
pytest -q tests/test_canopen_editor.py tests/test_canopen_frontend_contract.py
```

Result:

```text
11 passed, 1 skipped
```

Broad regression:

```text
pytest -q -m "not integration and not browser and not slow"
```

Result:

```text
295 passed, 95 skipped, 1 deselected
```

Additional validators:

```text
python3 scripts/validate_chsm_codegen.py
python3 scripts/validate_multitarget_codegen.py
node scripts/validate_lvgl_framework_exports.js
```

All passed.

## Not executed here

- Live CAN bus communication.
- Real SDO writes to hardware.
- Full CiA conformance validation.
- External Vector/EDSchecker validation.
- Official CANopenEditor binary comparison.
- Zephyr `west build`.
- Browser screenshot regression.

## Practical next steps

1. Add a true multi-node network editor UI where several EDS/XDD projects can be loaded side-by-side.
2. Add XDD/XDC schema validation hook using `xmlstarlet` or a bundled user-provided CiA schema path.
3. Add CANopenNode exact-generation bridge mode that invokes an installed official CANopenEditor CLI if the user wants byte-for-byte stack-specific output.
4. Add live CAN adapter mode later: NMT, heartbeat monitor, SDO upload/download and PDO sniffing should stay behind explicit hardware/permission gates.
