"""FPGA bring-up, configuration, diagnostics, and smoke-test generation.

The module intentionally keeps the hardware execution surface small:
commands are assembled as argv lists and executed without a shell.  The primary
cross-vendor backend is openFPGALoader; vendor-native command files are emitted
as reproducible artifacts for workflows that need Vivado or Quartus.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
from typing import Any, Iterable
import zipfile


OPENFPGALOADER_OPERATIONS = {
    "scan_usb",
    "detect",
    "detect_flash",
    "program_sram",
    "program_flash",
    "reset",
    "read_dna",
    "read_xadc",
    "read_register",
    "dump_flash",
    "bulk_erase",
}

TOOL_CANDIDATES: dict[str, tuple[str, ...]] = {
    "openFPGALoader": ("openFPGALoader", "openFPGALoader.exe"),
    "vivado": ("vivado", "vivado.bat", "vivado.exe"),
    "quartus_pgm": ("quartus_pgm", "quartus_pgm.exe"),
    "yosys": ("yosys", "yosys.exe"),
    "nextpnr_xilinx": ("nextpnr-xilinx", "nextpnr-xilinx.exe"),
    "nextpnr_ecp5": ("nextpnr-ecp5", "nextpnr-ecp5.exe"),
    "nextpnr_ice40": ("nextpnr-ice40", "nextpnr-ice40.exe"),
    "nextpnr_gowin": ("nextpnr-gowin", "nextpnr-gowin.exe"),
}

TOOL_VERSION_ARGS = {
    "openFPGALoader": ("--version",),
    "vivado": ("-version",),
    "quartus_pgm": ("--version",),
    "yosys": ("-V",),
    "nextpnr_xilinx": ("--version",),
    "nextpnr_ecp5": ("--version",),
    "nextpnr_ice40": ("--version",),
    "nextpnr_gowin": ("--version",),
}

VENDOR_ALIASES = {
    "xilinx": "amd",
    "amd": "amd",
    "amd/xilinx": "amd",
    "altera": "intel",
    "intel": "intel",
    "intel/altera": "intel",
    "lattice": "lattice",
    "gowin": "gowin",
    "efinix": "efinix",
    "anlogic": "anlogic",
    "colognechip": "colognechip",
    "cologne-chip": "colognechip",
    "generic": "generic",
    "": "generic",
}


def _clean_text(value: Any, max_len: int = 256) -> str:
    text = str(value or "").strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Control characters are not allowed")
    if len(text) > max_len:
        raise ValueError(f"Value is too long (max {max_len} characters)")
    return text


def _clean_token(value: Any, field: str, max_len: int = 128) -> str:
    text = _clean_text(value, max_len)
    if text and not re.fullmatch(r"[A-Za-z0-9_.:+/@-]+", text):
        raise ValueError(f"Invalid characters in {field}")
    return text


def _int_value(value: Any, field: str, *, minimum: int = 0, maximum: int = 2**31 - 1, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        result = int(str(value), 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def normalize_vendor(value: Any) -> str:
    key = _clean_text(value, 40).lower().replace(" ", "")
    return VENDOR_ALIASES.get(key, key or "generic")


def normalize_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}
    config: dict[str, Any] = {
        "backend": _clean_token(raw.get("backend") or "openfpgaloader", "backend", 40).lower(),
        "vendor": normalize_vendor(raw.get("vendor")),
        "board": _clean_token(raw.get("board"), "board"),
        "cable": _clean_token(raw.get("cable"), "cable"),
        "fpga_part": _clean_token(raw.get("fpga_part"), "fpga_part"),
        "bitstream": _clean_text(raw.get("bitstream"), 2048),
        "secondary_bitstream": _clean_text(raw.get("secondary_bitstream"), 2048),
        "jtag_frequency": _int_value(raw.get("jtag_frequency"), "jtag_frequency", maximum=100_000_000, default=0),
        "chain_index": _int_value(raw.get("chain_index"), "chain_index", maximum=255, default=0),
        "flash_offset": _int_value(raw.get("flash_offset"), "flash_offset", maximum=0xFFFFFFFF, default=0),
        "flash_size": _int_value(raw.get("flash_size"), "flash_size", maximum=0xFFFFFFFF, default=0),
        "target_flash": _clean_token(raw.get("target_flash") or "", "target_flash", 20).lower(),
        "external_flash": bool(raw.get("external_flash", False)),
        "verify": bool(raw.get("verify", True)),
        "reset_after": bool(raw.get("reset_after", True)),
        "skip_reset": bool(raw.get("skip_reset", False)),
        "skip_load_bridge": bool(raw.get("skip_load_bridge", False)),
        "usb_serial": _clean_token(raw.get("usb_serial"), "usb_serial"),
        "vid": _clean_token(raw.get("vid"), "vid", 16),
        "pid": _clean_token(raw.get("pid"), "pid", 16),
        "busdev_num": _clean_token(raw.get("busdev_num"), "busdev_num", 32),
        "device": _clean_text(raw.get("device"), 1024),
        "pins": _clean_token(raw.get("pins"), "pins", 128),
        "read_register": _clean_token(raw.get("read_register"), "read_register", 64),
        "dump_file": _clean_text(raw.get("dump_file"), 2048),
        "confirm_destructive": bool(raw.get("confirm_destructive", False)),
        "tool_path": _clean_text(raw.get("tool_path"), 2048),
        "hw_server_url": _clean_text(raw.get("hw_server_url") or "localhost:3121", 256),
        "io_standard": _clean_token(raw.get("io_standard") or "LVCMOS33", "io_standard", 64),
        "clock_hz": _int_value(raw.get("clock_hz"), "clock_hz", maximum=2_000_000_000, default=50_000_000),
        "clock_pin": _clean_token(raw.get("clock_pin"), "clock_pin", 64),
        "led_pin": _clean_token(raw.get("led_pin"), "led_pin", 64),
        "reset_pin": _clean_token(raw.get("reset_pin"), "reset_pin", 64),
        "reset_active_low": bool(raw.get("reset_active_low", True)),
    }
    pairs = []
    for entry in raw.get("loopbacks") or []:
        if not isinstance(entry, dict):
            continue
        input_pin = _clean_token(entry.get("input_pin"), "loopback input_pin", 64)
        output_pin = _clean_token(entry.get("output_pin"), "loopback output_pin", 64)
        if input_pin or output_pin:
            if not input_pin or not output_pin:
                raise ValueError("Each loopback requires both input_pin and output_pin")
            pairs.append({"input_pin": input_pin, "output_pin": output_pin})
    config["loopbacks"] = pairs[:16]
    return config


def _which_any(candidates: Iterable[str]) -> str | None:
    for candidate in candidates:
        located = shutil.which(candidate)
        if located:
            return located
    return None


def locate_tools(include_versions: bool = True) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for tool, candidates in TOOL_CANDIDATES.items():
        path = _which_any(candidates)
        entry: dict[str, Any] = {"available": bool(path), "path": path or "", "version": ""}
        if path and include_versions:
            try:
                proc = subprocess.run(
                    [path, *TOOL_VERSION_ARGS.get(tool, ("--version",))],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                text = (proc.stdout or proc.stderr or "").strip().splitlines()
                entry["version"] = text[0][:240] if text else ""
            except (OSError, subprocess.SubprocessError):
                pass
        result[tool] = entry
    return result


def _resolve_openfpgaloader(config: dict[str, Any]) -> str:
    explicit = config.get("tool_path") or ""
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.is_file():
            return str(candidate)
        located = shutil.which(explicit)
        if located:
            return located
        raise FileNotFoundError(f"openFPGALoader tool path not found: {explicit}")
    located = _which_any(TOOL_CANDIDATES["openFPGALoader"])
    return located or "openFPGALoader"


def _target_args(config: dict[str, Any]) -> list[str]:
    args: list[str] = []
    if config["board"]:
        args.extend(["-b", config["board"]])
    elif config["cable"]:
        args.extend(["-c", config["cable"]])
    if config["fpga_part"]:
        args.extend(["--fpga-part", config["fpga_part"]])
    if config["jtag_frequency"]:
        args.extend(["--freq", str(config["jtag_frequency"])])
    if config["chain_index"]:
        args.extend(["--index-chain", str(config["chain_index"])])
    if config["usb_serial"]:
        args.extend(["--usb-serial-num", config["usb_serial"]])
    if config["vid"]:
        args.extend(["--vid", config["vid"]])
    if config["pid"]:
        args.extend(["--pid", config["pid"]])
    if config["busdev_num"]:
        args.extend(["--busdev-num", config["busdev_num"]])
    if config["device"]:
        args.extend(["--device", config["device"]])
    if config["pins"]:
        args.extend(["--pins", config["pins"]])
    return args


def build_openfpgaloader_command(raw: dict[str, Any], operation: str) -> list[str]:
    config = normalize_config(raw)
    operation = _clean_token(operation, "operation", 64).lower()
    if operation not in OPENFPGALOADER_OPERATIONS:
        raise ValueError(f"Unsupported FPGA operation: {operation}")

    executable = _resolve_openfpgaloader(config)
    args = [executable]
    if operation == "scan_usb":
        return [executable, "--scan-usb"]

    args.extend(_target_args(config))
    bitstream = config["bitstream"]

    if operation == "detect":
        args.append("--detect")
    elif operation == "detect_flash":
        args.extend(["--detect", "-f"])
    elif operation == "program_sram":
        if not bitstream:
            raise ValueError("A bitstream path is required for SRAM configuration")
        args.extend(["-m", bitstream])
        if config["reset_after"]:
            args.append("-r")
    elif operation == "program_flash":
        if not bitstream:
            raise ValueError("A bitstream path is required for flash programming")
        args.append("-f")
        if config["external_flash"]:
            args.append("--external-flash")
        if config["target_flash"]:
            if config["target_flash"] not in {"primary", "secondary", "both"}:
                raise ValueError("target_flash must be primary, secondary, or both")
            args.extend(["--target-flash", config["target_flash"]])
        if config["flash_offset"]:
            args.extend(["--offset", str(config["flash_offset"])])
        if config["verify"]:
            args.append("--verify")
        if config["skip_reset"]:
            args.append("--skip-reset")
        elif config["reset_after"]:
            args.append("-r")
        if config["skip_load_bridge"]:
            args.append("--skip-load-bridge")
        args.append(bitstream)
    elif operation == "reset":
        args.append("-r")
    elif operation == "read_dna":
        args.append("--read-dna")
    elif operation == "read_xadc":
        args.append("--read-xadc")
    elif operation == "read_register":
        if not config["read_register"]:
            raise ValueError("read_register value is required")
        args.extend(["--read-register", config["read_register"]])
    elif operation == "dump_flash":
        if not config["dump_file"]:
            raise ValueError("dump_file is required")
        if not config["flash_size"]:
            raise ValueError("flash_size is required")
        args.extend(["--dump-flash", "--file-size", str(config["flash_size"])])
        if config["external_flash"]:
            args.append("--external-flash")
        if config["flash_offset"]:
            args.extend(["--offset", str(config["flash_offset"])])
        args.append(config["dump_file"])
    elif operation == "bulk_erase":
        if not config["confirm_destructive"]:
            raise ValueError("Bulk erase requires confirm_destructive=true")
        args.append("--bulk-erase")
        if config["external_flash"]:
            args.append("--external-flash")

    return args


def _powershell_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _tcl_brace_quote(value: str) -> str:
    normalized = value.replace("\\", "/")
    return "{" + normalized.replace("{", "\\{").replace("}", "\\}") + "}"


def command_display(argv: list[str], platform: str = "posix") -> str:
    if platform == "windows":
        return subprocess.list2cmdline(argv)
    if platform == "powershell":
        return " ".join(_powershell_single_quote(str(arg)) for arg in argv)
    return shlex.join(argv)


def build_operation_plan(raw: dict[str, Any]) -> dict[str, Any]:
    config = normalize_config(raw)
    operations = ["scan_usb", "detect", "detect_flash"]
    if config["bitstream"]:
        operations.extend(["program_sram", "program_flash"])
    if config["vendor"] == "amd":
        operations.extend(["read_dna", "read_xadc"])
    commands = []
    for operation in operations:
        try:
            argv = build_openfpgaloader_command(config, operation)
        except (ValueError, FileNotFoundError) as exc:
            commands.append({"operation": operation, "available": False, "error": str(exc), "argv": [], "display": ""})
        else:
            commands.append({
                "operation": operation,
                "available": True,
                "argv": argv,
                "display": command_display(argv),
                "display_windows": command_display(argv, "powershell"),
            })
    return {"config": config, "commands": commands, "warnings": validate_bringup_config(config)}


def validate_bringup_config(config: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if not config.get("board") and not config.get("cable"):
        warnings.append("No board or cable is selected; automatic cable selection may be ambiguous.")
    if config.get("jtag_frequency", 0) > 15_000_000:
        warnings.append("High JTAG frequency can be unreliable during first board bring-up; start lower if detection is unstable.")
    if config.get("external_flash") and not config.get("bitstream"):
        warnings.append("External-flash mode is enabled but no programming image is selected.")
    if config.get("vendor") == "amd" and config.get("fpga_part") and not config["fpga_part"].lower().startswith("xc"):
        warnings.append("The selected AMD/Xilinx vendor does not look consistent with the FPGA part name.")
    return warnings


def execute_openfpgaloader(raw: dict[str, Any], operation: str, timeout: int = 600) -> dict[str, Any]:
    config = normalize_config(raw)
    if operation in {"program_flash", "bulk_erase"} and not config.get("confirm_destructive"):
        raise ValueError(f"{operation} requires confirm_destructive=true")
    argv = build_openfpgaloader_command(config, operation)
    if operation in {"program_sram", "program_flash"}:
        bitstream = Path(config["bitstream"]).expanduser()
        if not bitstream.is_file():
            raise FileNotFoundError(f"Bitstream not found: {bitstream}")
    if operation == "dump_flash":
        output = Path(config["dump_file"]).expanduser()
        output.parent.mkdir(parents=True, exist_ok=True)

    try:
        proc = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=max(1, min(int(timeout), 3600)),
            env=os.environ.copy(),
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError("openFPGALoader was not found. Install it or set an explicit tool path.") from exc
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": None,
            "timed_out": True,
            "operation": operation,
            "argv": argv,
            "display": command_display(argv),
            "stdout": (exc.stdout or "") if isinstance(exc.stdout, str) else "",
            "stderr": (exc.stderr or "") if isinstance(exc.stderr, str) else "",
            "parsed": {},
        }

    combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "timed_out": False,
        "operation": operation,
        "argv": argv,
        "display": command_display(argv),
        "stdout": proc.stdout[-200_000:],
        "stderr": proc.stderr[-200_000:],
        "parsed": parse_programmer_output(combined),
    }


def parse_programmer_output(text: str) -> dict[str, Any]:
    devices: list[dict[str, str]] = []
    flashes: list[str] = []
    probes: list[str] = []
    seen_devices: set[tuple[str, str]] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if "idcode" in lower or "id code" in lower:
            id_match = re.search(r"0x[0-9a-fA-F]{8}", stripped)
            name_match = re.search(r"(?:model|device|name)\s*[:=]\s*([^,;]+)", stripped, re.I)
            item = {"idcode": id_match.group(0) if id_match else "", "name": name_match.group(1).strip() if name_match else stripped[:160]}
            key = (item["idcode"], item["name"])
            if key not in seen_devices:
                devices.append(item)
                seen_devices.add(key)
        if "flash" in lower and any(token in lower for token in ("jedec", "spi", "detected", "manufacturer", "model")):
            flashes.append(stripped[:240])
        if any(token in lower for token in ("ftdi", "cmsis-dap", "usb-blaster", "j-link", "digilent")) and any(token in lower for token in ("usb", "cable", "probe", "serial")):
            probes.append(stripped[:240])
    return {"devices": devices[:32], "flashes": flashes[:32], "probes": probes[:32]}


def inspect_bitstream(path_value: str) -> dict[str, Any]:
    path = Path(_clean_text(path_value, 2048)).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Bitstream not found: {path}")
    digest = sha256()
    with path.open("rb") as handle:
        header = handle.read(4096)
        digest.update(header)
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    suffix = path.suffix.lower()
    family = {
        ".bit": "AMD/Xilinx bitstream",
        ".bin": "raw binary configuration image",
        ".mcs": "Intel HEX/MCS configuration image",
        ".svf": "Serial Vector Format",
        ".sof": "Intel SRAM Object File",
        ".pof": "Intel Programmer Object File",
        ".jic": "Intel JTAG Indirect Configuration file",
        ".fs": "Gowin configuration image",
        ".jed": "JEDEC programming file",
    }.get(suffix, "configuration image")
    ascii_header = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in header[:256])
    return {
        "path": str(path.resolve()),
        "name": path.name,
        "size": path.stat().st_size,
        "sha256": digest.hexdigest(),
        "suffix": suffix,
        "format": family,
        "header_ascii": ascii_header,
    }


def _hdl_port_lines(config: dict[str, Any], language: str) -> tuple[list[str], list[str]]:
    ports: list[str] = []
    names: list[str] = []
    if config["clock_pin"]:
        names.append("clk")
        ports.append(("input logic clk" if language == "sv" else "input wire clk") if language != "vhdl" else "clk : in std_logic")
    if config["reset_pin"]:
        names.append("reset_n")
        ports.append(("input logic reset_n" if language == "sv" else "input wire reset_n") if language != "vhdl" else "reset_n : in std_logic")
    if config["led_pin"]:
        names.append("led")
        ports.append(("output logic led" if language == "sv" else "output wire led") if language != "vhdl" else "led : out std_logic")
    for index, _pair in enumerate(config["loopbacks"]):
        names.extend([f"loop_in_{index}", f"loop_out_{index}"])
        if language == "vhdl":
            ports.extend([f"loop_in_{index} : in std_logic", f"loop_out_{index} : out std_logic"])
        elif language == "sv":
            ports.extend([f"input logic loop_in_{index}", f"output logic loop_out_{index}"])
        else:
            ports.extend([f"input wire loop_in_{index}", f"output wire loop_out_{index}"])
    return ports, names


def generate_smoke_test(raw: dict[str, Any]) -> dict[str, str]:
    config = normalize_config(raw)
    if not config["clock_pin"]:
        raise ValueError("clock_pin is required for the FPGA smoke test")
    if not config["led_pin"]:
        raise ValueError("led_pin is required for the FPGA smoke test")
    _validate_unique_pins(config)

    sv_ports, _ = _hdl_port_lines(config, "sv")
    v_ports, _ = _hdl_port_lines(config, "v")
    vh_ports, _ = _hdl_port_lines(config, "vhdl")
    sv_port_block = ",\n  ".join(sv_ports)
    v_port_block = ",\n  ".join(v_ports)
    vh_port_block = ";\n    ".join(vh_ports)
    reset_cond = "!reset_n" if config["reset_pin"] and config["reset_active_low"] else ("reset_n" if config["reset_pin"] else "1'b0")
    loop_sv = "\n".join(f"  assign loop_out_{i} = loop_in_{i};" for i, _ in enumerate(config["loopbacks"]))
    loop_vhdl = "\n".join(f"  loop_out_{i} <= loop_in_{i};" for i, _ in enumerate(config["loopbacks"]))

    sv = f"""// Generated FPGA bring-up smoke test.\nmodule fpga_bringup_smoke(\n  {sv_port_block}\n);\n  logic [27:0] counter = '0;\n  always_ff @(posedge clk) begin\n    if ({reset_cond}) counter <= '0;\n    else counter <= counter + 1'b1;\n  end\n  assign led = counter[25];\n{loop_sv}\nendmodule\n"""
    verilog = f"""// Generated FPGA bring-up smoke test.\nmodule fpga_bringup_smoke(\n  {v_port_block}\n);\n  reg [27:0] counter = 28'd0;\n  always @(posedge clk) begin\n    if ({reset_cond}) counter <= 28'd0;\n    else counter <= counter + 1'b1;\n  end\n  assign led = counter[25];\n{loop_sv}\nendmodule\n"""
    reset_vhdl = "reset_n = '0'" if config["reset_pin"] and config["reset_active_low"] else ("reset_n = '1'" if config["reset_pin"] else "false")
    vhdl = f"""-- Generated FPGA bring-up smoke test.\nlibrary ieee;\nuse ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;\n\nentity fpga_bringup_smoke is\n  port (\n    {vh_port_block}\n  );\nend entity;\n\narchitecture rtl of fpga_bringup_smoke is\n  signal counter : unsigned(27 downto 0) := (others => '0');\nbegin\n  process(clk)\n  begin\n    if rising_edge(clk) then\n      if {reset_vhdl} then\n        counter <= (others => '0');\n      else\n        counter <= counter + 1;\n      end if;\n    end if;\n  end process;\n  led <= counter(25);\n{loop_vhdl}\nend architecture;\n"""

    artifacts = {
        "smoke_test/fpga_bringup_smoke.sv": sv,
        "smoke_test/fpga_bringup_smoke.v": verilog,
        "smoke_test/fpga_bringup_smoke.vhd": vhdl,
    }
    artifacts.update(_generate_constraints(config))
    return artifacts


