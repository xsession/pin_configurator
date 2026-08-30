#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build generated RP2040 output against an existing Zephyr 4.4.x workspace."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.dts_generator import PeripheralConfig, PinAssignment, generate


def find_zephyr_base(workspace: Path | None) -> Path | None:
    candidates: list[Path] = []
    if os.environ.get("ZEPHYR_BASE"):
        candidates.append(Path(os.environ["ZEPHYR_BASE"]))
    if workspace:
        candidates += [workspace / "zephyr", workspace / "deps" / "zephyr", workspace]
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if (resolved / "VERSION").is_file() and (resolved / "CMakeLists.txt").is_file():
            return resolved
    return None


def zephyr_version(base: Path) -> tuple[int, int, int]:
    values: dict[str, int] = {}
    for line in (base / "VERSION").read_text(encoding="utf-8").splitlines():
        if "=" not in line:
            continue
        key, value = [part.strip() for part in line.split("=", 1)]
        if key in {"VERSION_MAJOR", "VERSION_MINOR", "PATCHLEVEL"}:
            values[key] = int(value)
    return values.get("VERSION_MAJOR", -1), values.get("VERSION_MINOR", -1), values.get("PATCHLEVEL", -1)


def generate_app(app: Path) -> None:
    assignments = [
        PinAssignment("GP0", 1, 2, "UART0_TX", "uart0", "tx", "out", zephyr_pinmux="UART0_TX_GP0"),
        PinAssignment("GP1", 2, 2, "UART0_RX", "uart0", "rx", "in", zephyr_pinmux="UART0_RX_GP1", input_enable=True),
        PinAssignment("GP4", 5, 3, "I2C0_SDA", "i2c0", "sda", "io", zephyr_pinmux="I2C0_SDA_GP4", input_enable=True, drive_open_drain=True),
        PinAssignment("GP5", 6, 3, "I2C0_SCL", "i2c0", "scl", "io", zephyr_pinmux="I2C0_SCL_GP5", input_enable=True, drive_open_drain=True),
    ]
    peripherals = [
        PeripheralConfig("uart0", "&uart0", "raspberrypi,rp2040-uart", True),
        PeripheralConfig("i2c0", "&i2c0", "raspberrypi,rp2040-i2c", True),
    ]
    generated = generate(assignments, peripherals, "rpi_pico", targets=["zephyr"])
    if "drive-open-drain;" in generated.overlay:
        raise RuntimeError("RP2040 Zephyr 4.4 overlay contains unsupported drive-open-drain")
    if app.exists():
        shutil.rmtree(app)
    (app / "src").mkdir(parents=True)
    (app / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20.0)\n\n"
        "find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})\n"
        "project(pin_configurator_zephyr44_validation)\n\n"
        "target_sources(app PRIVATE src/main.c)\n",
        encoding="utf-8",
    )
    (app / "src" / "main.c").write_text("#include <zephyr/kernel.h>\n\nint main(void)\n{\n\treturn 0;\n}\n", encoding="utf-8")
    (app / "app.overlay").write_text(generated.overlay, encoding="utf-8")
    (app / "prj.conf").write_text(generated.prj_conf, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, default=Path(os.environ["PIN_CONFIGURATOR_ZEPHYR_WORKSPACE"]) if os.environ.get("PIN_CONFIGURATOR_ZEPHYR_WORKSPACE") else None)
    parser.add_argument("--app-dir", type=Path, default=ROOT / "review_artifacts" / "zephyr44_build" / "app")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "review_artifacts" / "zephyr44_build" / "build")
    parser.add_argument("--board", default="rpi_pico")
    parser.add_argument("--generate-only", action="store_true")
    args = parser.parse_args()

    app = args.app_dir.resolve()
    build = args.build_dir.resolve()
    generate_app(app)
    command = ["west", "build", "-p", "always", "-b", args.board, "-s", str(app), "-d", str(build)]
    result_file = app.parent / "zephyr44-build-result.json"

    if args.generate_only:
        result_file.write_text(json.dumps({"status": "generated", "command": command}, indent=2) + "\n", encoding="utf-8")
        print(f"Generated Zephyr validation app at {app}")
        return 0

    base = find_zephyr_base(args.workspace)
    west = shutil.which("west")
    if base is None or west is None:
        missing = []
        if base is None:
            missing.append("Zephyr source workspace (set PIN_CONFIGURATOR_ZEPHYR_WORKSPACE or ZEPHYR_BASE)")
        if west is None:
            missing.append("west executable")
        payload = {"status": "blocked", "missing": missing, "command": command, "app_dir": str(app)}
        result_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 2

    version = zephyr_version(base)
    if version[:2] != (4, 4):
        payload = {"status": "failed", "reason": f"Expected Zephyr 4.4.x, found {version[0]}.{version[1]}.{version[2]}", "zephyr_base": str(base)}
        result_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 1

    env = os.environ.copy()
    env["ZEPHYR_BASE"] = str(base)
    command[0] = west
    proc = subprocess.run(command, cwd=args.workspace or base.parent, env=env, check=False, capture_output=True, text=True)
    payload = {
        "status": "passed" if proc.returncode == 0 else "failed",
        "zephyr_version": ".".join(map(str, version)),
        "zephyr_base": str(base),
        "board": args.board,
        "command": command,
        "returncode": proc.returncode,
        "stdout_tail": proc.stdout[-6000:],
        "stderr_tail": proc.stderr[-6000:],
        "elf": str(build / "zephyr" / "zephyr.elf"),
        "elf_exists": (build / "zephyr" / "zephyr.elf").is_file(),
    }
    result_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if proc.returncode == 0 and payload["elf_exists"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
