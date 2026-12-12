#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build src/data/microchip_avr.json.gz from Microchip's AVR device packs.

    python scripts/maintenance/extract_avr_pins.py <unpacked ATmega_DFP> <unpacked ATtiny_DFP>

The packs (Apache-2.0, https://packs.download.microchip.com) describe every part in an ATDF file: packages, the
peripheral signals of every pad, registers, memories. Parts whose ATDF has no pin data take it from a pin-compatible
sibling (SIBLING) or from the datasheet pinouts below (DATASHEET); the rest is skipped and listed.
"""

from __future__ import annotations

import glob
import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "src" / "data" / "microchip_avr.json.gz"

# part -> (pin-compatible part, peripherals of that one it does not have)
SIBLING = {
    "ATtiny24": ("ATtiny24A", ()), "ATtiny44": ("ATtiny44A", ()), "ATtiny84": ("ATtiny84A", ()),
    "ATtiny261A": ("ATtiny261", ()), "ATtiny461A": ("ATtiny461", ()), "ATtiny861A": ("ATtiny861", ()),
    "ATmega165A": ("ATmega169A", ("LCD",)), "ATmega165P": ("ATmega169P", ("LCD",)), "ATmega165PA": ("ATmega169PA", ("LCD",)),
    "ATmega325": ("ATmega329", ("LCD",)), "ATmega325A": ("ATmega329A", ("LCD",)),
    "ATmega325P": ("ATmega329P", ("LCD",)), "ATmega325PA": ("ATmega329PA", ("LCD",)),
    "ATmega645": ("ATmega649", ("LCD",)), "ATmega645A": ("ATmega649A", ("LCD",)), "ATmega645P": ("ATmega649P", ("LCD",)),
    "ATmega8535": ("ATmega16A", ("JTAG",)),
}


def _pcint(first: int, *pads: str) -> dict[str, str]:
    return {pad: f"EXINT.PCINT{first + i}" for i, pad in enumerate(pads)}


def _merge(*tables: dict[str, str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for table in tables:
        for pad, signals in table.items():
            result.setdefault(pad, []).extend(signals.split())
    return result


_PB = [f"PB{i}" for i in range(8)]
_PA = [f"PA{i}" for i in range(8)]
_T2313 = {
    "packages": {"PDIP20_SOIC20": "PA2 PD0 PD1 PA1 PA0 PD2 PD3 PD4 PD5 GND PD6 PB0 PB1 PB2 PB3 PB4 PB5 PB6 PB7 VCC".split()},
    "pads": _merge(
        {"PA0": "CPU.XTAL1", "PA1": "CPU.XTAL2", "PD0": "USART.RXD", "PD1": "USART.TXD", "PD2": "USART.XCK EXINT.INT0",
         "PD3": "EXINT.INT1", "PD4": "TC0.T", "PD5": "TC0.OCB TC1.T", "PD6": "TC1.ICP", "PB0": "AC.AIN0", "PB1": "AC.AIN1",
         "PB2": "TC0.OCA", "PB3": "TC1.OCA", "PB4": "TC1.OCB", "PB5": "USI.DI USI.SDA", "PB6": "USI.DO", "PB7": "USI.USCK USI.SCL"},
        _pcint(0, *_PB)),
}
_T2313A = {
    "packages": _T2313["packages"],
    "pads": _merge({k: " ".join(v) for k, v in _T2313["pads"].items()}, _pcint(8, "PA0", "PA1", "PA2"),
                   _pcint(11, *[f"PD{i}" for i in range(7)])),
}
_T167 = {
    "packages": {"SOIC20": "PA0 PA1 PA2 PA3 AVCC AGND PA4 PA5 PA6 PA7 PB7 PB6 PB5 PB4 VCC GND PB3 PB2 PB1 PB0".split()},
    "pads": _merge(
        {f"PA{i}": f"ADC.AIN{i}" for i in range(8)}, {f"PB{i}": f"ADC.AIN{i + 3}" for i in (5, 6, 7)},
        {"PA0": "LINUART.RXLIN", "PA1": "LINUART.TXLIN", "PA2": "SPI.MISO USI.DO TC0.OCA", "PA3": "EXINT.INT1",
         "PA4": "SPI.MOSI USI.DI USI.SDA TC1.ICP", "PA5": "SPI.SCK USI.USCK USI.SCL", "PA6": "SPI.SS AC.AIN0",
         "PA7": "AC.AIN1", "PB4": "CPU.XTAL1", "PB5": "CPU.XTAL2", "PB6": "EXINT.INT0"},
        _pcint(0, *_PA), _pcint(8, *_PB)),
}
_T1634 = {
    "packages": {"SOIC20": "PB0 PA7 PA6 PA5 PA4 PA3 PA2 PA1 PA0 GND VCC PC5 PC4 PC3 PC2 PC1 PC0 PB3 PB2 PB1".split()},
    "pads": _merge(
        {f"PA{i + 3}": f"ADC.AIN{i}" for i in range(5)}, {f"PB{i}": f"ADC.AIN{i + 5}" for i in range(4)},
        {"PC0": "ADC.AIN9", "PC1": "ADC.AIN10", "PC2": "ADC.AIN11"},
        {"PA0": "ADC.AREF", "PA1": "AC.AIN0", "PA2": "AC.AIN1", "PA5": "TC0.OCB", "PA6": "TC1.OCB", "PA7": "USART0.RXD",
         "PB0": "USART0.TXD", "PB1": "USART1.RXD USI.DI USI.SDA", "PB2": "USART1.TXD USI.DO", "PB3": "TC1.OCA",
         "PC0": "TC0.OCA USART0.XCK", "PC1": "USI.USCK USI.SCL TC1.ICP USART1.XCK", "PC2": "EXINT.INT0",
         "PC4": "CPU.XTAL2", "PC5": "CPU.XTAL1"},
        _pcint(0, *_PA), _pcint(8, *_PB[:4]), _pcint(12, *[f"PC{i}" for i in range(6)])),
}
DATASHEET = {"ATtiny2313": _T2313, "ATtiny2313A": _T2313A, "ATtiny4313": _T2313A, "ATtiny87": _T167, "ATtiny167": _T167,
             "ATtiny1634": _T1634}
# ATDF errors: the ATtiny13's ADC channels are listed on a port A it does not have, the ATtiny25/45/85 lack ADC3 and
# the ATmega16/32/64M1/C1 their CAN pins
FIXES = {name: {"PB5": ["ADC.ADC0"], "PB2": ["ADC.ADC1"], "PB4": ["ADC.ADC2"], "PB3": ["ADC.ADC3"]}
         for name in ("ATtiny13", "ATtiny13A")}
FIXES.update({name: {"PB3": ["ADC.ADC3"]} for name in ("ATtiny25", "ATtiny45", "ATtiny85")})
FIXES.update({name: {"PC2": ["CAN.TXCAN"], "PC3": ["CAN.RXCAN"]} for name in (
    "ATmega16M1", "ATmega32M1", "ATmega64M1", "ATmega32C1", "ATmega64C1", "ATmegaS64M1")})

PAD = re.compile(r"P[A-L]\d$")
REGISTER_MODULES = re.compile(r"(CPU|USART\d?|SPI\d?|TWI\d?|TC\d+|ADC|PORT[A-L]|AC|USI|EXINT|JTAG|LINUART|SYSTEM_CLOCK|OTHER)")
KEEP = re.compile(r"(UCSR|UBRR|UDR|SPCR|SPSR|SPDR|TWBR|TWSR|TWCR|TWDR|TCCR|OCR|TCNT|TC\dH|GTCCR|ADMUX|ADCSR|ADC$|ADCL|ADCH|DIDR|PUE|"
                  r"REMAP|CLKPR|CLKPSR|CCP|MCUCR|MCUCSR|CLKCR|PRR|LIN|USICR|USISR|USIDR|XFR|PLLCSR|WDT)")


# names the part's C header defines (they differ from the ATDF on some parts: SPCR on the ATmega164A, ATDF SPCR0)
HEADER = re.compile(r"^[ \t]*#[ \t]*define[ \t]+((?:UCSR|UBRR|UDR|U2X|UDRE|RXC|RXEN|TXEN|UCSZ|URSEL|SPCR|SPSR|SPDR|SPE|MSTR|SPR|SPIF|SPI2X|TWBR|TWSR|TWCR|"
                    r"TWDR|ADC)[0-9]*[A-D]?[0-9]*[HLW]?)[ \t]+(\S+)", re.M)
REGISTER = re.compile(r"(UCSR|UBRR|UDR\d?$|SPCR|SPSR|SPDR|TW[BSCD]R|ADC[HLW]?$)")


def signal_name(group: str, index: str) -> str:
    return re.sub(r"\s+", "", (group or "")) + (index or "")


def alternative(function: str) -> int:
    m = re.search(r"_ALT(\d*)$|^ALT$", function or "")
    if not m:
        return 0
    return int(m[1]) if m[1] else 1


def header_name(part: str) -> str:
    name = part.lower()
    for long, short in (("atmega", "iom"), ("attiny", "iotn"), ("at90can", "iocan"), ("at90usb", "iousb"), ("at90", "io90")):
        if name.startswith(long):
            return short + name[len(long):] + ".h"
    raise ValueError(part)


def header_text(path: Path) -> str:
    """A part's header with the part-independent headers it includes (iom328.h is iom328p.h)."""
    text = path.read_text(errors="replace")
    for name in re.findall(r"#\s*include\s*[<\"](?:avr/)?(io(?:m|tn|can|usb|90)\w+\.h)[>\"]", text):
        text += header_text(path.with_name(name))
    return text


def parse(path: str) -> dict:
    root = ET.parse(path).getroot()
    dev = root.find("devices/device")
    data: dict = {"arch": {"AVR8X": "xt", "AVR8L": "rc"}.get(dev.get("architecture"), "classic")}
    for segment in dev.iter("memory-segment"):
        kind = segment.get("type")
        size = int(segment.get("size"), 0)
        if kind == "flash" and not segment.get("name").startswith("MAPPED"):
            data["flash"] = max(data.get("flash", 0), size)
        elif kind == "ram" and "INTERNAL_SRAM" in (segment.get("name") or "") or kind == "ram" and segment.get("name") in ("IRAM", "SRAM"):
            data["ram"] = max(data.get("ram", 0), size)
        elif kind == "eeprom":
            data["eeprom"] = max(data.get("eeprom", 0), size)
    data["speed"] = max([int(v.get("speedmax") or 0) for v in root.iter("variant")] or [0])

    packages: dict[str, list[str]] = {}
    for pinout in root.findall("pinouts/pinout"):
        pads = [(p.get("position"), p.get("pad")) for p in pinout.findall("pin")]
        if pads and all(p.isdigit() for p, _ in pads):
            count = max(int(p) for p, _ in pads)
            by_position = {int(p): pad for p, pad in pads}
            packages[pinout.get("name")] = [by_position.get(i, "NC") for i in range(1, count + 1)]
        elif pads:      # BGA: keep the ball name
            packages[pinout.get("name")] = [f"{pad}@{position}" for position, pad in pads]
    data["packages"] = packages

    signals: dict[str, list[str]] = {}
    instances: list[str] = []
    for module in dev.findall("peripherals/module"):
        for instance in module.findall("instance"):
            instances.append(instance.get("name"))
            if instance.get("name").startswith("PORT"):
                continue
            for s in instance.findall("signals/signal"):
                pad = s.get("pad") or ""
                if not PAD.match(pad):
                    continue
                alt = alternative(s.get("function"))
                name = f"{instance.get('name')}.{signal_name(s.get('group'), s.get('index'))}" + (f"@{alt}" if alt else "")
                if name not in signals.setdefault(pad, []):
                    signals[pad].append(name)
    data["pads"] = signals
    data["instances"] = sorted(instances)

    if data["arch"] == "xt":
        groups = {g.get("name"): {v.get("name"): int(v.get("value"), 0) for v in g.findall("value")}
                  for g in root.iter("value-group")}
        routes = {}
        for module in root.findall("modules/module"):
            if module.get("name") == "PORTMUX":
                for register in module.iter("register"):
                    for field in register.findall("bitfield"):
                        routes[field.get("name")] = [register.get("name"), int(field.get("mask"), 0),
                                                     groups.get(field.get("values"), {})]
        data["portmux"] = routes
    else:
        registers: dict[str, dict[str, int]] = {}
        for module in root.findall("modules/module"):
            if module.get("name") in ("FUSE", "LOCKBIT"):
                continue
            for register in module.iter("register"):
                if KEEP.match(register.get("name")):
                    fields = registers.setdefault(register.get("name"), {})
                    for field in register.findall("bitfield"):
                        fields[field.get("name")] = int(field.get("mask"), 0)
        data["regs"] = registers
        header = Path(path).parents[1] / "include" / "avr" / header_name(Path(path).stem)
        # a register name counts only if it is a register: iom328p.h has bits called SPDR0, UDR0
        data["defs"] = sorted({name for name, value in HEADER.findall(header_text(header))
                               if not REGISTER.match(name) or not value[0].isdigit()})
    return data


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    devices: dict[str, dict] = {}
    for pack in sys.argv[1:]:
        for path in sorted(glob.glob(str(Path(pack) / "atdf" / "*.atdf"))):
            devices[Path(path).stem] = parse(path)
    skipped = []
    for name, data in devices.items():
        if name in SIBLING:
            other, without = SIBLING[name]
            data["packages"] = devices[other]["packages"]
            data["pads"] = {pad: [s for s in signals if s.split(".")[0] not in without]
                            for pad, signals in devices[other]["pads"].items()}
        elif name in DATASHEET:
            data.update(DATASHEET[name])
        for pad, signals in FIXES.get(name, {}).items():
            data["pads"].setdefault(pad, []).extend(signals)
    for name in sorted(devices):
        data = devices[name]
        if not data["packages"] or not data["pads"]:
            skipped.append(name)
            del devices[name]
            continue
        bonded = {pad.split("@")[0] for pads in data["packages"].values() for pad in pads}
        stray = sorted(set(data["pads"]) - bonded)
        if stray:
            print(f"{name}: signals on pads no package has: {', '.join(stray)} (dropped)")
            for pad in stray:
                del data["pads"][pad]
        for key in ("flash", "ram"):
            assert data.get(key), (name, key)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"source": "Microchip ATmega_DFP / ATtiny_DFP (ATDF files, Apache-2.0)", "devices": devices},
                      separators=(",", ":"), sort_keys=True)
    with open(OUT, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as f:
        f.write(text.encode())
    print(f"{len(devices)} parts -> {OUT} ({OUT.stat().st_size // 1024} KB)")
    print(f"skipped, no pin data: {' '.join(skipped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
