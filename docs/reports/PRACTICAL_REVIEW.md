# Whole-project practical review and fixes

Date: 2026-08-28
Reviewed artifact: `pin_configurator-fpga-bringup-configure.zip`
Working tree: `pin_configurator` after the FPGA bring-up/configure integration

## Executive verdict

The project is in a usable development snapshot state. The local static and unit-level checks pass after this review, and the newly added FPGA bring-up workflow is better protected against accidental command/script misuse. I would still treat this as a **lab/development release**, not a field-proven production release, because real FPGA hardware programming, real Zephyr builds, browser visual regression, and vendor FPGA synthesis/programming flows were not executable in this container.

The most important practical fix was making the TypeScript backend's Python job runner lightweight enough to serve FPGA jobs without importing the Flask server at startup. Before the fix, environments missing Flask/Werkzeug could fail before reaching the FPGA module. After the fix, `fpga-capabilities` works through `backend_ts/job_runtime.py` without Flask installed.

## Review perspectives covered

- Repository/package layout and root documentation
- Python backend modules and FPGA command-generation safety
- TypeScript backend route safety and upload limits
- VS Code runtime synchronization
- Generated FPGA bring-up bundle safety
- CHSM/state-machine generators
- Zephyr/Arduino/PlatformIO static generation checks
- LVGL generator checks
- Test-suite health and skipped external dependencies
- Practical release/readiness risks

## Verification run after fixes

| Check | Result |
|---|---:|
| `python3 -m compileall -q .` | Passed |
| `node --check` over `web`, `backend_ts/dist`, and `vscode-extension/runtime` JavaScript | Passed |
| `python3 scripts/sync_vscode_runtime.py` | Passed |
| `pytest -q tests/test_fpga_bringup.py tests/test_backend_ts_security.py tests/test_vscode_runtime_sync.py` | `20 passed, 1 skipped` |
| `pytest -q -m "not integration and not browser and not slow"` | `268 passed, 91 skipped, 1 deselected` |
| `python3 scripts/validate_chsm_codegen.py` | Passed; 24 generated files checked |
| `python3 scripts/validate_multitarget_codegen.py` | Passed static/generated contract checks |
| `node scripts/validate_lvgl_framework_exports.js` | Passed; 27 GUI framework export files generated |
| `python3 -m pip install -e . --dry-run` | Blocked by no network / missing PyPI build dependencies in this container |
| `python3 -m pip install -e . --dry-run --no-build-isolation` | Metadata prepared, then blocked by no network / missing Flask dependency |

## Fixed issues

### F1. TypeScript FPGA jobs depended on Flask/Werkzeug at job-runtime startup

**Severity:** High  
**Area:** TypeScript backend bridge, FPGA workflow availability

`backend_ts/job_runtime.py` imported `werkzeug`, `server.py`, and state-restore helpers at module import time. Since `server.py` imports Flask, even FPGA-only jobs could fail in a lightweight environment before reaching `src/fpga_bringup.py`.

**Fix applied:**

- Moved Flask/server/state imports behind MCU/sensor parse paths.
- Added a small fallback `secure_filename()` for environments where Werkzeug is unavailable.
- Removed unconditional state restore from job-runtime startup.
- Added a regression test that executes `backend_ts/job_runtime.py` with `fpga-capabilities` and confirms it works as a lightweight job.

### F2. FPGA generated scripts accepted control characters in path-like fields

**Severity:** High  
**Area:** FPGA command/script generation safety

Live FPGA operations already used argv lists with `shell=False`, but generated shell, PowerShell, and Vivado/Quartus artifact scripts could be weakened by newline/control characters in path-like fields.

**Fix applied:**

- Hardened `_clean_text()` to reject ASCII control characters, including CR/LF and NUL.
- Added tests that reject control characters in `bitstream` and `hw_server_url` fields.

### F3. FPGA vendor command files had weak PowerShell/Tcl quoting

**Severity:** High  
**Area:** FPGA vendor artifact safety/reproducibility

The generated Vivado Tcl and Quartus PowerShell snippets interpolated some values directly. This was less robust than the live argv path and could break with spaces or quote-sensitive characters.

**Fix applied:**

- Added dedicated PowerShell single-quote formatting.
- Added Tcl brace quoting for Vivado path/server fields.
- Fixed Quartus shell script quoting so `p;<image path>` is quoted as one operation argument.
- Changed generated PowerShell command plans to use literal PowerShell arguments instead of `cmd.exe` display quoting.
- Added regression tests for spaced FPGA image paths in POSIX shell, PowerShell, and Vivado Tcl outputs.

### F4. TypeScript upload route lacked an explicit file-size limit

**Severity:** Medium  
**Area:** TypeScript backend safety/resource limits

Flask had a 100 MB upload limit, while the TypeScript backend's multer upload path had no matching limit.

**Fix applied:**

