# SPDX-License-Identifier: Apache-2.0
"""Microchip / Atmel AVR devices (ATmega, ATtiny, AT90CAN) from the device-pack data.

``src/data/microchip_avr.json.gz`` (written by ``scripts/maintenance/extract_avr_pins.py``) holds the packages of
every part, the peripheral signals of every pad, and the registers the code generator needs. This module turns a part
and a package into a :class:`BoardDef`. The board id is the part name in lower case for the part's usual package
(``atmega328p``: TQFP-32) and ``<part>_<package>`` for the others (``atmega328p_pdip28``).

Alternate functions of a pin:

- function_id -1: the plain GPIO (peripheral ``gpio<port>``);
- function_id 0: the function at its default pin;
- function_id n > 0: alternative location n of the peripheral (PORTMUX on the 0/1/2-series, REMAP on the
  ATtiny441/841, SPIPS on the ATmega16/32/64M1). A peripheral has one location: all its pins must use the same n
  (TCA0 of the tinyAVR parts is routed per output).

``pincm`` is port * 16 + bit + 1, as on the PIC parts.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .board_schema import AltFunction, BoardDef, Peripheral, Pin, PinKind, PinSide

DATA = Path(__file__).resolve().parent / "data" / "microchip_avr.json.gz"

_PORT = re.compile(r"P([A-L])(\d)$")
_PACKAGE_ORDER = (r"T?QFP", r"CQFP|QUAD", r"SO|SSOP", r"P?DIP", r"V?QFN|MLF|DRQFN|UDFN")

# signal group of the pack -> (signal, direction, datasheet name); {n} is the peripheral number
_SIGNALS = {
    "USART": {"TXD": ("tx", "out", "TXD{n}"), "RXD": ("rx", "in", "RXD{n}"), "XCK": ("xck", "io", "XCK{n}"),
              "XDIR": ("xdir", "out", "XDIR{n}"), "RTS": ("rts", "out", "RTS{n}"), "CTS": ("cts", "in", "CTS{n}")},
    "LINUART": {"TXLIN": ("tx", "out", "TXLIN"), "RXLIN": ("rx", "in", "RXLIN")},
    "SPI": {"MISO": ("miso", "in", "MISO{n}"), "MOSI": ("mosi", "out", "MOSI{n}"), "SCK": ("sck", "out", "SCK{n}"),
            "SCLK": ("sck", "out", "SCK{n}"), "SS": ("ss", "out", "SS{n}")},
    "TWI": {"SCL": ("scl", "io", "SCL{n}"), "SDA": ("sda", "io", "SDA{n}")},
    "USI": {"DI": ("di", "in", "DI"), "DO": ("do", "out", "DO"), "USCK": ("usck", "out", "USCK"),
            "SCL": ("scl", "io", "SCL"), "SDA": ("sda", "io", "SDA")},
    "CAN": {"TXCAN": ("tx", "out", "TXCAN"), "RXCAN": ("rx", "in", "RXCAN")},
    "JTAG": {k: (k.lower(), "io", k) for k in ("TCK", "TMS", "TDI", "TDO")},
}
# signals that are not a choice of the user: programming, capacitive touch, external memory bus
_SKIP = {"PTC", "MISC", "BOOT_LOAD", "SYSCFG", "RSTCTRL"}

# classic parts: the pin that is RESET unless the RSTDISBL fuse is programmed (the packs do not say)
_RESET = (
    (r"ATtiny(13A?|25|45|85)$", "PB5"), (r"ATtiny(24|44|84)A?$", "PB3"), (r"ATtiny(441|841)$", "PB3"),
    (r"ATtiny(2313A?|4313)$", "PA2"), (r"ATtiny(261|461|861)A?$", "PB7"), (r"ATtiny(87|167)$", "PB7"),
    (r"ATtiny(48|88)$", "PC6"), (r"ATtiny1634$", "PC3"), (r"ATtiny(4|5|9|10|20)$", "PB3"), (r"ATtiny10[24]$", "PA2"),
    (r"ATmega(8|48|88|168|328)(A|P|PA|PB)?$", "PC6"),
)


@lru_cache(maxsize=1)
def devices() -> dict[str, dict]:
    if not DATA.is_file():
        return {}
    return json.loads(gzip.decompress(DATA.read_bytes()))["devices"]


@lru_cache(maxsize=1)
def _by_lower() -> dict[str, str]:
    return {name.lower(): name for name in devices()}


def canonical(name: str) -> Optional[str]:
    return _by_lower().get((name or "").lower())


def device(name: str) -> Optional[dict]:
    known = canonical(name)
    return devices()[known] if known else None


def reset_pin(name: str) -> Optional[str]:
    if devices()[name]["arch"] == "xt":     # PA0 is UPDI or RESET on the ATtiny parts
        return "PA0" if name.startswith("ATtiny") else None
    return next((pin for pattern, pin in _RESET if re.match(pattern, name)), None)


@lru_cache(maxsize=None)
def parse_signal(text: str, xt: bool) -> Optional[tuple[str, str, str, str, int]]:
    """``USART0.TXD@1`` -> (peripheral, signal, direction, name, alternative); None to skip it."""
    path, _, alt = text.partition("@")
    instance, group = path.split(".", 1)
    module, number = re.match(r"([A-Z_]+?)(\d*)$", instance).groups()
    alternative = int(alt or 0)
    if module in _SKIP or (module == "USART" and group == "USCK") or (module == "SPI" and group in ("PDI", "PDO")):
        return None
    n = int(number or 0)

    def result(periph: str, signal: str, direction: str, name: str):
        if xt:
            name = f"{instance}_{group}" if not name.startswith(instance) else name
        return periph, signal, direction, name + (f" (ALT{alternative})" if alternative else ""), alternative

    if module in _SIGNALS:
        known = _SIGNALS[module].get(re.sub(r"\d$", "", group))
        if known is None:
            return None
        signal, direction, name = known
        periph = {"USART": f"uart{n}", "LINUART": "linuart", "SPI": f"spi{n}", "TWI": f"i2c{n}", "USI": "usi",
                  "CAN": "can0", "JTAG": "jtag"}[module]
        return result(periph, signal, direction, name.format(n=number))
    if module == "TC":
        if m := re.fullmatch(r"(_?)OC\d?([A-D]?)(INV)?", group):
            inverted = bool(m[1] or m[3])
            letter = m[2] or "A"
            return result(f"tc{n}", f"oc{letter.lower()}" + ("_n" if inverted else ""), "out",
                          ("/" if inverted else "") + f"OC{n}{m[2]}")
        if m := re.fullmatch(r"TOCC(\d)", group):       # ATtiny441/841: one mux per pin, listed at every timer
            return result("tocpm", f"tocc{m[1]}", "out", f"TOCC{m[1]}") if n == 1 else None
        if m := re.fullmatch(r"T(\d?)", group):         # the ATtiny441/841 list all clock inputs at every timer
            return result(f"tc{n}", "t", "in", f"T{n}") if m[1] in ("", str(n)) else None
        if m := re.fullmatch(r"ICP\d?([AB]?)", group):
            return result(f"tc{n}", "icp" + m[1].lower(), "in", f"ICP{n}{m[1]}")
        if group.startswith("TOSC"):
            return result(f"tc{n}", group.lower(), "in", group)
    if module in ("TCA", "TCB"):
        return result(f"{instance.lower()}", group.lower(), "out", f"{instance}_{group}")
    if module == "TCD":
        return result("tcd0", group.lower(), "out", f"{instance}_{group}")
    if module == "ADC":
        if group == "AREF":
            return result("adc", "aref", "analog", "AREF")
        channel = re.search(r"\d+$", group)[0]
        periph = f"adc{n}" if xt else "adc"
        return result(periph, f"ain{channel}", "analog", f"{instance}_AIN{channel}" if xt else f"ADC{channel}")
    if module == "EXINT":
        if group.startswith("PCINT"):
            digits = group[5:]
            if len(digits) == 4:        # ATDF quirk: group PCINT27 with index 27
                digits = digits[:2]
            return result("pcint", f"pcint{digits}", "in", f"PCINT{digits}")
        digits = re.sub(r"^(\d)\1$", r"\1", group[3:]) or "0"
        return result(f"int{digits}", "in", "in", f"INT{digits}")
    direction = "out" if re.search(r"OUT|^D2A|PSCOUT|CLKO|CLK0|SEG|COM|^ACO", group) else "in"
    if module in ("AC", "DAC", "LCD"):
        direction = "analog"
    if module in ("CPU", "CLKCTRL"):
        group = {"CLK0": "CLKO", "CLKO0": "CLKO", "BREAK_ALT": "BREAK"}.get(group, group)
        if group == "BREAK":
            return None
        return result("clock", group.lower(), direction, group)
    return result(instance.lower(), group.lower(), direction, f"{instance}_{group}" if xt else group)


def _pin_kind(name: str) -> PinKind:
    if name.startswith(("GND", "AGND", "UGND")):
        return PinKind.GND
    if re.match(r"A?V(CC|DD)\d*$|UVCC|VBUS", name):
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


def packages(name: str) -> list[str]:
    """The packages of a part, the usual one first."""
    def rank(package: str):
        return next((i for i, pattern in enumerate(_PACKAGE_ORDER) if re.match(pattern, package)), len(_PACKAGE_ORDER))
    return sorted(devices()[name]["packages"], key=lambda p: (rank(p), p))


def build_board(name: str, package: Optional[str] = None) -> BoardDef:
    part = canonical(name)
    if part is None:
        raise KeyError(name)
    data = devices()[part]
    package = package or packages(part)[0]
    pads = data["packages"][package]
    xt = data["arch"] == "xt"
    reset = reset_pin(part)
    pins: list[Pin] = []
    signals: dict[str, set[str]] = {}
    for number, pad in enumerate(pads, start=1):
        pad, _, ball = pad.partition("@")
        side = _side(number, len(pads))
        suffix = f" [{ball}]" if ball else ""
        match = _PORT.match(pad)
        analog = re.fullmatch(r"ADC(\d+)", pad)     # analog-only inputs of the ATmega TQFP packages
        if not match and not analog:
            pins.append(Pin(number=number, name=pad, kind=_pin_kind(pad), side=side, default_function=pad + suffix))
            continue
        port, bit = match.groups() if match else ("", "")
        pincm = (ord(port) - ord("A")) * 16 + int(bit) + 1 if match else 1000 + int(analog[1])
        alts: list[AltFunction] = []
        seen = set()
        for text in data["pads"].get(pad, []) if match else [f"ADC.{pad}"]:
            parsed = parse_signal(text, xt)
            if parsed is None or parsed[:2] + parsed[4:] in seen:
                continue
            periph, signal, direction, label, alternative = parsed
            seen.add(parsed[:2] + parsed[4:])
            alts.append(AltFunction(function_id=alternative, pincm=pincm, name=label, peripheral=periph, signal=signal,
                                    direction=direction))
            signals.setdefault(periph, set()).add(signal)
        if match:
            alts.append(AltFunction(function_id=-1, pincm=pincm, name=f"GPIO{port}{bit}", peripheral=f"gpio{port.lower()}",
                                    signal=bit, direction="io"))
            signals.setdefault(f"gpio{port.lower()}", set()).add(bit)
        default = "GPIO"
        if pad == reset:
            default = "UPDI/RESET" if xt else "RESET"
        elif analog:
            default = pad
        pins.append(Pin(number=number, name=pad, port=port, gpio_num=int(bit) if match else -1, kind=PinKind.IO, side=side,
                        alt_functions=alts, default_function=default + suffix))

    def order(periph: str):
        m = re.match(r"([a-z]+)(\d*)$", periph)
        return (m[1], int(m[2] or 0)) if m else (periph, 0)

    peripherals = [Peripheral(p, p.upper(), "", sorted(signals[p]), "", f"&{p}") for p in sorted(signals, key=order)]
    return BoardDef(
        soc=part, board=board_id(part, package), vendor="microchip", package=package, pin_count=len(pads), pins=pins,
        peripherals=peripherals, flash_size_kb=max(data["flash"] // 1024, 1), sram_size_kb=max(data["ram"] // 1024, 1),
        clock_hz=20_000_000 if xt else 8_000_000,
    )


def board_id(part: str, package: str) -> str:
    if package == packages(part)[0]:
        return part.lower()
    return f"{part}_{re.sub(r'[^A-Za-z0-9]+', '', package)}".lower()


class _Builder:
    """Board builder with a ``summary``, so board lists and lookups need not build all the parts."""

    def __init__(self, part: str, package: str):
        self.part = part
        self.package = package
        self.summary = {
            "name": part, "board": board_id(part, package), "vendor": "microchip", "package": package,
            "pin_count": len(devices()[part]["packages"][package]),
        }

    def __call__(self) -> BoardDef:
        return build_board(self.part, self.package)


def avr_boards() -> dict:
    """Registry entries: board id -> builder, one per part and package."""
    return {board_id(part, package): _Builder(part, package) for part in devices() for package in packages(part)}


# ── Arduino ───────────────────────────────────────────────────────────
# Arduino pin number -> port pin of the boards in the official Arduino AVR core (checked against the core's variants).
# Other cores (MiniCore, MegaCoreX, ATTinyCore, megaTinyCore ...) define PIN_Pxn names instead.
_UNO = [f"PD{i}" for i in range(8)] + [f"PB{i}" for i in range(6)] + [f"PC{i}" for i in range(6)]
_MEGA = (["PE0", "PE1", "PE4", "PE5", "PG5", "PE3", "PH3", "PH4", "PH5", "PH6", "PB4", "PB5", "PB6", "PB7", "PJ1", "PJ0",
          "PH1", "PH0", "PD3", "PD2", "PD1", "PD0"] + [f"PA{i}" for i in range(8)] + [f"PC{i}" for i in range(7, -1, -1)]
         + ["PD7", "PG2", "PG1", "PG0"] + [f"PL{i}" for i in range(7, -1, -1)] + ["PB3", "PB2", "PB1", "PB0"]
         + [f"PF{i}" for i in range(8)] + [f"PK{i}" for i in range(8)])
_LEONARDO = ["PD2", "PD3", "PD1", "PD0", "PD4", "PC6", "PD7", "PE6", "PB4", "PB5", "PB6", "PB7", "PD6", "PC7", "PB3", "PB1",
             "PB2", "PB0", "PF7", "PF6", "PF5", "PF4", "PF1", "PF0", "PD4", "PD7", "PB4", "PB5", "PB6", "PD6", "PD5"]
ARDUINO = {
    "ATmega328P": ("arduino:avr:uno", "uno", _UNO),
    "ATmega2560": ("arduino:avr:mega", "megaatmega2560", _MEGA),
    "ATmega32U4": ("arduino:avr:leonardo", "leonardo", _LEONARDO),
}


def part_of_board(board: str) -> Optional[str]:
    """The AVR part of a board id (``atmega328p_pdip28`` -> ``ATmega328P``), or None."""
    return canonical(board) or canonical((board or "").rpartition("_")[0])


def arduino_profile(board: str, target: str) -> dict[str, str]:
    """Build profile of the Arduino board that carries the part, for the ``arduino`` / ``platformio`` target."""
    known = ARDUINO.get(part_of_board(board) or "")
    if known is None:
        return {}
    if target == "arduino":
        return {"fqbn": known[0]}
    return {"platform": "atmelavr", "board": known[1], "framework": "arduino", "monitor_speed": "115200"}


def arduino_pin_macros(board: str, pin_names: list[str]) -> Optional[list[str]]:
    """``PIN_Pxn`` fallbacks for the official core (None if the board is not an AVR part)."""
    part = part_of_board(board)
    if part is None:
        return None
    table = ARDUINO.get(part, ("", "", []))[2]
    lines = []
    for name in sorted(set(pin_names)):
        if name in table:
            lines += [f"#ifndef PIN_{name}", f"#define PIN_{name} {table.index(name)}", "#endif"]
    return lines
