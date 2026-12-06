# SPDX-License-Identifier: Apache-2.0
"""Microchip PIC / dsPIC devices from the MPLAB X device-pack data.

``src/data/microchip_pic.json.gz`` (written by
``scripts/maintenance/extract_microchip_pins.py``) holds every part of the
installed packs: pinout, functions per pin, the remappable-pin (PPS) tables,
the registers the code generator needs and the configuration bits. This module
turns a part into a :class:`BoardDef` (one board per part, id = part name in
lower case) and answers the generator's questions about it.

Alternate functions of a pin:

- function_id -1: the plain GPIO (peripheral ``gpio<port>``);
- function_id 0: a fixed function of the pin (UART1 TX on a dsPIC30F, AN3, ...);
- function_id > 0: a remappable output, the value written to RPORx (8-bit
  parts: RxyPPS);
- function_id 0x100: a remappable input (RPINRx gets the pin's RP number;
  8-bit parts: the input's xxxPPS register gets the pin's port and bit).

8-bit PIC12F/16F/18F parts with port-based PPS name a remappable function
after the pin, ``TX1 (RB5)``; RP-based parts (dsPIC, PIC24, PIC18 J) after the
RP number, ``U1TX (RP127)``. PIC12F GPIO pins are named ``GP0``..``GP5``.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .board_schema import AltFunction, BoardDef, Peripheral, Pin, PinKind, PinSide

DATA = Path(__file__).resolve().parent / "data" / "microchip_pic.json.gz"
PPS_INPUT = 0x100

_PORT = re.compile(r"R([A-K])(\d+)$")
_GP = re.compile(r"GP(\d)$")
_RP = re.compile(r"RP(I?)(\d+)$")
_SKIP = re.compile(r"(RPI?\d+|CN\d+|R[A-K]\d+|IOC[A-K]?\d*|CN[A-K]?\d*)$")

# name -> (peripheral, signal, direction); groups are filled into the templates.
_RULES: list[tuple[str, str, str, str]] = [
    (r"U(\d+)A(TX|RX)", "uart{0}", "{1}", ""),
    (r"U(\d+)(TX|RX|CTS|RTS|BCLK)", "uart{0}", "{1}", ""),
    (r"U(\d+)DSR|U(\d+)DTR", "uart{0}", "{0}", "io"),
    (r"SDO(\d*)", "spi{0}", "sdo", "out"),
    (r"SDI(\d*)", "spi{0}", "sdi", "in"),
    (r"SCK(\d+)OUT", "spi{0}", "sck", "out"),
    (r"SS(\d+)OUT", "spi{0}", "ss", "out"),
    (r"SCK(\d*)", "spi{0}", "sck", "io"),
    (r"SS(\d*)", "spi{0}", "ss", "io"),
    (r"A?SCL(\d*)", "i2c{0}", "scl", "io"),
    (r"A?SDA(\d*)", "i2c{0}", "sda", "io"),
    (r"C(\d+)(TX|RX)", "can{0}", "{1}", ""),
    (r"CAN(TX|RX)(\d*)", "can{1}", "{0}", ""),
    (r"(TX|RX|CTS|RTS)(\d*)", "uart{1}", "{0}", ""),   # 8-bit EUSART / UART
    (r"(CK|DT)(\d*)", "uart{1}", "{0}", "io"),
    (r"AN(\d+)", "adc", "an{0}", "analog"),
    (r"AN([A-K])(\d+)", "adc", "an{0}{1}", "analog"),
    (r"CCP(\d+)", "ccp{0}", "ccp", "io"),
    (r"T(\d+)CKI", "tmr{0}", "ck", "in"),
    (r"OC(\d+)", "oc{0}", "out", "out"),
    (r"IC(\d+)", "ic{0}", "in", "in"),
    (r"T(\d+)CK", "tmr{0}", "ck", "in"),
    (r"INT", "int0", "in", "in"),           # PIC12/16 external interrupt
    (r"INT(\d+)", "int{0}", "in", "in"),
    (r"PWM(\d+)(H|L)", "pwm{0}", "{1}", "out"),
    (r"FLT(\d+)", "pwm", "flt{0}", "in"),
    (r"(QEA|QEB|INDX|HOME)(\d+)", "qei{1}", "{0}", "in"),
]
_DIRECTIONS = {"tx": "out", "rx": "in", "rts": "out", "cts": "in"}


def _family_display(name: str) -> str:
    return re.sub(r"^DSPIC", "dsPIC", name)


@lru_cache(maxsize=1)
def devices() -> dict[str, dict]:
    if not DATA.is_file():
        return {}
    return json.loads(gzip.decompress(DATA.read_bytes()))["devices"]


def device(name: str) -> Optional[dict]:
    return devices().get(name.upper())


_COMPILED = [(re.compile(pattern), periph, signal, direction) for pattern, periph, signal, direction in _RULES]


@lru_cache(maxsize=None)
def function_of(name: str) -> Optional[tuple[str, str, str]]:
    """(peripheral, signal, direction) of a pin function name, or None to skip it."""
    name = name.removesuffix("_n")      # active-low marks: SS1_n, MCLR_n
    if _SKIP.fullmatch(name) or _GP.fullmatch(name):
        return None
    for pattern, periph, signal, direction in _COMPILED:
        m = pattern.fullmatch(name)
        if m:
            groups = [g or "1" for g in m.groups()]
            sig = signal.format(*groups).lower()
            return periph.format(*groups).lower(), sig, direction or _DIRECTIONS.get(sig, "io")
    return "other", name.lower(), "io"


def _pin_kind(names: list[str]) -> PinKind:
    first = names[0].upper()
    if first.startswith(("VSS", "AVSS")):
        return PinKind.GND
    if first.startswith(("VDD", "AVDD", "VCAP", "VBAT", "VUSB")):
        return PinKind.PWR
    return PinKind.SPEC


def _side(number: int, count: int) -> PinSide:
    quarter = max(count // 4, 1)
    if number <= quarter:
        return PinSide.LEFT
    if number <= 2 * quarter:
        return PinSide.BOTTOM
    if number <= 3 * quarter:
        return PinSide.RIGHT
    return PinSide.TOP


def build_board(name: str) -> BoardDef:
    data = device(name)
    if data is None:
        raise KeyError(name)
    pps = data["pps"]
    pps_in = pps["in"]
    pps_out = pps["out"]
    eight_bit = "inreg" in pps
    # 8-bit parts whose PPS is set per pin (RxyPPS = output, xxxPPS = input pin).
    port_pps = eight_bit and "PPSLOCK" in data["regs"]
    remappable = set(pps_in) | set(pps_out) if eight_bit else set()
    count = len(data["pins"])
    pins: list[Pin] = []
    signals: dict[str, set[str]] = {}

    def add(alts, fid, label, periph, signal, direction, pincm):
        alts.append(AltFunction(function_id=fid, pincm=pincm, name=label, peripheral=periph,
                                signal=signal, direction=direction))
        signals.setdefault(periph, set()).add(signal)

    for number, names in enumerate(data["pins"], start=1):
        port_name = next((n for n in names if _PORT.fullmatch(n) or _GP.fullmatch(n)), None)
        side = _side(number, count)
        if port_name is None:
            pins.append(Pin(number=number, name=names[0], kind=_pin_kind(names), side=side,
                            default_function="/".join(names)))
            continue
        if _GP.fullmatch(port_name):        # PIC12F GPIO port
            port, bit = "GP", _GP.fullmatch(port_name)[1]
            pincm = int(bit) + 1
        else:
            port, bit = _PORT.fullmatch(port_name).groups()
            pincm = (ord(port) - ord("A")) * 16 + int(bit) + 1
        alts: list[AltFunction] = []
        for function in names:
            # Remappable functions listed at their reset pin are offered through PPS below.
            if function.removesuffix("_n") in remappable:
                continue
            parsed = function_of(function)
            if parsed:
                add(alts, 0, function, *parsed, pincm)
        if port_pps:
            if f"R{port}{bit}PPS" in data["regs"]:
                for function, value in pps_out.items():
                    parsed = function_of(function)
                    if parsed and port in pps["outports"].get(function, port):
                        add(alts, value, f"{function} ({port_name})", *parsed, pincm)
            for function in pps_in:
                parsed = function_of(function)
                if parsed and port in pps["inports"].get(function, port):
                    periph, signal, _ = parsed
                    if signal in ("sck", "ss"):
                        signal += "_in"
                    add(alts, PPS_INPUT, f"{function} ({port_name})", periph, signal, "in", pincm)
        rp = next((_RP.fullmatch(n) for n in names if _RP.fullmatch(n)), None)
        if rp:
            if not rp.group(1):  # RPn: outputs and inputs; RPIn: inputs only
                for function, value in pps_out.items():
                    parsed = function_of(function)
                    if parsed:
                        add(alts, value, f"{function} (RP{rp.group(2)})", *parsed, pincm)
            for function in pps_in:
                parsed = function_of(function)
                if parsed:
                    periph, signal, _ = parsed
                    if signal in ("sck", "ss"):
                        signal += "_in"
                    add(alts, PPS_INPUT, f"{function} (RP{rp.group(1)}{rp.group(2)})", periph, signal, "in", pincm)
        add(alts, -1, f"GPIO{port}{bit}" if port != "GP" else f"GPIO{bit}",
            f"gpio{port.lower()}" if port != "GP" else "gpio", bit, "io", pincm)
        default = "/".join(n for n in names if n != port_name and not _SKIP.fullmatch(n)) or "GPIO"
        pins.append(Pin(number=number, name=port_name, port=port if port != "GP" else "A", gpio_num=int(bit), kind=PinKind.IO,
                        side=side, alt_functions=alts, default_function=default))

    def order(p: str):
        m = re.match(r"([a-z]+)(\d*)$", p)
        return (m[1], int(m[2] or 0)) if m else (p, 0)

    peripherals = [
        Peripheral(p, p.upper(), "", sorted(signals[p]), "", f"&{p}")
        for p in sorted(signals, key=order)
    ]
    display = _family_display(name.upper())
    return BoardDef(
        soc=display,
        board=name.lower(),
        vendor="microchip",
        package=f"{count}-pin",
        pin_count=count,
        pins=pins,
        peripherals=peripherals,
        flash_size_kb=data["flash"] // 1024,
        sram_size_kb=data["ram"] // 1024,
    )


class _Builder:
    """Board builder with a ``summary`` (id, soc, board, package, pin_count), so
    board lists and name lookups need not build all the parts."""

    def __init__(self, name: str, data: dict):
        self.name = name
        self.summary = {
            "name": _family_display(name), "board": name.lower(), "vendor": "microchip",
            "package": f"{len(data['pins'])}-pin", "pin_count": len(data["pins"]),
        }

    def __call__(self) -> BoardDef:
        return build_board(self.name)


def microchip_boards() -> dict:
    """Registry entries: board id (part name in lower case) -> builder."""
    return {name.lower(): _Builder(name, data) for name, data in devices().items()}