- Added `MAX_UPLOAD_BYTES = 100 * 1024 * 1024` to the TypeScript backend.
- Applied `limits: { fileSize: MAX_UPLOAD_BYTES }` to multer.
- Added static regression coverage for source and generated JS.

### F5. Python job-runtime exceptions exposed tracebacks by default

**Severity:** Medium  
**Area:** API error hygiene

The Python job runner returned full tracebacks on unhandled exceptions. That is useful while debugging, but too noisy and potentially sensitive for normal local service operation.

**Fix applied:**

- Default 500 responses now return only `{"error": "..."}`.
- Full tracebacks are returned only when `PIN_CONFIGURATOR_DEBUG_JOBS=1` is set.
- Added a regression test that checks tracebacks are not exposed by default.

### F6. README and metadata lagged behind the FPGA feature set

**Severity:** Medium  
**Area:** Documentation/release usability

The README listed Zephyr/Arduino/PlatformIO/CHSM/LVGL capabilities but did not describe the FPGA bring-up/configure workflow. A stale orphan GUI-import bullet was also left after the license section.

**Fix applied:**

- Added FPGA Bring-up / Configure to the capability list.
- Added an FPGA workflow section with safety guidance.
- Added openFPGALoader and vendor FPGA tools to optional requirements.
- Added FPGA generated artifacts to the generated-output section.
- Removed the orphan stale bullet.
- Updated `pyproject.toml` description and keywords to include FPGA/JTAG.

### F7. `.gitignore` was too minimal for practical development

**Severity:** Low/Medium  
**Area:** Repository hygiene

The previous `.gitignore` only covered `.venv/` and `__pycache__/`, making it easy to accidentally stage test caches, uploads, generated zips, vendor FPGA artifacts, and build products.

**Fix applied:**

- Expanded `.gitignore` for Python caches, Node modules, local uploads, review/release archives, FPGA programming images, Zephyr build output, and common IDE/OS files.

### F8. Documentation index did not point to the latest FPGA and practical review reports

**Severity:** Low  
**Area:** Documentation navigation

`docs/INDEX.md` did not surface the new FPGA report or this whole-project review.

**Fix applied:**

- Added links to `reports/FPGA_BRINGUP_CONFIGURE.md` and `reports/PRACTICAL_REVIEW.md`.

## Remaining risks / not fixed here

### R1. Real hardware and vendor-tool verification is still required

This container has no attached JTAG cable, FPGA board, openFPGALoader, Vivado, Quartus, Yosys/nextpnr toolchain, Zephyr workspace, Arduino CLI, PlatformIO, or browser automation runtime. Therefore the following remain external verification gates:

- `openFPGALoader --scan-usb`
- JTAG chain detection on the intended cable/board
- volatile SRAM FPGA configuration
- external flash detect/program/verify
- Vivado Hardware Manager programming
- Quartus Programmer programming
- HDL synthesis/place-route for generated smoke tests
- `west build` for generated Zephyr projects
- Arduino CLI / PlatformIO real compile runs
- browser visual regression screenshots

### R2. Generated scaffold TODOs are expected but should be labeled in release notes

The codebase intentionally emits TODO comments in generated driver skeletons, LVGL framework starters, state-machine hooks, and protocol examples. These are not unfinished application code paths, but they can look like project debt in a raw grep. Keep generated-scaffold TODOs distinct from source-code TODOs in future reports.

### R3. Large generated frontend/runtime snapshots may slow review and packaging

`web/main-live.js`, VS Code runtime copies, and generated board JSON snapshots are large. They are useful for a self-contained artifact, but future release packaging should clearly distinguish source packages from runtime bundles.

### R4. Historical reports include older failed states

The `docs/reports/` tree intentionally preserves old review and fix reports, some of which describe failures that are now fixed. This report should be treated as the current practical review for this package snapshot.

## Changed files of interest

- `src/fpga_bringup.py`
- `tests/test_fpga_bringup.py`
- `backend_ts/job_runtime.py`
- `backend_ts/src/server.ts`
- `backend_ts/dist/server.js`
- `tests/test_backend_ts_security.py`
- `README.md`
- `docs/INDEX.md`
- `docs/reports/PRACTICAL_REVIEW.md`
- `.gitignore`
- `pyproject.toml`
- synchronized files under `vscode-extension/runtime/`

## Recommended next checks on a real workstation

1. Install the Python package with full dependencies in a fresh virtual environment.
2. Run the TypeScript backend build with `npm install && npm run build` in `backend_ts`.
3. Run the VS Code extension build with `npm install && npm run build` in `vscode-extension`.
4. Connect a known board and run the FPGA tab sequence: USB scan, JTAG detect, flash detect, SRAM configure, and only then flash program/verify.
5. Build at least one generated Zephyr target using a real Zephyr workspace and the intended SDK version.
6. Capture browser screenshots for the main tabs at 1366x768 and 1920x1080.