def _validate_unique_pins(config: dict[str, Any]) -> None:
    assigned: list[tuple[str, str]] = []
    for name, key in (("clk", "clock_pin"), ("led", "led_pin"), ("reset_n", "reset_pin")):
        pin = config.get(key)
        if pin:
            assigned.append((name, pin))
    for index, pair in enumerate(config["loopbacks"]):
        assigned.extend([(f"loop_in_{index}", pair["input_pin"]), (f"loop_out_{index}", pair["output_pin"])])
    by_pin: dict[str, list[str]] = {}
    for signal, pin in assigned:
        by_pin.setdefault(pin.upper(), []).append(signal)
    duplicates = {pin: names for pin, names in by_pin.items() if len(names) > 1}
    if duplicates:
        detail = ", ".join(f"{pin}: {'/'.join(names)}" for pin, names in duplicates.items())
        raise ValueError(f"Duplicate package-pin assignments: {detail}")


def _generate_constraints(config: dict[str, Any]) -> dict[str, str]:
    io = config["io_standard"]
    clock_period_ns = 1e9 / max(config["clock_hz"], 1)
    signals: list[tuple[str, str]] = [("clk", config["clock_pin"]), ("led", config["led_pin"])]
    if config["reset_pin"]:
        signals.append(("reset_n", config["reset_pin"]))
    for i, pair in enumerate(config["loopbacks"]):
        signals.extend([(f"loop_in_{i}", pair["input_pin"]), (f"loop_out_{i}", pair["output_pin"])])

    xdc_lines = [f"set_property PACKAGE_PIN {pin} [get_ports {{{signal}}}]\nset_property IOSTANDARD {io} [get_ports {{{signal}}}]" for signal, pin in signals]
    xdc_lines.append(f"create_clock -name sys_clk -period {clock_period_ns:.3f} [get_ports {{clk}}]")

    qsf_lines = []
    for signal, pin in signals:
        normalized = pin if pin.upper().startswith("PIN_") else f"PIN_{pin}"
        qsf_lines.append(f"set_location_assignment {normalized} -to {signal}")
        qsf_lines.append(f"set_instance_assignment -name IO_STANDARD \"3.3-V LVTTL\" -to {signal}")
    sdc = f"create_clock -name sys_clk -period {clock_period_ns:.3f} [get_ports {{clk}}]\n"

    lpf_lines = []
    for signal, pin in signals:
        lpf_lines.append(f'LOCATE COMP "{signal}" SITE "{pin}";')
        lpf_lines.append(f'IOBUF PORT "{signal}" IO_TYPE={io};')
    lpf_lines.append(f'FREQUENCY PORT "clk" {config["clock_hz"] / 1_000_000:.6f} MHz;')

    cst_lines = []
    for signal, pin in signals:
        cst_lines.append(f'IO_LOC "{signal}" {pin};')
        cst_lines.append(f'IO_PORT "{signal}" IO_TYPE={io};')

    pcf_lines = [f"set_io {signal} {pin}" for signal, pin in signals]

    return {
        "smoke_test/constraints/amd_xilinx.xdc": "\n".join(xdc_lines) + "\n",
        "smoke_test/constraints/intel.qsf": "\n".join(qsf_lines) + "\n",
        "smoke_test/constraints/intel.sdc": sdc,
        "smoke_test/constraints/lattice.lpf": "\n".join(lpf_lines) + "\n",
        "smoke_test/constraints/gowin.cst": "\n".join(cst_lines) + "\n",
        "smoke_test/constraints/generic.pcf": "\n".join(pcf_lines) + "\n",
    }


