#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate and validate a representative RP2040 project for every output target.

This script is intentionally dependency-light.  It validates generated Zephyr
syntax/contracts statically, parses PlatformIO configuration, and host-compiles
the generated Arduino C++ against tiny API stubs.  If Arduino CLI / PlatformIO
are installed, ``--run-toolchains`` also invokes their real build commands.
"""

from __future__ import annotations

import argparse
import configparser
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.dts_generator import ExternalDeviceConfig, PeripheralConfig, PinAssignment, generate


def sample_configuration():
    assignments = [
        PinAssignment("GP0", 1, 2, "UART0_TX", "uart0", "tx", "out", zephyr_pinmux="UART0_TX_GP0", custom_name="console_tx"),
        PinAssignment("GP1", 2, 2, "UART0_RX", "uart0", "rx", "in", zephyr_pinmux="UART0_RX_GP1", input_enable=True),
        PinAssignment("GP4", 5, 3, "I2C0_SDA", "i2c0", "sda", "io", zephyr_pinmux="I2C0_SDA_GP4", input_enable=True, drive_open_drain=True),
        PinAssignment("GP5", 6, 3, "I2C0_SCL", "i2c0", "scl", "io", zephyr_pinmux="I2C0_SCL_GP5", input_enable=True, drive_open_drain=True),
    ]
    peripherals = [
        PeripheralConfig("uart0", "&uart0", "raspberrypi,rp2040-uart", True, "core0"),
        PeripheralConfig("i2c0", "&i2c0", "raspberrypi,rp2040-i2c", True, "core0"),
    ]
    devices = [
        ExternalDeviceConfig(
            id="bme280_i2c",
            display="Bosch BME280",
            category="sensor",
            bus="i2c0",
            compatible="bosch,bme280",
            address="0x76",
            required_signals=["sda", "scl"],
            frameworks=["zephyr", "arduino"],
            notes="Generated validation device.",
        )
    ]
    return assignments, peripherals, devices


def write_tree(root: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def write_zephyr_app(root: Path, overlay: str, prj_conf: str) -> None:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20.0)\n\n"
        "find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})\n"
        "project(pin_configurator_rpi_pico_validation)\n\n"
        "target_sources(app PRIVATE src/main.c)\n",
        encoding="utf-8",
    )
    (root / "src" / "main.c").write_text(
        "#include <zephyr/kernel.h>\n\nint main(void)\n{\n\treturn 0;\n}\n",
        encoding="utf-8",
    )
    (root / "app.overlay").write_text(overlay, encoding="utf-8")
    (root / "prj.conf").write_text(prj_conf, encoding="utf-8")


def host_compile_cpp(project_root: Path) -> dict[str, str]:
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        return {"status": "skipped", "reason": "no host C++ compiler"}

    stub_dir = project_root / "_arduino_stubs"
    stub_dir.mkdir(parents=True, exist_ok=True)
    (stub_dir / "Arduino.h").write_text(
        "#pragma once\n#include <stdint.h>\n"
        "#define INPUT 0\n#define OUTPUT 1\n#define INPUT_PULLUP 2\n"
        "inline void pinMode(uint8_t, int) {}\n",
        encoding="utf-8",
    )
    (stub_dir / "Wire.h").write_text(
        "#pragma once\nstruct WireType { void begin() {} };\ninline WireType Wire;\n",
        encoding="utf-8",
    )
    (stub_dir / "SPI.h").write_text(
        "#pragma once\nstruct SPIType { void begin() {} };\ninline SPIType SPI;\n",
        encoding="utf-8",
    )

    pio = project_root / "platformio"
    arduino = project_root / "arduino"
    commands = [
        [compiler, "-std=c++17", "-fsyntax-only", f"-I{stub_dir}", f"-I{pio / 'include'}", str(pio / "src" / "main.cpp")],
        [compiler, "-std=c++17", "-x", "c++", "-fsyntax-only", f"-I{stub_dir}", f"-I{arduino}", str(arduino / "rpi_pico.ino")],
    ]
    for command in commands:
        subprocess.run(command, check=True, capture_output=True, text=True)
    return {"status": "passed", "compiler": compiler}


def run_real_toolchains(project_root: Path) -> dict[str, dict[str, str]]:
    results: dict[str, dict[str, str]] = {}
    arduino_cli = shutil.which("arduino-cli")
    if arduino_cli:
        proc = subprocess.run(
            [arduino_cli, "compile", "--fqbn", "arduino:mbed_rp2040:pico", "."],
            cwd=project_root / "arduino",
            check=False,
            capture_output=True,
            text=True,
        )
        results["arduino_cli"] = {"status": "passed" if proc.returncode == 0 else "failed", "returncode": str(proc.returncode), "output": (proc.stdout + proc.stderr)[-4000:]}
    else:
        results["arduino_cli"] = {"status": "skipped", "reason": "arduino-cli not installed"}

    pio = shutil.which("pio") or shutil.which("platformio")
    if pio:
        proc = subprocess.run([pio, "run"], cwd=project_root / "platformio", check=False, capture_output=True, text=True)
        results["platformio"] = {"status": "passed" if proc.returncode == 0 else "failed", "returncode": str(proc.returncode), "output": (proc.stdout + proc.stderr)[-4000:]}
    else:
        results["platformio"] = {"status": "skipped", "reason": "PlatformIO CLI not installed"}
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "review_artifacts" / "generated" / "rpi_pico")
    parser.add_argument("--run-toolchains", action="store_true", help="Run Arduino CLI and PlatformIO when installed")
    args = parser.parse_args()

    out = args.output_dir.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    assignments, peripherals, devices = sample_configuration()
    result = generate(assignments, peripherals, "rpi_pico", external_devices=devices)
    for target, files in result.targets.items():
        write_tree(out / target, files)
    write_zephyr_app(out / "zephyr44_project", result.overlay, result.prj_conf)

    # Zephyr 4.4 RP2040 contract checks based on the upstream pinctrl form.
    required_overlay = [
        "rpi-pico-rp2040-pinctrl.h",
        "UART0_TX_P0",
        "UART0_RX_P1",
        "I2C0_SDA_P4",
        "I2C0_SCL_P5",
        "pcfg_uart0_default: pcfg_uart0_default",
        "pcfg_i2c0_default: pcfg_i2c0_default",
        "pinctrl-0 = <&pcfg_uart0_default>;",
        "pinctrl-0 = <&pcfg_i2c0_default>;",
    ]
    missing = [token for token in required_overlay if token not in result.overlay]
    if missing:
        raise RuntimeError(f"Zephyr overlay contract failed; missing: {missing}")
    if re.search(r"_(?:GP)\d+", result.overlay):
        raise RuntimeError("Zephyr 4.4 overlay still contains obsolete RP2040 *_GP<n> pinctrl macros")
    if "drive-open-drain;" in result.overlay:
        raise RuntimeError("Zephyr 4.4 RP2040 overlay contains unsupported drive-open-drain pinctrl property")
    if re.search(r"\n\s*label\s*=", result.overlay):
        raise RuntimeError("Generated external-device overlay still emits deprecated label properties")

    arduino_files = result.targets["arduino"]
    if 'default_fqbn: "arduino:mbed_rp2040:pico"' not in arduino_files.get("sketch.yaml", ""):
        raise RuntimeError("Arduino FQBN mapping missing from sketch.yaml")

    pio_files = result.targets["platformio"]
    ini = configparser.ConfigParser()
    ini.read_file(io.StringIO(pio_files["platformio.ini"]))
    section = "env:rpi_pico"
    expected = {"platform": "raspberrypi", "board": "pico", "framework": "arduino", "monitor_speed": "115200"}
    if not ini.has_section(section):
        raise RuntimeError(f"PlatformIO configuration missing [{section}]")
    for key, value in expected.items():
        if ini[section].get(key) != value:
            raise RuntimeError(f"PlatformIO {key} expected {value!r}, got {ini[section].get(key)!r}")

    summary: dict[str, object] = {
        "board": "rpi_pico",
        "targets": sorted(result.targets),
        "zephyr_static_contract": "passed",
        "arduino_mapping": result.target_meta["arduino"],
        "platformio_mapping": result.target_meta["platformio"],
        "host_cpp_syntax": host_compile_cpp(out),
    }
    if args.run_toolchains:
        summary["real_toolchains"] = run_real_toolchains(out)

    (out / "validation-result.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))

    failures = []
    for result_entry in (summary.get("real_toolchains") or {}).values():
        if isinstance(result_entry, dict) and result_entry.get("status") == "failed":
            failures.append(result_entry)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
