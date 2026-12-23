#!/usr/bin/env python3
"""Write web/fpga-parts/*.json: the packages of FPGA devices and their user pins, for the FPGA pins workspace.

    python3 tools/fpga_parts.py [--suite <OSS CAD Suite>] [--combine <folder with spartan6.txt>] [--xray <folder with artix7/ and spartan7/>]

--suite     iCE40 from the icestorm chip databases (ISC), ECP5 and MachXO from Project Trellis (ISC or MIT)
--combine   Spartan-6 from Project Combine (prjunnamed/prjcombine, 0BSD); the side letter of a site gives its bank
--xray      Artix-7 and Spartan-7 from Project X-Ray (f4pga/prjxray-db, CC0); the number at the end is the bank

Families that no source is given for stay as they are. A package is one text: "name|bank|function|kind name|bank|...",
with empty fields left out at the end; the kind is only written for clock pins.
"""
import argparse
import csv
import json
import re
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "web" / "fpga-parts"
ICE40 = {"lp384": ("384", ""), "lp1k": ("1k", ""), "hx1k": ("1k", ""), "lp4k": ("8k", ":4k"), "hx4k": ("8k", ":4k"),
         "lp8k": ("8k", ""), "hx8k": ("8k", ""), "up5k": ("5k", ""), "u4k": ("u4k", "")}
SPARTAN6 = ("xc6slx4", "xc6slx9", "xc6slx16", "xc6slx25", "xc6slx45")


def by_name(pins):
    return sorted(pins, key=lambda p: re.sub(r"\d+", lambda m: m.group().zfill(4), p[0]))


def ice40(suite):
    parts = {}
    for part, (db, suffix) in ICE40.items():
        sections, current = [], None
        for line in (suite / "share" / "icebox" / f"chipdb-{db}.txt").read_text().splitlines():
            if line.startswith("."):
                current = line.split()
                current = [current[0], " ".join(current[1:]), []]
                if current[0] in (".pins", ".gbufpin"):
                    sections.append(current)
            elif current and line.strip():
                current[2].append(line.split())
        clocks = {tuple(row[:3]): row[3] for name, _, rows in sections if name == ".gbufpin" for row in rows}
        for name, package, rows in sections:
            if name != ".pins" or (not package.endswith(suffix) if suffix else ":" in package):
                continue
            parts.setdefault(part, {})[package.removesuffix(suffix)] = by_name(
                (pin, "", f"GBIN{clocks[x, y, z]}", "clock") if (x, y, z) in clocks else (pin, "", f"IO_{x}_{y}_{z}", "") for pin, x, y, z, *_ in rows)
    return {"iCE40": ("icestorm chip database", parts)}


def trellis(suite):
    base, found = suite / "share" / "trellis" / "database", {}
    for family, info in json.loads((base / "devices.json").read_text())["families"].items():
        parts = {}
        for part, device in info.get("devices", {}).items():
            data = json.loads((base / family / part / "iodb.json").read_text()) if (base / family / part / "iodb.json").is_file() else {}
            meta = {(m["col"], m["row"], m["pio"]): m for m in reversed(data.get("pio_metadata", []))}
            for package in (p.upper() for p in device.get("packages", [])):
                pins = []
                for name, at in data.get("packages", {}).get(package, {}).items():
                    m = meta.get((at["col"], at["row"], at["pio"]), {})
                    function = m.get("function")
                    pins.append((name.strip(), str(m.get("bank", "")), function or f"PIO_R{at['row']}C{at['col']}{at['pio']}", "clock" if re.search("PCLK|PLL", function or "", re.I) else ""))
                if pins:
                    parts.setdefault(part, {})[package] = by_name(pins)
        if parts:
            found[family] = ("Project Trellis database", parts)
    return found


def combine(folder):
    parts, names, pins = {}, [], None
    for line in (folder / "spartan6.txt").read_text().splitlines():
        if line.startswith("// ") and "-" in line:
            names = line[3:].split()
        elif line.startswith("bond "):
            pins = []
        elif pins is not None and line.startswith("}"):
            for part, _, package in (name.partition("-") for name in names):
                if part in SPARTAN6:
                    parts.setdefault(part, {})[package.upper()] = by_name(pins)
            names, pins = [], None
        elif pins is not None and (match := re.match(r"\s*pin (\w+) = (IOB_([NESW])\d+_\d);", line)):
            pins.append((match[1], str("NESW".index(match[3])), match[2], ""))
    return {"Spartan-6": ("Project Combine database", parts)}


def xray(folder):
    found = {}
    for name, family in (("artix7", "Artix-7"), ("spartan7", "Spartan-7")):
        parts = {}
        for each in sorted((folder / name).glob("xc7*-2")):
            part, package = re.fullmatch(r"(xc7[as]\d+t?)([a-z]+\d+)-2", each.name).groups()
            with open(each / "package_pins.csv", newline="") as file:
                rows = [(row["pin"], row["pin_function"]) for row in csv.DictReader(file) if row["pin_function"].startswith("IO_")]
            parts.setdefault(part, {})[package.upper()] = by_name(
                (pin, bank[0] if (bank := re.findall(r"\d+$", f)) else "", f, "clock" if re.search("[MS]RCC", f) else "") for pin, f in rows)
        found[family] = ("Project X-Ray database", parts)
    return found


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("suite", "combine", "xray"):
        args.add_argument(f"--{name}", type=Path)
    args = args.parse_args()
    families = {**(ice40(args.suite) | trellis(args.suite) if args.suite else {}), **(combine(args.combine) if args.combine else {}), **(xray(args.xray) if args.xray else {})}
    TARGET.mkdir(exist_ok=True)
    for family, (source, parts) in families.items():
        packed = {part: {package: " ".join("|".join(pin).rstrip("|") for pin in pins) for package, pins in packages.items()} for part, packages in parts.items()}
        (TARGET / f"{family.lower()}.json").write_text(json.dumps({"family": family, "source": source, "parts": packed}, indent=1) + "\n")
    index = []
    for file in sorted(TARGET.glob("*.json")):
        if file.name != "index.json":
            data = json.loads(file.read_text())
            index.append({"family": data["family"], "file": file.name, "source": data["source"], "parts": {part: list(packages) for part, packages in data["parts"].items()}})
    (TARGET / "index.json").write_text(json.dumps(index) + "\n")
    print("\n".join(f"{f['family']}: {len(f['parts'])} devices, {sum(map(len, f['parts'].values()))} packages" for f in index))


if __name__ == "__main__":
    main()