def _vendor_artifacts(config: dict[str, Any]) -> dict[str, str]:
    artifacts: dict[str, str] = {}
    bitstream = config["bitstream"] or "design.bit"
    if config["vendor"] == "amd":
        tcl_path = _tcl_brace_quote(bitstream)
        hw_server_url = _tcl_brace_quote(config["hw_server_url"])
        artifacts["commands/vivado_program.tcl"] = f"""# Generated by Pin Configurator FPGA Bring-up
open_hw_manager
connect_hw_server -url {hw_server_url}
open_hw_target
set dev [lindex [get_hw_devices] {config['chain_index']}]
current_hw_device $dev
refresh_hw_device $dev
set_property PROGRAM.FILE {tcl_path} $dev
program_hw_devices $dev
refresh_hw_device $dev
close_hw_manager
"""
        artifacts["commands/vivado_program.sh"] = "#!/usr/bin/env sh\nset -eu\nvivado -mode batch -source vivado_program.tcl\n"
        artifacts["commands/vivado_program.ps1"] = "& vivado -mode batch -source vivado_program.tcl\n"
    if config["vendor"] == "intel":
        cable = config["cable"] or "USB-Blaster"
        quartus_operation = f"p;{bitstream}"
        artifacts["commands/quartus_program.sh"] = (
            "#!/usr/bin/env sh\nset -eu\n"
            f"quartus_pgm -c {shlex.quote(cable)} -m jtag -o {shlex.quote(quartus_operation)}\n"
        )
        artifacts["commands/quartus_program.ps1"] = (
            f"& quartus_pgm -c {_powershell_single_quote(cable)} -m jtag -o "
            f"{_powershell_single_quote(quartus_operation)}\n"
        )
    return artifacts


