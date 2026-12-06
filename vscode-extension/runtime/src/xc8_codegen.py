# SPDX-License-Identifier: Apache-2.0
"""MPLAB-style bare-metal output for 8-bit Microchip PIC12F / PIC16F / PIC18F (XC8).

Same layout as the 16-bit output (:mod:`src.mplab_codegen`): MCC-style
``mcc_generated_files/`` plus, for the ``project`` scope, ``main.c``, an
MPLAB X project and ``xc8.mk``.

8-bit parts differ a lot between generations, so every register is looked up
in the part's data (:mod:`src.microchip_pic`) before it is written:

- clock: newer parts (OSCCON1/OSCFRQ) run HFINTOSC at 16 MHz; parts with an
  IRCF field in OSCCON run the internal oscillator at its highest frequency
  without PLL; older parts use their fixed 4/8 MHz internal oscillator; parts
  without one assume a 20 MHz HS crystal (with a warning);
- pins: whole-register writes as MCC does (LATx, TRISx, ANSELx, WPUx,
  ODCONx), or ANS/PCFG bits, ADCON1.PCFG and CMCON on older parts;
- PPS: RxyPPS / xxxPPS (PPSLOCK) or RPORn / RPINRn (PIC18 J);
- UART: EUSART (RCSTA/TXSTA/BAUDCON/SPBRG) or the newer UART (UxCON0);
- SPI and I2C host: MSSP (SSPxCON1) or the newer SPI / I2C modules.
"""

from __future__ import annotations

import re
import textwrap
from collections import defaultdict
from typing import Optional

from .microchip_pic import PPS_INPUT
from .mplab_codegen import BAUDS, I2C_HZ, SPI_HZ, _banner, _c_name

_INTERNAL_FOSC = ("INTOSCIO", "INTRCIO", "INTOSC", "INTIO67", "IRCIO67", "INTIO2", "INTOSCIO_EC",
                  "INTRC_NOCLKOUT", "INTOSC_NOCLKOUT", "IntRC", "INTRC_IO", "INTIO1")
_PIN = re.compile(r"(?:R([A-K])|(GP))(\d)$")


def eight_bit(data: dict) -> bool:
    return data.get("family") in ("PIC12F", "PIC16F", "PIC18F")


def mcpu(name: str) -> str:
    """xc8-cc -mcpu value: PIC18F47Q43 -> 18F47Q43."""
    return re.sub(r"^PIC", "", name.upper())


