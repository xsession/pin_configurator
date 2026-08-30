# FPGA Bring-up / Configure Integration

## Scope

Pin Configurator now contains a dedicated FPGA lab workflow for initial hardware bring-up, configuration, nonvolatile programming, and reproducible smoke testing.

## Architecture

The implementation deliberately separates three concerns:

1. **Target model and command generation** in `src/fpga_bringup.py`.
2. **Allowlisted live hardware APIs** in the Flask and TypeScript backends.
3. **Dense bring-up cockpit UI** in `web/fpga-bringup.js` and `web/fpga-bringup.css`.

The primary live backend is openFPGALoader because it provides one cross-platform command surface across major FPGA vendors. Vendor-native Vivado and Quartus scripts are generated as artifacts for environments that require those tools.

## Bring-up ladder

The UI steers the operator through a safe-first sequence:

1. scan USB programmer probes;
2. detect the JTAG chain;
3. detect configuration flash;
4. configure SRAM/volatile fabric;
5. validate smoke-test behavior;
6. program nonvolatile flash with verify;
7. reset/power-cycle and validate autonomous boot;
8. capture the programming log and image hash.

Nonvolatile programming is deliberately excluded from the default generated `bringup.sh` and `bringup.ps1` scripts.

## Live operations

The backend exposes structured operations rather than arbitrary command execution:

- `scan_usb`
- `detect`
- `detect_flash`
- `program_sram`
- `program_flash`
- `reset`
- `read_dna`
- `read_xadc`
- `read_register`
- `dump_flash`
- `bulk_erase`

Bulk erase requires `confirm_destructive=true`. All programmer calls are executed as argv lists with `shell=False` semantics.

## Target and probe controls

The model supports:

- vendor
- openFPGALoader board profile
- cable profile
- FPGA part/package
- JTAG frequency
- chain index
- tool executable override
- USB serial
- VID/PID
- USB bus/device selector
- manual bit-bang JTAG pin mapping
- target flash selection
- external-flash mode
- flash offset
- verify/reset behavior

## Image inspection

FPGA programming images can be uploaded through both backends. The server stores the image in the application upload area and reports:

- filename and server path
- file size
- SHA-256
- recognized programming-image family based on extension
- a bounded ASCII header preview for diagnostics

Supported image extensions currently include `.bit`, `.bin`, `.mcs`, `.svf`, `.sof`, `.pof`, `.jic`, `.fs`, and `.jed`.

## I/O smoke-test generator

A minimal board validation design is generated in:

- SystemVerilog
- Verilog
- VHDL

The design contains a clock divider driving a selected LED and optional physical loopback pairs. Duplicate package-pin assignments are rejected.

Constraint output includes:

- AMD/Xilinx XDC
- Intel Quartus QSF + SDC
- Lattice LPF
- Gowin CST
- generic PCF

## Generated bring-up bundle

The downloadable ZIP contains, as applicable:

```text
bringup_manifest.json
README.md
commands/
  bringup.sh
  bringup.ps1
  vivado_program.tcl
  vivado_program.sh
  vivado_program.ps1
  quartus_program.sh
  quartus_program.ps1
smoke_test/
  fpga_bringup_smoke.sv
  fpga_bringup_smoke.v
  fpga_bringup_smoke.vhd
  constraints/
    amd_xilinx.xdc
    intel.qsf
    intel.sdc
    lattice.lpf
    gowin.cst
    generic.pcf
```

## Verification status

Pure generator and frontend-contract regression tests are included under:

- `tests/test_fpga_bringup.py`
- `tests/test_fpga_frontend_contract.py`

The current execution environment does not contain openFPGALoader, an HDL compiler/simulator, or the project Flask dependency, so no claim is made that real FPGA hardware was programmed here. Live hardware calls and full Flask API integration must be verified on a workstation with the project dependencies and the intended JTAG cable installed.
