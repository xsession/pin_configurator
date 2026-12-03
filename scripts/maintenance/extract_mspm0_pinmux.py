# SPDX-License-Identifier: Apache-2.0
"""Extract MSPM0 pin facts from a TI SysConfig installation.

    python scripts/maintenance/extract_mspm0_pinmux.py <sysconfig_dir>

Writes src/data/mspm0_pinmux.json with, for every MSPM0 device family that
SysConfig knows (MSPM0G350X, MSPM0L130X, ...):

- each pin's IOMUX PINCM index and the peripheral signals it can carry;
- each package's ball -> pin mapping.

The TI SysConfig export (src/ti_sysconfig.py) uses it to write correct IOMUX
macros and to warn about assignments the real silicon cannot do. Re-run it
after updating SysConfig to pick up new devices.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "src" / "data" / "mspm0_pinmux.json"


def extract_family(device_json: Path) -> dict:
    data = json.loads(device_json.read_text(encoding="utf-8"))
    peripheral_pins = {key: value["name"] for key, value in data["peripheralPins"].items()}
    device_pins = data["devicePins"]

    pins: dict[str, dict] = {}
    for mux in data["muxes"]:
        pin = device_pins[mux["devicePinID"]]
        pincm = str(pin.get("attributes", {}).get("iomux_pincm", ""))
        if not pincm.isdigit():
            continue
        functions = sorted({
            peripheral_pins[setting["peripheralPinID"]]
            for setting in mux["muxSetting"]
            if setting["peripheralPinID"] in peripheral_pins
        } - {pin["name"]})
        # Some pins carry a second name ("PA1/NRST"); SysConfig assigns them by the GPIO name.
        gpio_name = re.match(r"P[A-Z]\d+", pin["name"])
        if gpio_name:
            pins[gpio_name[0]] = {"pincm": int(pincm), "functions": functions}

    packages: dict[str, dict[str, str]] = {}
    for package in data["packages"].values():
        balls = {}
        for entry in package["packagePin"]:
            name = device_pins.get(entry["devicePinID"], {}).get("name", "")
            name = (re.match(r"P[A-Z]\d+", name) or [""])[0]
            if name in pins:
                balls[str(entry["ball"])] = name
        packages[package["name"]] = dict(sorted(balls.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0))

    return {"pins": dict(sorted(pins.items())), "packages": packages}


def main(argv: list[str]) -> None:
    if len(argv) != 1:
        raise SystemExit(__doc__)
    device_data = Path(argv[0]) / "dist" / "deviceData"
    families = sorted(p.name for p in device_data.iterdir() if p.name.startswith("MSPM0") and (p / f"{p.name}.json").is_file())
    if not families:
        raise SystemExit(f"no MSPM0 device data under {device_data}")
    result = {
        "_source": "Pin multiplexing facts of TI MSPM0 devices, extracted from SysConfig device data "
                   "by scripts/maintenance/extract_mspm0_pinmux.py",
        "families": {family: extract_family(device_data / family / f"{family}.json") for family in families},
    }
    OUT.write_text(json.dumps(result, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {', '.join(families)}")


if __name__ == "__main__":
    main(sys.argv[1:])