def generate_bringup_artifacts(raw: dict[str, Any]) -> dict[str, str]:
    config = normalize_config(raw)
    plan = build_operation_plan(config)
    artifacts: dict[str, str] = {}
    artifacts["bringup_manifest.json"] = json.dumps({
        "schema_version": 1,
        "config": config,
        "warnings": plan["warnings"],
        "commands": [{k: v for k, v in item.items() if k not in {"argv"}} for item in plan["commands"]],
    }, indent=2) + "\n"

    posix_lines = ["#!/usr/bin/env sh", "set -eu", "", "# Generated safe bring-up sequence"]
    powershell_lines = ["$ErrorActionPreference = 'Stop'", "", "# Generated safe bring-up sequence"]
    for item in plan["commands"]:
        if not item.get("available") or item["operation"] in {"program_flash"}:
            continue
        posix_lines.append(item["display"])
        powershell_lines.append(item["display_windows"])
    artifacts["commands/bringup.sh"] = "\n".join(posix_lines) + "\n"
    artifacts["commands/bringup.ps1"] = "\n".join(powershell_lines) + "\n"

    artifacts.update(_vendor_artifacts(config))
    if config["clock_pin"] and config["led_pin"]:
        artifacts.update(generate_smoke_test(config))

    artifacts["README.md"] = _bringup_readme(config, plan)
    return artifacts


