# CANopen Editor layout research and clean-room implementation spec

Date: 2026-08-28

## Research summary

The CANopen editor was designed as a clean-room workflow around public CANopen concepts and public tool behavior, not by copying another editor implementation.

Key public references reviewed:

- CiA 306 describes CANopen electronic device description formats, including EDS and DCF, and related network configuration formats: https://www.can-cia.org/can-knowledge/cia-306-series-electronic-device-description-edd
- CiA's CANopen knowledge pages describe the application layer, object dictionary, SDO/PDO/NMT protocols, and communication services: https://www.can-cia.org/can-knowledge/canopen
- CANopen profiles define standardized object dictionary ranges such as 0x6000-0x9FFF for profile-specific entries and 0x1000-0x1FFF for communication/profile parameters: https://www.can-cia.org/can-knowledge/canopen-profiles
- CANopenNode's object dictionary documentation explains EDS/DCF-style INI files, XDD projects, and using the OD editor as a data source for generated CANopenNode source files: https://canopennode.github.io/CANopenNode/md_doc_2objectDictionary.html
- CANopenEditor documents import/export targets such as EDS, DCF, XDD/XDC, CANopenNode Object Dictionary files, documentation, and PDO reports: https://canopennode.github.io/CANopenEditor/
- Python-canopen documents object dictionary import/export for EDS/DCF and live network operations, including SDO and PDO-specific handling: https://canopen.readthedocs.io/en/stable/od.html and https://canopen.readthedocs.io/en/stable/network.html
- Zephyr documents CANopenNode as a Zephyr module and points users to the sample object dictionary workflow under `samples/modules/canopennode/objdict`: https://docs.zephyrproject.org/latest/develop/manifest/external/canopennode.html

## Layout conclusion

The most useful Pin Configurator tab layout is a dense three-pane engineering editor:

1. **Left pane: node + OD navigation**
   - Node-ID, bitrate, profile, heartbeat, SYNC period, identity object fields.
   - OD range chips: communication profile, manufacturer-specific, standardized profile, reserved.
   - Quick add/import/sample controls.

2. **Center pane: OD table + selected-object editor + PDO packing**
   - Spreadsheet-like Object Dictionary table with index, sub-index, name, object type, data type, access, PDO mapping and default value.
   - Selected-object detail editor directly below the table to avoid modal workflows.
   - PDO cards that show COB-ID, transmission type, 64-bit payload budget, and mapped objects.

3. **Right pane: validation + EDS/DCF/generated outputs**
   - Always-visible static validation warnings/errors.
   - EDS/DCF text export and paste-import box.
   - Generated artifacts preview and bundle download.
   - Practical workflow checklist to prevent unsafe SDO/PDO changes.

This layout is optimal for embedded bring-up because CANopen configuration is a cross-reference-heavy task: users need to see Object Dictionary entries, PDO payload budget, and export/validation status at the same time.

## Implemented clean-room functionality

- CANopen Editor tab in the main workspace selector and legacy tab strip.
- Object Dictionary normalization and validation backend.
- Node identity / heartbeat / SYNC settings.
- Application object editing for 0x2000+ manufacturer-specific range.
- PDO map model for RPDO/TPDO with 64-bit classic CANopen payload validation.
- EDS export.
- DCF export with node commissioning values.
- Basic EDS/DCF paste import.
- SDO initialization script generation using python-canopen style operations.
- CANopenNode-readable OD snapshot C/H files.
- Zephyr CANopenNode starter notes and prj.conf overlay fragment.
- Generated bundle ZIP.
- Flask routes and TypeScript-backend job routes.
- VS Code runtime sync support.

## Deliberate limits

- This does not implement a full CiA conformance checker.
- Exact CANopenNode `OD.c`/`OD.h` generation is provided as a readable snapshot, not a replacement for the official CANopenNode/CANopenEditor generator pipeline.
- Live CAN bus SDO writes are generated as a script but not executed by the web app.
- EDS import is intentionally conservative and targets common INI object sections.