class Gen8:
    def __init__(self, assignments: list, board: str, part: str, data: dict):
        self.a = assignments
        self.board = board
        self.part = part
        self.data = data
        self.regs: dict[str, list[str]] = data["regs"]
        self.config: dict[str, list[str]] = data["config"]
        self.pps = data["pps"]
        self.baseline = data.get("arch") == "16c5x"
        self.warnings: list[str] = []
        self.pragmas: list[tuple[str, str, str]] = []
        self.files: dict[str, str] = {}
        self.modules: list[tuple[str, str]] = []
        self.pin_names = {}
        for names in data["pins"]:
            key = next((n for n in names if _PIN.fullmatch(n)), names[0])
            self.pin_names[key] = names
        self.fosc = 4_000_000
        self.clock_text = ""
        self.clock_lines: list[str] = []
        # pins that a peripheral wants as outputs / open drain (filled before pins())
        self.force_out: set[str] = set()
        self.force_od: set[str] = set()

    # ── helpers ──────────────────────────────────────────────────────
    def has(self, reg: str, field: Optional[str] = None) -> bool:
        return reg in self.regs and (field is None or field in self.regs[reg])

    def first(self, *regs: str) -> Optional[str]:
        return next((r for r in regs if r and r in self.regs), None)

    def pragma(self, field: str, *choices: str, why: str = "") -> Optional[str]:
        for choice in choices:
            if choice in self.config.get(field, []):
                self.pragmas.append((field, choice, why))
                return choice
        return None

    def field_reg(self, prefix: str, field: str) -> Optional[str]:
        return next((r for r, fields in self.regs.items() if r.startswith(prefix) and field in fields), None)

    # ── config bits and clock ────────────────────────────────────────
    def clock(self) -> None:
        cfg = self.config
        osc_field = "FOSC" if "FOSC" in cfg else ("OSC" if "OSC" in cfg else None)
        internal = None
        if osc_field:
            values = cfg[osc_field]
            internal = next((v for v in _INTERNAL_FOSC if v in values), None)
            internal = internal or next((v for v in values if "INT" in v.upper() and "IO" in v.upper()
                                         and "PLL" not in v.upper()), None)
        ircf = self.data.get("ircf", 0)
        name = self.part.upper()

        if self.has("OSCFRQ") and self.has("OSCCON1"):
            self.pragma("FEXTOSC", "OFF", why="no external oscillator")
            self.pragma("RSTOSC", "HFINTOSC_1MHZ", "HFINTOSC_1MHz", "HFINT1", why="start on HFINTOSC")
            self.fosc = 16_000_000
            self.clock_text = "HFINTOSC 16 MHz (OSCFRQ = 16 MHz, NDIV = 1)"
            self.clock_lines = [
                "    OSCCON1 = 0x60; /* NOSC = HFINTOSC, NDIV = 1:1 */",
                "    OSCFRQ = 0x05;  /* HFFRQ = 16 MHz */",
            ]
        elif ircf and internal:
            self.pragma(osc_field, internal, why="internal oscillator, its pins free for I/O")
            if ircf >= 4:
                value, self.fosc = (1 << ircf) - 1, 16_000_000
            elif ircf == 3:
                value = 0b111
                self.fosc = 16_000_000 if re.match(r"PIC18F\d+K\d", name) else 8_000_000
            else:
                value = 0b11
                self.fosc = 16_000_000 if name.startswith("PIC16F72") else 8_000_000
            self.clock_text = f"internal oscillator {self.fosc // 1_000_000} MHz (OSCCON.IRCF = 0x{value:X}), no PLL"
            if self.has("OSCCON", "IRCF"):
                self.clock_lines = [f"    OSCCONbits.IRCF = 0x{value:X}; /* {self.fosc // 1_000_000} MHz */"]
            else:
                self.clock_lines = [f"    OSCCONbits.IRCF{i} = 1;" for i in range(ircf)]
            if "SPLLEN" in self.regs.get("OSCCON", []):
                self.clock_lines.append("    OSCCONbits.SPLLEN = 0; /* no 4x PLL */")
        elif internal:
            self.pragma(osc_field, internal, why="internal oscillator, its pins free for I/O")
            self.fosc = 4_000_000
            if self.pragma("IOSCFS", "8MHZ", why="internal oscillator at 8 MHz"):
                self.fosc = 8_000_000
            self.clock_text = f"internal oscillator {self.fosc // 1_000_000} MHz"
        else:
            if osc_field:
                self.pragma(osc_field, "HS", why="external crystal")
            self.fosc = 20_000_000
            self.clock_text = "external 20 MHz crystal (HS); the part has no internal oscillator"
            self.warnings.append(f"{self.part} has no internal oscillator: the code assumes a 20 MHz crystal "
                                 "(HS); change _XTAL_FREQ in clock.h to your crystal")

    def config_bits(self) -> None:
        self.clock()
        self.pragma("WDTE", "OFF", why="watchdog off")
        self.pragma("WDTEN", "OFF", why="watchdog off")
        self.pragma("WDT", "OFF", why="watchdog off")
        self.pragma("XINST", "OFF", why="XC8 needs the legacy instruction set")
        self.pragma("PBADEN", "OFF", "DIG", why="PORTB digital after reset")
        self.pragma("PPS1WAY", "OFF", why="PPS can be unlocked again at run time")
        self.pragma("IOL1WAY", "OFF", why="PPS can be unlocked again at run time")
        self.pragma("LVP", "ON", why="low-voltage programming (the default)")
        lines = [_banner("mcc_generated_files/system/config_bits.c", "configuration bits", self.part), "#include <xc.h>\n"]
        for field, value, why in self.pragmas:
            lines.append(f"#pragma config {field} = {value}" + (f"  /* {why} */" if why else ""))
        chosen = {field for field, _, _ in self.pragmas}
        rest = [(f, v) for f, v in self.data.get("config_default", {}).items() if f not in chosen]
        if rest:
            lines.append("\n/* Every other setting at its erased (default) value, so each word is complete */")
            lines += [f"#pragma config {f} = {v}" for f, v in rest]
        self.files["mcc_generated_files/system/config_bits.c"] = "\n".join(lines) + "\n"

        self.files["mcc_generated_files/system/clock.h"] = _banner("mcc_generated_files/system/clock.h", "clock", self.part) + textwrap.dedent(f"""\
            #ifndef CLOCK_H
            #define CLOCK_H

            /* {self.clock_text}. The instruction clock is Fosc / 4. */
            #ifndef _XTAL_FREQ
            #define _XTAL_FREQ {self.fosc}UL
            #endif
            #define CLOCK_SystemFrequencyGet() (_XTAL_FREQ)

            void CLOCK_Initialize(void);

            #endif
        """)
        body = self.clock_lines or ["    /* The configuration bits select the clock; nothing to switch at run time. */"]
        self.files["mcc_generated_files/system/clock.c"] = (
            _banner("mcc_generated_files/system/clock.c", "clock", self.part)
            + '#include <xc.h>\n#include "clock.h"\n\nvoid CLOCK_Initialize(void)\n{\n' + "\n".join(body) + "\n}\n"
        )

    # ── pins ─────────────────────────────────────────────────────────
    def _port_regs(self, port: str) -> dict[str, Optional[str]]:
        if port == "GP":
            # XC8 names the baseline parts' write-only TRIS register TRISGPIO.
            tris = "TRISGPIO" if self.baseline and self.has("TRISIO") else self.first("TRISIO", "TRISGPIO")
            return {"tris": tris, "lat": self.first("GPIO"), "port": self.first("GPIO"),
                    "ansel": None, "wpu": self.first("WPU", "WPUA"), "odc": None}
        return {
            "tris": self.first(f"TRIS{port}"),
            "lat": self.first(f"LAT{port}", f"PORT{port}"),
            "port": self.first(f"PORT{port}"),
            "ansel": self.first(f"ANSEL{port}"),
            "wpu": self.first(f"WPU{port}") or (self.first("WPU") if port == "A" else None),
            "odc": self.first(f"ODCON{port}"),
        }

    def _bit_field(self, reg: Optional[str], *candidates: str) -> Optional[str]:
        if reg is None:
            return None
        return next((c for c in candidates if c in self.regs.get(reg, [])), None)

    def _analog_channel(self, pin: str) -> Optional[int]:
        return next((int(n[2:]) for n in self.pin_names.get(pin, []) if re.fullmatch(r"AN\d+", n)), None)

    def _analog_lines(self, ports: list[str], analog: set[str]) -> list[str]:
        """Analog/digital selection for parts without per-port ANSELx registers."""
        lines: list[str] = []
        channels = {ch for pin in analog if (ch := self._analog_channel(pin)) is not None}
        all_channels = {ch for pin in self.pin_names if (ch := self._analog_channel(pin)) is not None}
        # ANSEL/ANSELH with one ANS<n> (or AN<n>) bit per channel, ANCONx with PCFG<n> (1 = digital).
        for reg in sorted(r for r in self.regs if re.fullmatch(r"ANSEL|ANSELH|ANCON\d", r)):
            for field in self.regs[reg]:
                m = re.fullmatch(r"(?:ANS|AN|ANSEL)(\d+)", field) if reg.startswith("ANSEL") else re.fullmatch(r"PCFG(\d+)", field)
                if not m:
                    continue
                ch = int(m[1])
                is_analog = ch in channels
                value = int(is_analog) if reg.startswith("ANSEL") else int(not is_analog)
                lines.append(f"    {reg}bits.{field} = {value}; /* AN{ch} {'analog' if is_analog else 'digital'} */")
        if not lines and any(f.startswith("PCFG") for f in self.regs.get("ADCON1", [])):
            fields = self.regs["ADCON1"]
            if "ADFM" in fields or not any(f.startswith("VCFG") for f in fields):
                # PIC16F87x / PIC18Fxx2 table: 0x06 = all digital, 0x00 = all analog
                if channels:
                    lines.append("    ADCON1 = 0x00; /* PCFG: every ANx pin analog - pick your mix from the datasheet table */")
                    self.warnings.append("ADCON1.PCFG makes all ANx pins analog; choose the PCFG value for your "
                                         "channels from the datasheet's table")
                else:
                    lines.append("    ADCON1 = 0x06; /* PCFG: all pins digital */")
            else:
                top = max(channels) if channels else -1
                value = 0x0F if top < 0 else max(0, 14 - top)
                lines.append(f"    ADCON1 = 0x{value:02X}; /* PCFG: AN0..AN{top} analog, the rest digital, Vref = VDD/VSS */"
                             if top >= 0 else "    ADCON1 = 0x0F; /* PCFG: all pins digital */")
                missing = sorted(set(range(top + 1)) - channels) if top >= 0 else []
                if missing:
                    self.warnings.append("ADCON1.PCFG makes AN0..AN%d analog: AN%s become analog too" % (top, ", AN".join(map(str, missing))))
        elif not lines and all_channels and not any(self.has(f"ANSEL{p}") for p in ports):
            self.warnings.append("no analog-select register found; check the ADC's pin configuration in the datasheet")
        for cm in ("CMCON", "CMCON0"):
            fields = self.regs.get(cm, [])
            if "CM0" in fields or "CM" in fields:
                lines.append(f"    {cm} = 0x07; /* comparators off: their pins are digital */")
                break
        return lines

    def _pps_lines(self, a, port: str, bit: int, function: str) -> list[str]:
        """PPS writes for one assignment (port-based or RP-based)."""
        lines: list[str] = []
        inreg = self.pps.get("inreg", {})
        rp = re.search(r"\(RP(\d+)\)", a.af_name)
        both = a.peripheral.startswith("i2c") or a.signal in ("ck", "dt")   # bidirectional: map in and out
        if rp:
            n = int(rp[1])
            if a.function_id > 0 and a.function_id != PPS_INPUT:
                reg = self.first(f"RPOR{n}")
                if reg:
                    lines.append(f"    {reg} = {a.function_id}; /* RP{n} ({a.pin_name}) <- {function} */")
                else:
                    self.warnings.append(f"RP{n}: no RPOR{n} register; {function} not mapped")
            if a.function_id == PPS_INPUT or (both and function in inreg):
                reg = inreg.get(function)
                if reg:
                    lines.append(f"    {reg} = {n}; /* {function} <- RP{n} ({a.pin_name}) */")
            return lines
        if port == "GP":
            return lines
        value = (ord(port) - ord("A")) << 3 | bit
        if a.function_id > 0 and a.function_id != PPS_INPUT or (both and function in self.pps["out"]):
            out_value = a.function_id if a.function_id not in (0, PPS_INPUT) else self.pps["out"][function]
            reg = f"R{port}{bit}PPS"
            if self.has(reg):
                lines.append(f"    {reg} = 0x{out_value:02X}; /* {a.pin_name} <- {function} */")
        if a.function_id == PPS_INPUT or (both and function in inreg):
            reg = inreg.get(function)
            if reg:
                lines.append(f"    {reg} = 0x{value:02X}; /* {function} <- {a.pin_name} */")
            else:
                self.warnings.append(f"{function}: no PPS input register found; input not mapped")
        return lines

    def pins(self) -> None:
        ports = sorted({(m[1] or m[2]) for n in self.pin_names if (m := _PIN.fullmatch(n))})
        outputs: dict[str, int] = defaultdict(int)
        analog: dict[str, int] = defaultdict(int)
        pullup: dict[str, int] = defaultdict(int)
        opendrain: dict[str, int] = defaultdict(int)
        analog_pins: set[str] = set()
        pps_lines: list[str] = []
        comments: list[str] = []
        macros: list[str] = []
        used: dict[str, str] = {}
        rb_pullups = False
        for a in sorted(self.a, key=lambda x: x.pin_name):
            m = _PIN.fullmatch(a.pin_name)
            if not m:
                self.warnings.append(f"{a.peripheral}.{a.signal}: {a.pin_name} is not an I/O pin; left out")
                continue
            if a.pin_name in used:
                self.warnings.append(f"{a.pin_name}: already used by {used[a.pin_name]}; {a.peripheral}.{a.signal} left out")
                continue
            used[a.pin_name] = f"{a.peripheral}.{a.signal}"
            port, bit = m[1] or m[2], int(m[3])
            regs = self._port_regs(port)
            comments.append(f"    /* {a.pin_name}: {a.peripheral}.{a.signal}" + (f" ({a.custom_name})" if a.custom_name else "") + " */")
            if a.direction == "analog":
                analog[port] |= 1 << bit
                analog_pins.add(a.pin_name)
            output = (a.function_id == -1 and a.direction != "in" and not (a.input_enable and a.direction != "out")) \
                or (a.function_id != -1 and a.direction == "out") \
                or (a.peripheral.startswith("spi") and a.signal in ("sck", "ss")) \
                or a.pin_name in self.force_out
            if output:
                outputs[port] |= 1 << bit
            if a.bias_pull_up:
                if regs["wpu"]:
                    pullup[port] |= 1 << bit
                elif port == "B" and (self.field_reg("OPTION_REG", "nRBPU") or self.field_reg("INTCON2", "nRBPU")
                                      or self.field_reg("INTCON2", "RBPU")):
                    rb_pullups = True
                    self.warnings.append(f"{a.pin_name}: PORTB pull-ups are switched on together (nRBPU)")
                else:
                    self.warnings.append(f"{a.pin_name}: no pull-up on this pin")
            if a.bias_pull_down:
                self.warnings.append(f"{a.pin_name}: 8-bit PICs have no pull-downs")
            if a.drive_open_drain or a.pin_name in self.force_od:
                if regs["odc"]:
                    opendrain[port] |= 1 << bit
                elif a.drive_open_drain:
                    self.warnings.append(f"{a.pin_name}: no open-drain control on this pin")
            function = a.af_name.split(" ")[0]
            if a.function_id != -1:
                pps_lines += self._pps_lines(a, port, bit, function)
            if a.function_id == -1:
                macros += self._gpio_macros(a, port, bit, regs)

        body: list[str] = list(comments)
        if body:
            body.append("")
        for port in ports:
            regs = self._port_regs(port)
            if not regs["tris"]:
                continue
            label = "GPIO" if port == "GP" else f"PORT{port}"
            body.append(f"    /* {label} */")
            body.append(f"    {regs['lat']} = 0x00;")
            tris = 0xFF & ~outputs[port]
            if self.baseline:
                body.append(f"    {regs['tris']} = 0x{tris:02X}; /* 1 = input (write-only on baseline parts) */")
            else:
                body.append(f"    {regs['tris']} = 0x{tris:02X}; /* 1 = input */")
            if regs["ansel"]:
                body.append(f"    {regs['ansel']} = 0x{analog[port]:02X}; /* 1 = analog */")
            if regs["wpu"]:
                body.append(f"    {regs['wpu']} = 0x{pullup[port]:02X}; /* weak pull-ups */")
            if regs["odc"]:
                body.append(f"    {regs['odc']} = 0x{opendrain[port]:02X}; /* open drain */")
        body += self._analog_lines(ports, analog_pins)
        if (any(pullup.values()) or rb_pullups) and not self.baseline:
            for reg in ("OPTION_REG", "INTCON2"):
                field = self._bit_field(reg, "nWPUEN", "nRBPU", "nGPPU", "nRAPU", "nRABPU", "RBPU")
                if field:
                    body.append(f"    {reg}bits.{field} = 0; /* weak pull-ups enabled */")
                    break
        if self.baseline:
            self.warnings.append("baseline part: TRIS and OPTION are write-only; pull-ups and analog inputs "
                                 "keep their reset settings")
        if pps_lines:
            if self.has("PPSLOCK"):
                unlock = ["    PPSLOCK = 0x55;", "    PPSLOCK = 0xAA;", "    PPSLOCKbits.PPSLOCKED = 0; /* unlock PPS */"]
                lock = ["    PPSLOCK = 0x55;", "    PPSLOCK = 0xAA;", "    PPSLOCKbits.PPSLOCKED = 1; /* lock PPS */"]
            else:
                unlock = ["    /* PPS is unlocked after reset (PPSCON.IOLOCK = 0) */"]
                lock = []
            body += ["", "    /* Peripheral pin select */", *unlock, *pps_lines, *lock]
        self.files["mcc_generated_files/system/pins.h"] = (
            _banner("mcc_generated_files/system/pins.h", "pins", self.part)
            + "#ifndef PINS_H\n#define PINS_H\n\n#include <xc.h>\n\n" + "\n".join(macros)
            + "\nvoid PINS_Initialize(void);\n\n#endif\n"
        )
        self.files["mcc_generated_files/system/pins.c"] = (
            _banner("mcc_generated_files/system/pins.c", "pins", self.part)
            + '#include <xc.h>\n#include "pins.h"\n\nvoid PINS_Initialize(void)\n{\n' + "\n".join(body or ["    /* No pins */"]) + "\n}\n"
        )

    def _gpio_macros(self, a, port: str, bit: int, regs: dict) -> list[str]:
        name = _c_name(a.custom_name or a.pin_name)
        lat, prt, tris = regs["lat"], regs["port"], regs["tris"]
        lat_f = self._bit_field(lat, f"LAT{port}{bit}", f"R{port}{bit}", f"GP{bit}", f"GPIO{bit}")
        port_f = self._bit_field(prt, f"R{port}{bit}", f"GP{bit}", f"GPIO{bit}")
        tris_f = self._bit_field(tris, f"TRIS{port}{bit}", f"TRISIO{bit}", f"TRISA{bit}")
        mask = f"(1u << {bit})"
        set_hi = f"({lat}bits.{lat_f} = 1)" if lat_f else f"({lat} |= {mask})"
        set_lo = f"({lat}bits.{lat_f} = 0)" if lat_f else f"({lat} &= (uint8_t)~{mask})"
        toggle = f"({lat}bits.{lat_f} ^= 1)" if lat_f else f"({lat} ^= {mask})"
        get = f"({prt}bits.{port_f})" if port_f else f"(({prt} >> {bit}) & 1u)"
        out = [
            f"/* {a.pin_name}{' - ' + a.custom_name if a.custom_name else ''} */",
            f"#define IO_{name}_SetHigh()        {set_hi}",
            f"#define IO_{name}_SetLow()         {set_lo}",
            f"#define IO_{name}_Toggle()         {toggle}",
            f"#define IO_{name}_GetValue()       {get}",
        ]
        if tris_f and not self.baseline:
            out += [
                f"#define IO_{name}_SetDigitalInput()  ({tris}bits.{tris_f} = 1)",
                f"#define IO_{name}_SetDigitalOutput() ({tris}bits.{tris_f} = 0)",
            ]
        return out + [""]

    # ── peripherals ──────────────────────────────────────────────────
    def _flag(self, *fields: str) -> Optional[str]:
        """``PIRxbits.<field>`` of the first interrupt flag that exists."""
        for field in fields:
            reg = next((r for r, f in sorted(self.regs.items()) if re.fullmatch(r"PIR\d+", r) and field in f), None)
            if reg:
                return f"{reg}bits.{field}"
        return None

    def _baud(self, options: list[tuple[int, int]]) -> tuple[int, int, int, float, int]:
        """(baud, divisor, brg, error %, option index) for the fastest standard rate within 2 %."""
        for baud in BAUDS:
            for i, (div, limit) in enumerate(options):
                brg = round(self.fosc / (div * baud)) - 1
                if 0 <= brg <= limit:
                    error = abs(self.fosc / (div * (brg + 1)) - baud) / baud * 100
                    if error < 2.0:
                        return baud, div, brg, error, i
        div, limit = options[-1]
        brg = min(max(round(self.fosc / (div * 9600)) - 1, 0), limit)
        return 9600, div, brg, abs(self.fosc / (div * (brg + 1)) - 9600) / 96, len(options) - 1

    def _uart_files(self, n: int, init: list[str], baud: int, tx_wait: str, rx_ready: str, txreg: str, rcreg: str,
                    overrun: str = "") -> None:
        path = f"mcc_generated_files/uart/uart{n}"
        self.files[f"{path}.h"] = _banner(f"{path}.h", f"UART{n}", self.part) + textwrap.dedent(f"""\
            #ifndef UART{n}_H
            #define UART{n}_H

            #include <stdbool.h>
            #include <stdint.h>

            #define UART{n}_BAUD {baud}UL

            void UART{n}_Initialize(void);
            void UART{n}_Write(uint8_t byte);
            bool UART{n}_IsRxReady(void);
            uint8_t UART{n}_Read(void);

            #endif
        """)
        self.files[f"{path}.c"] = _banner(f"{path}.c", f"UART{n}", self.part) + (
            f'#include <xc.h>\n#include "uart{n}.h"\n\n'
            f"void UART{n}_Initialize(void)\n{{\n" + "\n".join(init) + "\n}\n\n"
            f"void UART{n}_Write(uint8_t byte)\n{{\n    while ({tx_wait}) {{\n    }}\n    {txreg} = byte;\n}}\n\n"
            f"bool UART{n}_IsRxReady(void)\n{{\n    return {rx_ready};\n}}\n\n"
            f"uint8_t UART{n}_Read(void)\n{{\n{overrun}    while (!UART{n}_IsRxReady()) {{\n    }}\n    return {rcreg};\n}}\n"
        )
        self.modules.append((f"UART{n}_Initialize", f"../uart/uart{n}.h"))

    def uart(self, n: int, sigs: dict) -> None:
        one = n == 1
        if self.has(f"U{n}CON0"):                              # PIC18 K42 / Q-series UART
            baud, div, brg, error, _ = self._baud([(4, 0xFFFF), (16, 0xFFFF)])
            init = [
                f"    /* {baud} baud 8N1 from Fosc = {self.fosc} Hz */",
                f"    U{n}CON0 = 0x00;",
                f"    U{n}CON1 = 0x00;",
                f"    U{n}CON2 = 0x00;",
                f"    U{n}BRGL = 0x{brg & 0xFF:02X};",
                f"    U{n}BRGH = 0x{brg >> 8:02X}; /* Fosc / ({div} * (BRG + 1)) = {self.fosc / (div * (brg + 1)):.0f} ({error:.1f}% error) */",
            ]
            if "cts" in sigs or "rts" in sigs:
                init.append(f"    U{n}CON2bits.FLO = 2; /* hardware flow control (CTS/RTS) */")
            init += [
                f"    U{n}CON0 = 0x{0x30 | (0x80 if div == 4 else 0):02X}; /* {'BRGS, ' if div == 4 else ''}TXEN, RXEN, asynchronous 8-bit */",
                f"    U{n}CON1bits.ON = 1;",
            ]
            self._uart_files(n, init, baud, f"U{n}FIFObits.TXBF", f"!U{n}FIFObits.RXBE", f"U{n}TXB", f"U{n}RXB")
            return
        sta = self.first(f"RC{n}STA", f"RCSTA{n}", "RCSTA" if one else "")
        txsta = self.first(f"TX{n}STA", f"TXSTA{n}", "TXSTA" if one else "")
        if not sta or not txsta:
            self.warnings.append(f"uart{n}: no EUSART registers; pins set, UART not initialised")
            return
        baudcon = self.first(f"BAUD{n}CON", f"BAUDCON{n}", f"BAUDCTL{n}", "BAUDCON" if one else "", "BAUDCTL" if one else "")
        brgl = self.first(f"SP{n}BRGL", f"SPBRG{n}", f"SP{n}BRG", "SPBRGL" if one else "", "SPBRG" if one else "")
        brgh = self.first(f"SP{n}BRGH", f"SPBRGH{n}", "SPBRGH" if one else "")
        txreg = self.first(f"TX{n}REG", f"TXREG{n}", "TXREG" if one else "")
        rcreg = self.first(f"RC{n}REG", f"RCREG{n}", "RCREG" if one else "")
        if not brgl or not txreg or not rcreg:
            self.warnings.append(f"uart{n}: EUSART registers incomplete; pins set, UART not initialised")
            return
        brg16 = baudcon is not None and "BRG16" in self.regs[baudcon] and brgh is not None
        options = [(4, 0xFFFF), (16, 0xFFFF)] if brg16 else [(16, 0xFF), (64, 0xFF)]
        baud, div, brg, error, _ = self._baud(options)
        init = [f"    /* {baud} baud 8N1 from Fosc = {self.fosc} Hz: Fosc / ({div} * (BRG + 1)) = "
                f"{self.fosc / (div * (brg + 1)):.0f} ({error:.1f}% error) */"]
        if brg16:
            init.append(f"    {baudcon}bits.BRG16 = 1;")
            init += [f"    {brgl} = 0x{brg & 0xFF:02X};", f"    {brgh} = 0x{brg >> 8:02X};"]
            brgh_bit = div == 4
        else:
            init.append(f"    {brgl} = 0x{brg:02X};")
            brgh_bit = div == 16
        init += [
            f"    {txsta} = 0x{0x20 | (0x04 if brgh_bit else 0):02X}; /* TXEN{', BRGH' if brgh_bit else ''}, asynchronous */",
            f"    {sta} = 0x90;  /* SPEN, CREN */",
        ]
        if "cts" in sigs or "rts" in sigs:
            self.warnings.append(f"uart{n}: the EUSART has no hardware flow control; drive RTS/CTS as GPIO")
        tx_flag = self._flag(f"TX{n}IF", "TXIF" if one else "")
        rx_flag = self._flag(f"RC{n}IF", "RCIF" if one else "")
        tx_wait = f"!{tx_flag}" if tx_flag else f"!{txsta}bits.TRMT"
        rx_ready = rx_flag or "false"
        if not rx_flag:
            self.warnings.append(f"uart{n}: no RCIF flag found; UART{n}_IsRxReady() always returns false")
        overrun = f"    if ({sta}bits.OERR) {{\n        {sta}bits.CREN = 0;\n        {sta}bits.CREN = 1;\n    }}\n"
        self._uart_files(n, init, baud, tx_wait, rx_ready, txreg, rcreg, overrun)

    def spi(self, n: int, sigs: dict) -> None:
        path = f"mcc_generated_files/spi/spi{n}"
        if self.has(f"SPI{n}CON0"):                            # PIC18 K42 / Q-series SPI
            brg = max(round(self.fosc / (2 * SPI_HZ)) - 1, 0)
            rx_flag = self._flag(f"SPI{n}RXIF")
            lines = [
                f"    SPI{n}CON0 = 0x00;",
                f"    SPI{n}CON1 = 0x40; /* CKE = 1: mode 0 */",
                f"    SPI{n}CON2 = 0x03; /* TXR, RXR: full duplex */",
                f"    SPI{n}CLK = 0x00;  /* Fosc */",
                f"    SPI{n}BAUD = {brg};   /* {self.fosc / (2 * (brg + 1)) / 1000:.0f} kHz: Fosc / (2 * (BAUD + 1)) */",
                f"    SPI{n}CON0 = 0x83; /* EN, host, BMODE */",
            ]
            wait = f"!{rx_flag}" if rx_flag else f"!SPI{n}STATUSbits.RXBF"
            buf_w, buf_r = f"SPI{n}TXB", f"SPI{n}RXB"
        else:
            con = self.first(f"SSP{n}CON1", "SSPCON1" if n == 1 else "", "SSPCON" if n == 1 else "")
            stat = self.first(f"SSP{n}STAT", "SSPSTAT" if n == 1 else "")
            buf = self.first(f"SSP{n}BUF", "SSPBUF" if n == 1 else "")
            if not con or not stat or not buf:
                self.warnings.append(f"spi{n}: no MSSP{n} registers; pins set, SPI not initialised")
                return
            fast = self.fosc <= 4_000_000
            lines = [
                f"    {con} = 0x00;",
                f"    {stat} = 0x40; /* CKE = 1, SMP = 0: mode 0 */",
                f"    {con} = 0x{0x20 if fast else 0x21:02X}; /* SSPEN, host, Fosc/{4 if fast else 16} = "
                f"{self.fosc // (4 if fast else 16) // 1000} kHz */",
            ]
            wait, buf_w, buf_r = f"!{stat}bits.BF", buf, buf
        if "ss" in sigs:
            self.warnings.append(f"spi{n}.ss: drive the slave select as a GPIO in host mode")
        self.files[f"{path}.h"] = _banner(f"{path}.h", f"SPI{n} host", self.part) + textwrap.dedent(f"""\
            #ifndef SPI{n}_H
            #define SPI{n}_H

            #include <stdint.h>

            void SPI{n}_Initialize(void);
            uint8_t SPI{n}_Exchange8bit(uint8_t data);

            #endif
        """)
        self.files[f"{path}.c"] = _banner(f"{path}.c", f"SPI{n} host", self.part) + (
            f'#include <xc.h>\n#include "spi{n}.h"\n\n'
            f"void SPI{n}_Initialize(void)\n{{\n" + "\n".join(lines) + "\n}\n\n"
            f"uint8_t SPI{n}_Exchange8bit(uint8_t data)\n{{\n    {buf_w} = data;\n    while ({wait}) {{\n    }}\n    return {buf_r};\n}}\n"
        )
        self.modules.append((f"SPI{n}_Initialize", f"../spi/spi{n}.h"))

    def i2c(self, n: int) -> None:
        path = f"mcc_generated_files/i2c/i2c{n}"
        if self.has(f"I2C{n}CON0"):                            # PIC18 K42 / Q-series I2C
            lines = [
                f"    I2C{n}CON0 = 0x04; /* host, 7-bit address */",
                f"    I2C{n}CON1 = 0x80; /* ACKCNT: NACK after the last byte */",
                f"    I2C{n}CON2 = 0x00;",
                f"    I2C{n}CLK = 0x03;  /* MFINTOSC 500 kHz: SCL = 100 kHz */",
                f"    I2C{n}CON0bits.EN = 1;",
            ]
            self.warnings.append(f"i2c{n}: I2C{n}CLK = MFINTOSC (500 kHz -> 100 kHz SCL); check the clock-source "
                                 "table of your part")
        else:
            con = self.first(f"SSP{n}CON1", "SSPCON1" if n == 1 else "", "SSPCON" if n == 1 else "")
            con2 = self.first(f"SSP{n}CON2", "SSPCON2" if n == 1 else "")
            stat = self.first(f"SSP{n}STAT", "SSPSTAT" if n == 1 else "")
            add = self.first(f"SSP{n}ADD", "SSPADD" if n == 1 else "")
            if not con or not stat or not add:
                self.warnings.append(f"i2c{n}: no MSSP{n} registers; pins set, I2C not initialised")
                return
            if not con2:
                self.warnings.append(f"i2c{n}: this SSP has no I2C host mode; pins set, I2C not initialised")
                return
            brg = max(round(self.fosc / (4 * I2C_HZ)) - 1, 3)
            lines = [
                f"    {con} = 0x00;",
                f"    {stat} = 0x80; /* SMP = 1: slew-rate control off (100 kHz) */",
                f"    {add} = {brg}; /* {self.fosc / (4 * (brg + 1)) / 1000:.0f} kHz: Fosc / (4 * (ADD + 1)) */",
                f"    {con} = 0x28; /* SSPEN, I2C host */",
            ]
        self.files[f"{path}.h"] = _banner(f"{path}.h", f"I2C{n} host", self.part) + textwrap.dedent(f"""\
            #ifndef I2C{n}_H
            #define I2C{n}_H

            void I2C{n}_Initialize(void);

            #endif
        """)
        self.files[f"{path}.c"] = _banner(f"{path}.c", f"I2C{n} host", self.part) + (
            f'#include <xc.h>\n#include "i2c{n}.h"\n\nvoid I2C{n}_Initialize(void)\n{{\n' + "\n".join(lines) + "\n}\n"
        )
        self.modules.append((f"I2C{n}_Initialize", f"../i2c/i2c{n}.h"))

    def peripherals(self) -> None:
        groups: dict[str, dict[str, object]] = defaultdict(dict)
        for a in self.a:
            groups[a.peripheral][a.signal.removesuffix("_in")] = a
        for periph in sorted(groups):
            sigs = groups[periph]
            m = re.fullmatch(r"(uart|spi|i2c)(\d+)", periph)
            if m and m[1] == "uart":
                self.uart(int(m[2]), sigs)
            elif m and m[1] == "spi":
                self.spi(int(m[2]), sigs)
            elif m and m[1] == "i2c":
                self.i2c(int(m[2]))
            elif not periph.startswith("gpio"):
                self.warnings.append(f"{periph}: pins set (direction, analog, PPS); peripheral init not generated")

    def system(self) -> None:
        includes = "".join(f'#include "{h}"\n' for _, h in self.modules)
        calls = "".join(f"    {f}();\n" for f, _ in self.modules)
        self.files["mcc_generated_files/system/system.h"] = _banner("mcc_generated_files/system/system.h", "system", self.part) + textwrap.dedent("""\
            #ifndef SYSTEM_H
            #define SYSTEM_H

            #include <xc.h>
            #include "clock.h"
            #include "pins.h"

            void SYSTEM_Initialize(void);

            #endif
        """)
        self.files["mcc_generated_files/system/system.c"] = (
            _banner("mcc_generated_files/system/system.c", "system", self.part)
            + '#include "system.h"\n' + includes
            + "\nvoid SYSTEM_Initialize(void)\n{\n    CLOCK_Initialize();\n    PINS_Initialize();\n" + calls + "}\n"
        )

    def generate(self) -> None:
        # The newer I2C module drives its pins as open-drain outputs; MSSP wants them as inputs.
        for a in self.a:
            if a.peripheral.startswith("i2c") and self.has(f"I2C{a.peripheral[3:]}CON0"):
                self.force_out.add(a.pin_name)
                self.force_od.add(a.pin_name)
        self.config_bits()
        self.pins()
        self.peripherals()
        self.system()