def _bringup_readme(config: dict[str, Any], plan: dict[str, Any]) -> str:
    warnings = "\n".join(f"- {item}" for item in plan["warnings"]) or "- None from static validation."
    return f"""# FPGA bring-up bundle\n\nGenerated by Pin Configurator.\n\n## Target\n\n- Vendor: `{config['vendor']}`\n- Board profile: `{config['board'] or 'custom'}`\n- Cable: `{config['cable'] or 'automatic/board default'}`\n- FPGA part: `{config['fpga_part'] or 'not specified'}`\n- JTAG frequency: `{config['jtag_frequency'] or 'tool default'}` Hz\n\n## Recommended bring-up order\n\n1. Inspect power rails, configuration-mode straps, reset, and clock before attaching the programmer.\n2. Run USB probe scan.\n3. Detect the JTAG chain at a conservative JTAG frequency.\n4. Detect configuration flash.\n5. Configure SRAM first and verify the smoke-test behavior.\n6. Only after volatile configuration is reliable, program nonvolatile configuration memory with verify enabled.\n7. Power-cycle and verify autonomous configuration.\n8. Save the programmer log and the SHA-256 of the exact image used.\n\n## Static warnings\n\n{warnings}\n\n## Safety\n\nFlash erase/program operations are intentionally not placed in the default bringup scripts. Execute those explicitly after verifying the detected FPGA and flash against the board BOM/schematic.\n"""


def write_bringup_zip(raw: dict[str, Any], destination: str | Path | None = None) -> Path:
    artifacts = generate_bringup_artifacts(raw)
    if destination is None:
        handle = tempfile.NamedTemporaryFile(prefix="fpga_bringup_", suffix=".zip", delete=False)
        destination_path = Path(handle.name)
        handle.close()
    else:
        destination_path = Path(destination)
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(artifacts.items()):
            archive.writestr(name, content)
    return destination_path


def capabilities() -> dict[str, Any]:
    return {
        "backends": [
            {"id": "openfpgaloader", "label": "openFPGALoader", "live": True, "cross_vendor": True},
            {"id": "vivado", "label": "AMD Vivado Hardware Manager", "live": False, "artifact_only": True},
            {"id": "quartus", "label": "Intel Quartus Programmer", "live": False, "artifact_only": True},
        ],
        "vendors": ["amd", "intel", "lattice", "gowin", "efinix", "anlogic", "colognechip", "generic"],
        "operations": sorted(OPENFPGALOADER_OPERATIONS),
        "image_extensions": [".bit", ".bin", ".mcs", ".svf", ".sof", ".pof", ".jic", ".fs", ".jed"],
        "smoke_constraints": ["XDC", "QSF+SDC", "LPF", "CST", "PCF"],
        "notes": [
            "Live hardware operations use openFPGALoader argv execution without a shell.",
            "Flash erase/program are explicit operations and are not included in the default generated bring-up script.",
            "Vendor-native Vivado and Quartus command files are generated for reproducibility but are not auto-executed by this backend.",
        ],
    }
