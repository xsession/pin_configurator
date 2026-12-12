# SPDX-License-Identifier: Apache-2.0
"""Bare-metal avr-gcc output for Microchip / Atmel AVR parts (:mod:`src.microchip_avr`).

``pin_config.c`` writes the registers directly (avr-libc / device-pack names):

- clock: the factory oscillator without its prescaler (CLKPR, CLKPSR or CLKCTRL). ``F_CPU`` in ``pin_config.h`` is
  the resulting frequency; ``target_options["baremetal"]["f_cpu"]`` overrides it, for a crystal or other fuses;
- routes (PORTMUX, REMAP, SPIPS), directions, pull-ups, analog inputs without their digital buffer, JTAG off when one
  of its pins is used for something else;
- USART 8N1 at the highest usual rate the clock makes within 1 % (or ``target_options["baremetal"]["uart_baud"]``),
  SPI host, TWI host at 100 kHz, ADC single conversions, 8-bit PWM on the timer outputs, with the small access
  functions to use them.

Two register models: the classic parts (ATmega, classic and reduced-core tinyAVR: DDRx/PORTx/UCSRnA...), whose register
and bit names come from the part's data, and AVRxt (tinyAVR 0/1/2-series, megaAVR 0-series: PORTA.DIRSET...).
"""

from __future__ import annotations

import re
import textwrap
from collections import defaultdict
from typing import Optional

from .microchip_avr import device, reset_pin

UART_BAUDS = (115200, 57600, 38400, 19200, 9600, 4800)
I2C_HZ = 100_000
SPI_HZ = 1_000_000


def _lowest(mask: int) -> int:
    return (mask & -mask).bit_length() - 1


class _Base:
    def __init__(self, assignments: list, board: str, part: str, names: dict, f_cpu: int, uart_baud: int = 0):
        self.a = assignments
        self.part = part
        self.board = board
        self.data = device(part)
        self.names = names
        self.uart_baud = uart_baud
        self.warnings: list[str] = []
        self.header: list[str] = []
        self.functions: list[str] = []
        self.setup: list[tuple[str, list[str]]] = []
        self.custom_clock = bool(f_cpu)
        self.f_cpu = f_cpu or self.factory_clock()
        self.by_periph: dict[str, dict[str, object]] = defaultdict(dict)
        for a in assignments:
            if a.signal in self.by_periph[a.peripheral]:
                self.warnings.append(f"{a.peripheral}.{a.signal} is assigned twice; {a.pin_name} is only set up as a pin")
            else:
                self.by_periph[a.peripheral][a.signal] = a
        reset = reset_pin(part)
        for a in assignments:
            if a.pin_name == reset:
                what = "UPDI or RESET" if self.data["arch"] == "xt" else "RESET"
                fuse = "SYSCFG0.RSTPINCFG" if self.data["arch"] == "xt" else "RSTDISBL"
                self.warnings.append(f"{reset} is the {what} pin: it is a normal pin only with the {fuse} fuse changed, "
                                     "and the part then needs high-voltage programming")

    # ── shared helpers ───────────────────────────────────────────────
    def section(self, title: str, lines: list[str]) -> None:
        if lines:
            self.setup.append((title, lines))

    def declare(self, prototype: str, body: str) -> None:
        self.header.append(prototype + ";")
        self.functions.append(prototype + "\n{\n" + textwrap.indent(textwrap.dedent(body).strip("\n"), "    ") + "\n}")

    def ports(self, want) -> dict[str, int]:
        masks: dict[str, int] = {}
        for a in self.a:
            m = re.match(r"P([A-L])(\d)$", a.pin_name)
            if m and want(a):
                masks[m[1]] = masks.get(m[1], 0) | 1 << int(m[2])
        return dict(sorted(masks.items()))

    @staticmethod
    def is_gpio(a) -> bool:
        return a.peripheral.startswith("gpio")

    def is_output(self, a) -> bool:
        if self.is_gpio(a):
            return a.direction != "in" and not (a.input_enable and a.direction != "out")
        periph = re.sub(r"\d+$", "", a.peripheral)
        return (periph, a.signal) in {
            ("uart", "tx"), ("uart", "rts"), ("uart", "xdir"), ("linuart", "tx"), ("can", "tx"), ("spi", "mosi"),
            ("spi", "sck"), ("spi", "ss"), ("usi", "do"), ("usi", "usck"), ("psc", "pscout")} or (
                periph in ("tc", "tca", "tcb", "tcd") and a.signal.startswith(("oc", "wo")))

    def is_analog(self, a) -> bool:
        return a.direction == "analog" or re.match(r"(adc|ac|dac)\d*$", a.peripheral) is not None

    @staticmethod
    def channel_list(name: str, signals: dict, channels: list[int]) -> str:
        return f"/* {name} channels: " + ", ".join("%d = %s" % (c, signals["ain%d" % c].pin_name) for c in channels) + " */"

    def uart_rate(self, baud: int) -> tuple[int, float]:
        """(divisor register value, real rate)"""
        divisor = max(round(self.f_cpu / 8 / baud) - 1, 0)
        return divisor, self.f_cpu / 8 / (divisor + 1)

    def baud(self) -> int:
        if self.uart_baud:
            return self.uart_baud
        return next((b for b in UART_BAUDS if abs(self.uart_rate(b)[1] / b - 1) <= 0.01), UART_BAUDS[-1])

    def gpio_macros(self) -> list[str]:
        raise NotImplementedError

    def not_generated(self) -> None:
        notes = {
            "int": "external interrupt: the pin is an input; write the ISR, then set the edge (ISCn) and enable bit",
            "pcint": "pin-change interrupt: the pin is an input; write the ISR, then set PCMSKn and PCICR/GIMSK",
            "usi": "USI: the pins are set, the transfer code is not generated",
            "can": "CAN: the controller setup is not generated",
            "psc": "PSC: the power-stage controller setup is not generated",
            "lcd": "LCD: the controller setup is not generated",
            "ac": "analog comparator: the pins are analog inputs; the comparator setup is not generated",
            "dac": "DAC setup is not generated",
            "ccl": "CCL: routes are set, the look-up tables are not generated",
            "evsys": "event system channels are not generated",
            "tcd": "TCD0 waveform setup is not generated",
            "clock": "clock pins follow the fuses (or CLKCTRL); nothing is written for them",
            "linuart": "LIN/UART controller setup is not generated",
            "tocpm": "TOCC outputs: the timer and output-mux (TOCPMSA) setup is not generated",
            "jtag": "JTAG pins belong to the debugger while the JTAGEN fuse is programmed",
        }
        for periph in sorted({re.sub(r"\d+$", "", p) for p in self.by_periph}):
            if periph in notes:
                self.warnings.append(notes[periph])

    def run(self) -> None:
        self.clock()
        self.routes()
        self.pins()
        for periph in sorted(self.by_periph):
            kind, number = re.match(r"(i2c|[a-z]+)(\d*)$", periph).groups()
            generate = {"uart": self.uart, "spi": self.spi, "i2c": self.i2c, "tc": self.pwm, "tca": self.pwm,
                        "tcb": self.pwm}.get(kind)
            if generate:
                generate(int(number or 0), self.by_periph[periph])
        self.adc()
        self.not_generated()


class Classic(_Base):
    """ATmega, classic tinyAVR and the reduced core: names looked up in the part's register data."""

    def __init__(self, *args):
        self.regs = device(args[2])["regs"]
        super().__init__(*args)

    def factory_clock(self) -> int:
        if re.match(r"ATmega\d+U[24]", self.part):
            return 16_000_000       # external crystal (USB needs it)
        if self.part.startswith("ATtiny13"):
            return 9_600_000
        if re.match(r"AT90CAN|ATmegaS?(8|16|32|64|128|8535)A?$", self.part):
            return 1_000_000 if "CLKPR" not in self.regs else 8_000_000
        return 8_000_000

    def reg(self, *names: str) -> Optional[str]:
        return next((n for n in names if n in self.regs), None)

    def field(self, reg: Optional[str], *names: str) -> Optional[int]:
        fields = self.regs.get(reg or "", {})
        return next((fields[n] for n in names if n in fields), None)

    def clock(self) -> None:
        mhz = f"{self.f_cpu / 1e6:g} MHz"
        if "CLKPSR" in self.regs:
            lines = ["CCP = 0xD8;                 /* unlock the clock registers */", "CLKPSR = 0;                 /* prescaler 1 */"]
        elif "CLKPR" in self.regs:
            if self.field("CLKPR", "CLKPCE"):
                lines = ["CLKPR = 1 << CLKPCE;        /* unlock the prescaler */", "CLKPR = 0;                  /* prescaler 1 */"]
            else:
                lines = ["CCP = 0xD8;                 /* unlock the prescaler */", "CLKPR = 0;                  /* prescaler 1 */"]
        else:
            lines = []
            if not self.custom_clock:
                self.warnings.append(f"F_CPU is {mhz}, the factory setting (internal RC oscillator): set f_cpu and the "
                                     "CKSEL fuses together for another clock")
        if lines:
            self.section(f"Clock: {mhz}" + ("" if self.custom_clock else " (factory fuses)"), lines)
        if re.match(r"ATmega\d+U[24]", self.part) and not self.custom_clock:
            self.warnings.append("F_CPU assumes a 16 MHz crystal (the factory fuses select one)")
        if re.match(r"ATmegaS?(64|128)A?$", self.part):
            self.warnings.append(f"a new {self.part} has the M103C fuse programmed (ATmega103 mode): clear it, or the "
                                 "stack pointer and several peripherals do not work")

    def routes(self) -> None:
        lines = []
        wanted: dict[str, set[int]] = defaultdict(set)
        for a in self.a:
            if a.function_id >= 0 and not self.is_gpio(a) and not (a.signal == "xck" and "REMAP" in self.regs):
                wanted[a.peripheral].add(a.function_id)
        for periph, alternatives in sorted(wanted.items()):
            if len(alternatives) > 1:
                self.warnings.append(f"{periph}: its pins mix the default and the alternative location; only one can be active")
            alt = max(alternatives)
            if not alt:
                continue
            if periph == "uart0" and self.field("REMAP", "U0MAP"):
                lines.append("REMAP |= 1 << U0MAP;        /* USART0 at its alternative pins */")
            elif periph == "spi0" and self.field("REMAP", "SPIMAP"):
                lines.append("REMAP |= 1 << SPIMAP;       /* SPI at its alternative pins */")
            elif periph == "spi0" and self.field("MCUCR", "SPIPS"):
                lines.append("MCUCR |= 1 << SPIPS;        /* SPI at its alternative pins */")
            elif periph == "tc0" and self.part == "ATtiny104":
                self.warnings.append("the alternative Timer0 pins need the REMAP register; check the datasheet, nothing is written")
            else:
                self.warnings.append(f"{periph}: the alternative location has no known route register")
        jtag = {pad for pad, signals in self.data["pads"].items() if any(s.startswith("JTAG.") for s in signals)}
        used = [a.pin_name for a in self.a if a.pin_name in jtag and a.peripheral != "jtag"]
        if used:
            reg = next((r for r in ("MCUCR", "MCUCSR") if self.field(r, "JTD")), None)
            if reg:
                lines += [f"{reg} |= 1 << JTD;           /* JTAG off: it owns {', '.join(sorted(used))} after reset */",
                          f"{reg} |= 1 << JTD;           /* (written twice within four cycles) */"]
        self.section("Routes", lines)

    def has_pue(self, port: str) -> bool:
        return f"PUE{port}" in self.regs

    def pins(self) -> None:
        lines = []
        outputs = self.ports(self.is_output)
        inputs = self.ports(lambda a: not self.is_output(a) and not self.is_analog(a))
        pulls = self.ports(lambda a: a.bias_pull_up and not self.is_output(a))
        for a in self.a:
            if a.bias_pull_down:
                self.warnings.append(f"{a.pin_name}: AVR pins have no pull-down; fit a resistor")
            if a.drive_open_drain and a.peripheral[:3] != "i2c":
                self.warnings.append(f"{a.pin_name}: no open-drain mode; switch DDRx instead of PORTx to emulate it")
        for port, mask in inputs.items():
            lines.append(f"DDR{port} &= (uint8_t)~0x{mask:02X};")
        for port, mask in pulls.items():
            lines.append(f"{'PUE' if self.has_pue(port) else 'PORT'}{port} |= 0x{mask:02X};              /* pull-ups */")
        for port, mask in outputs.items():
            lines.append(f"DDR{port} |= 0x{mask:02X};")
        digital: dict[str, list[str]] = defaultdict(list)
        for a in self.a:
            if a.peripheral == "adc" and a.signal.startswith("ain"):
                bit = f"ADC{a.signal[3:]}D"
                reg = next((r for r, fields in self.regs.items() if r.startswith("DIDR") and bit in fields), None)
                if reg:
                    digital[reg].append(f"0x{self.regs[reg][bit]:02X}")
        for reg, bits in sorted(digital.items()):
            lines.append(f"{reg} |= {' | '.join(bits)};              /* analog inputs: digital buffer off */")
        self.section("Pins", lines)

    def gpio_macros(self) -> list[str]:
        lines = []
        for a in self.a:
            if not self.is_gpio(a):
                continue
            port, bit, name = a.pin_name[1], a.pin_name[2], self.names[id(a)]
            lines += [f"/* {a.display_name}: {a.pin_name} */",
                      f"#define {name}_HIGH()    (PORT{port} |= (uint8_t)(1 << {bit}))",
                      f"#define {name}_LOW()     (PORT{port} &= (uint8_t)~(1 << {bit}))",
                      f"#define {name}_TOGGLE()  (PORT{port} ^= (uint8_t)(1 << {bit}))",
                      f"#define {name}_READ()    ((PIN{port} >> {bit}) & 1)"]
        return lines

    def name(self, template: str, n: int) -> str:
        """A register or bit name as the part's header spells it: UCSR{}A -> UCSR0A, or UCSRA where that is the name."""
        defs = self.data.get("defs", [])
        names = (template.format(n), template.format(""))
        if known := next((x for x in names if x in defs), None):
            return known
        for fields in self.regs.values():       # iotn40.h has no SPI bit names: use the number
            for x in names:
                if x in fields:
                    return str(_lowest(fields[x]))
                if x[-1].isdigit() and x[:-1] in fields:
                    return str(_lowest(fields[x[:-1]]) + int(x[-1]))
        return names[0]

    def uart(self, n: int, signals: dict) -> None:
        def r(template: str) -> str:
            return self.name(template, n)

        if not self.reg(f"UCSR{n}A", "UCSRA" if n == 0 else ""):
            self.warnings.append(f"uart{n}: no USART registers known for {self.part}")
            return
        enable = " | ".join([f"(1 << {r(bit)})" for bit, sig in (("RXEN{}", "rx"), ("TXEN{}", "tx")) if sig in signals]) or "0"
        ursel = "(1 << URSEL) | " if "URSEL" in self.data["defs"] else ""
        baud = self.baud()
        divisor, actual = self.uart_rate(baud)
        self.section(f"USART{n}: {baud} baud 8N1", [
            f"{r('UCSR{}A')} = 1 << {r('U2X{}')};", f"{r('UBRR{}H')} = {divisor >> 8};", f"{r('UBRR{}L')} = {divisor & 0xFF};",
            f"{r('UCSR{}C')} = {ursel}(1 << {r('UCSZ{}1')}) | (1 << {r('UCSZ{}0')});", f"{r('UCSR{}B')} = {enable};"])
        self._uart_error(f"uart{n}", baud, actual)
        if "tx" in signals:
            self.declare(f"void uart{n}_write(uint8_t byte)", f"""
                while (!({r('UCSR{}A')} & (1 << {r('UDRE{}')}))) {{ }}
                {r('UDR{}')} = byte;""")
        if "rx" in signals:
            self.declare(f"uint8_t uart{n}_read(void)", f"""
                while (!({r('UCSR{}A')} & (1 << {r('RXC{}')}))) {{ }}
                return {r('UDR{}')};""")

    def _uart_error(self, name: str, baud: int, actual: float) -> None:
        error = (actual / baud - 1) * 100
        if abs(error) > 2.5:
            self.warnings.append(f"{name}: {baud} baud is off by {error:+.1f} % at {self.f_cpu / 1e6:g} MHz; use a lower rate or another clock")

    def spi(self, n: int, signals: dict) -> None:
        def r(template: str) -> str:
            return self.name(template, n)

        if not self.reg(f"SPCR{n}", "SPCR" if n == 0 else ""):
            self.warnings.append(f"spi{n}: no SPI registers known for {self.part}")
            return
        divider, bits = next(((d, b) for d, b in ((2, (1, 0)), (4, (0, 0)), (8, (1, 1)), (16, (0, 1)), (32, (1, 2)), (64, (0, 2)), (128, (0, 3)))
                              if self.f_cpu / d <= SPI_HZ), (128, (0, 3)))
        double, rate = bits
        control = [f"(1 << {r('SPE{}')})", f"(1 << {r('MSTR{}')})"] + [
            f"(1 << {r('SPR{}%d' % i)})" for i in (1, 0) if rate >> i & 1]
        lines = [f"{r('SPSR{}')} = {'1 << ' + r('SPI2X{}') if double else '0'};", f"{r('SPCR{}')} = {' | '.join(control)};"]
        if "ss" not in signals:
            self.warnings.append(f"spi{n}: keep the SS pin an output or high (assign it): a low SS input ends the host mode")
        else:
            a = signals["ss"]
            lines.insert(0, f"PORT{a.pin_name[1]} |= 1 << {a.pin_name[2]};           /* SS high */")
        self.section(f"SPI{n} host: {self.f_cpu / divider / 1e6:g} MHz, mode 0, MSB first", lines)
        self.declare(f"uint8_t spi{n}_transfer(uint8_t byte)", f"""
            {r('SPDR{}')} = byte;
            while (!({r('SPSR{}')} & (1 << {r('SPIF{}')}))) {{ }}
            return {r('SPDR{}')};""")

    def i2c(self, n: int, signals: dict) -> None:
        s = next((x for x in (str(n), "") if f"TWBR{x}" in self.regs), None)
        if s is None:
            self.warnings.append(f"i2c{n}: {self.part} has a TWI client only; its setup is not generated")
            return
        if set(signals) & {"scl", "sda"} != {"scl", "sda"}:
            self.warnings.append(f"i2c{n}: assign both SCL and SDA")
        divisor = max(round((self.f_cpu / I2C_HZ - 16) / 2), 0)
        if divisor < 10:
            self.warnings.append(f"i2c{n}: F_CPU is too low for 100 kHz; the bus runs at {self.f_cpu / (16 + 2 * divisor) / 1000:.0f} kHz")
        self.section(f"TWI{s} host: {self.f_cpu / (16 + 2 * divisor) / 1000:.0f} kHz (external pull-ups needed)",
                     [f"TWSR{s} = 0;", f"TWBR{s} = {min(divisor, 255)};", f"TWCR{s} = 1 << TWEN;"])
        self.declare(f"uint8_t i2c{n}_start(uint8_t address_rw)", f"""
            TWCR{s} = (1 << TWINT) | (1 << TWSTA) | (1 << TWEN);
            while (!(TWCR{s} & (1 << TWINT))) {{ }}
            TWDR{s} = address_rw;
            TWCR{s} = (1 << TWINT) | (1 << TWEN);
            while (!(TWCR{s} & (1 << TWINT))) {{ }}
            return (TWSR{s} & 0xF8) == 0x18 || (TWSR{s} & 0xF8) == 0x40;   /* acknowledged */""")
        self.declare(f"uint8_t i2c{n}_write(uint8_t byte)", f"""
            TWDR{s} = byte;
            TWCR{s} = (1 << TWINT) | (1 << TWEN);
            while (!(TWCR{s} & (1 << TWINT))) {{ }}
            return (TWSR{s} & 0xF8) == 0x28;""")
        self.declare(f"uint8_t i2c{n}_read(uint8_t ack)", f"""
            TWCR{s} = (1 << TWINT) | (1 << TWEN) | (ack ? (1 << TWEA) : 0);
            while (!(TWCR{s} & (1 << TWINT))) {{ }}
            return TWDR{s};""")
        self.declare(f"void i2c{n}_stop(void)", f"TWCR{s} = (1 << TWINT) | (1 << TWSTO) | (1 << TWEN);")

    def pwm(self, n: int, signals: dict) -> None:
        outputs = sorted(s for s in signals if re.fullmatch(r"oc[a-d]", s))
        if not outputs:
            if signals:
                self.warnings.append(f"tc{n}: {', '.join(sorted(signals))} is set up as a pin only")
            return
        if any(s.endswith("_n") for s in signals):
            self.warnings.append(f"tc{n}: the complementary outputs need a dead-time setup; not generated")
        a_reg, b_reg = self.reg(f"TCCR{n}A"), self.reg(f"TCCR{n}B")
        lines, setters, title = [], [], ""
        if a_reg and not b_reg and self.field(a_reg, f"WGM{n}0") and self.field(a_reg, f"CS{n}"):
            # ATmega169/329/649, AT90CAN: mode and clock share TCCRnA
            clock = f"(1 << CS{n}2)" if self._timer2(n) else f"(1 << CS{n}1) | (1 << CS{n}0)"
            lines = [f"OCR{n}A = 0;", f"{a_reg} = (1 << WGM{n}1) | (1 << WGM{n}0) | (1 << COM{n}A1) | {clock};"]
            setters = [("oca", f"OCR{n}A")]
            title = f"Timer{n}: fast PWM, {self.f_cpu / 64 / 256:.0f} Hz"
        elif a_reg and b_reg and self.field(a_reg, f"WGM{n}", f"WGM{n}0", f"WGM{n}1") and f"TC{n}H" not in self.regs and self.field(b_reg, f"CS{n}"):
            com = []
            for s in outputs:
                letter = s[2].upper()
                if self.field(a_reg, f"COM{n}{letter}") is None or self.reg(f"OCR{n}{letter}", f"OCR{n}{letter}L") is None:
                    self.warnings.append(f"tc{n}.{s}: no compare output found in the register data")
                    continue
                com.append(f"(1 << COM{n}{letter}1)")
                setters.append((s, f"OCR{n}{letter}"))
            wide = self.field(b_reg, f"WGM{n}", f"WGM{n}2", f"WGM{n}3") or 0
            sixteen = bin(wide).count("1") > 1 or bool(self.reg(f"ICR{n}"))
            modes = "(1 << WGM{0}0)".format(n) if sixteen else "(1 << WGM{0}1) | (1 << WGM{0}0)".format(n)
            clock = f"(1 << CS{n}2)" if self._timer2(n) else f"(1 << CS{n}1) | (1 << CS{n}0)"
            if sixteen:
                clock = f"(1 << WGM{n}2) | {clock}"
            lines = [f"OCR{n}{s[2].upper()} = 0;" for s, _ in setters]
            lines += [f"{a_reg} = {' | '.join(com + [modes])};", f"{b_reg} = {clock};"]
            title = f"Timer{n}: 8-bit fast PWM, {self.f_cpu / 64 / 256:.0f} Hz"
        elif self.reg(f"TCCR{n}") and self.field(f"TCCR{n}", f"WGM{n}0", f"WGM{n}", f"WGM{n}1"):       # ATmega8/16/32/64/128
            clock = f"(1 << CS{n}2)" if self._timer2(n) else f"(1 << CS{n}1) | (1 << CS{n}0)"
            lines = [f"OCR{n} = 0;", f"TCCR{n} = (1 << WGM{n}1) | (1 << WGM{n}0) | (1 << COM{n}1) | {clock};"]
            setters = [(outputs[0], f"OCR{n}")]
            title = f"Timer{n}: fast PWM, {self.f_cpu / 64 / 256:.0f} Hz"
        elif self.field("TCCR1", "PWM1A") and n == 1:                 # ATtiny25/45/85 Timer1
            lines = ["OCR1C = 255;"]
            if "oca" in outputs:
                setters.append(("oca", "OCR1A"))
            if "ocb" in outputs:
                setters.append(("ocb", "OCR1B"))
                lines.append("GTCCR = (1 << PWM1B) | (1 << COM1B1);")
            lines.append("TCCR1 = " + ("(1 << PWM1A) | (1 << COM1A1) | " if "oca" in outputs else "")
                         + "(1 << CS12) | (1 << CS11) | (1 << CS10);")
            lines = [f"{reg} = 0;" for _, reg in setters] + lines
            title = f"Timer1: 8-bit PWM, {self.f_cpu / 64 / 256:.0f} Hz"
        elif f"TC{n}H" in self.regs:                                  # ATtiny261/461/861 Timer1, ATmega16U4/32U4 Timer4
            lines = [f"TC{n}H = 0;", f"OCR{n}C = 255;"]
            for s in outputs:
                letter = s[2].upper()
                reg = f"TCCR{n}C" if letter == "D" else f"TCCR{n}A"
                lines += [f"OCR{n}{letter} = 0;", f"{reg} |= (1 << COM{n}{letter}1) | (1 << PWM{n}{letter});"]
                setters.append((s, f"OCR{n}{letter}"))
            lines.append(f"TCCR{n}B = (1 << CS{n}2) | (1 << CS{n}1) | (1 << CS{n}0);")
            title = f"Timer{n}: 8-bit PWM, {self.f_cpu / 64 / 256:.0f} Hz"
        if not lines:
            self.warnings.append(f"tc{n}: no PWM setup known for this timer of {self.part}")
            return
        self.section(title, lines)
        for s, reg in setters:
            self.declare(f"void pwm_tc{n}{s[2]}_set(uint8_t duty)", f"{reg} = duty;")

    def _timer2(self, n: int) -> bool:
        """The asynchronous timer has clk/64 at CS = 4 (Timer2, Timer0 on the ATmega64/128)."""
        if re.match(r"ATmegaS?(64|128)A?$", self.part):
            return n == 0
        return n == 2 and "TOCPMSA0" not in self.regs and not re.match(r"ATtiny(441|841)", self.part)

    def adc(self) -> None:
        signals = self.by_periph.get("adc", {})
        channels = sorted(int(s[3:]) for s in signals if s.startswith("ain"))
        if not channels:
            return
        mux = self.reg("ADMUX", "ADMUXA")
        if mux is None or "ADCSRA" not in self.regs:
            self.warnings.append("adc: no ADC registers known for this part")
            return
        prescaler = next((p for p in range(1, 8) if self.f_cpu / 2 ** p <= 200_000), 7)
        bits = " | ".join(f"(1 << ADPS{i})" for i in (2, 1, 0) if prescaler >> i & 1)
        external = "aref" in signals
        lines = [f"ADCSRA = (1 << ADEN) | {bits};"]
        high_channels = max(channels) > 7 and self.field("ADCSRB", "MUX5") is not None
        setup = []
        if mux == "ADMUXA":
            reference = "0x80" if external else "0"
            lines.append(f"ADMUXB = {reference};                  /* reference: {'AREF pin' if external else 'Vcc'} */")
            setup = ["ADMUXA = channel;"]
        else:
            refs = self.field(mux, "REFS")
            avcc = not self.part.startswith("ATtiny") or re.match(r"ATtiny[48]8$", self.part)
            if external:
                value = "0" if avcc else ("1 << REFS0" if refs else "0")
            elif re.match(r"ATtiny(87|167)$", self.part):
                value = "0"
            else:
                value = "1 << REFS0" if avcc else "0"
            if refs is None and self.field(mux, "REFS0") is None:
                value = "0"
            if high_channels:
                if self.part.startswith("ATmega"):      # channels 8 and up are MUX5 + channel - 8
                    setup = [f"ADMUX = (uint8_t)({value}) | (channel & 0x07);", "if (channel & 0x08) {",
                             "    ADCSRB |= 1 << MUX5;", "} else {", "    ADCSRB &= (uint8_t)~(1 << MUX5);", "}"]
                else:
                    setup = [f"ADMUX = (uint8_t)({value}) | channel;" if value != "0" else "ADMUX = channel;"]
            else:
                setup = [f"ADMUX = (uint8_t)({value}) | channel;" if value != "0" else "ADMUX = channel;"]
        self.section(f"ADC: {self.f_cpu / 2 ** prescaler / 1000:.0f} kHz clock, reference {'AREF' if external else 'Vcc'}", lines)
        if self.part in ("ATtiny5", "ATtiny10"):        # 8-bit converter
            result = ["return ADCL;"]
        elif "ADC" in self.data["defs"]:
            result = ["return ADC;"]
        else:
            result = ["result = ADCL;                  /* low byte first */", "return result | (uint16_t)ADCH << 8;"]
            setup.insert(0, "uint16_t result;")
        self.header.append(self.channel_list("ADC", signals, channels))
        self.declare("uint16_t adc_read(uint8_t channel)",
                     "\n".join(setup + ["ADCSRA |= 1 << ADSC;", "while (ADCSRA & (1 << ADSC)) { }"] + result))


class Xt(_Base):
    """AVRxt: tinyAVR 0/1/2-series and megaAVR 0-series."""

    def factory_clock(self) -> int:
        return 20_000_000

    def uart_rate(self, baud: int) -> tuple[int, float]:
        value = max(round(self.f_cpu * 4 / baud), 64)
        return value, self.f_cpu * 4 / value

    @property
    def two_series(self) -> bool:
        return re.match(r"ATtiny\d+2[4567]$", self.part) is not None

    def clock(self) -> None:
        self.section(f"Clock: {self.f_cpu / 1e6:g} MHz" + ("" if self.custom_clock else " (factory fuses: 20 MHz oscillator)"),
                     ["_PROTECTED_WRITE(CLKCTRL.MCLKCTRLB, 0);     /* prescaler off */"])

    def routes(self) -> None:
        portmux = self.data["portmux"]
        registers: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
        wanted: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
        for a in self.a:
            if a.function_id < 0 or self.is_gpio(a) or a.peripheral in ("clock",):
                continue
            instance = {"uart": "USART", "i2c": "TWI"}.get(re.sub(r"\d+$", "", a.peripheral),
                                                          re.sub(r"\d+$", "", a.peripheral).upper())
            instance += re.search(r"\d*$", a.peripheral)[0]
            field = instance
            if instance == "TCA0" and "TCA0" not in portmux:
                field = f"TCA0{a.signal[2:]}"
            elif instance == "CCL":
                field = a.signal[:4].upper()
                if not a.signal.startswith("lut") or "out" not in a.signal:
                    continue
            elif instance == "EVSYS":
                if not a.signal.startswith("evout"):
                    continue
                index = int(a.signal[5:])
                field = f"EVOUT{'ABCDEF'[index]}" if "EVOUTA" in portmux else f"EVOUT{index}"
            wanted[field][a.peripheral].add(a.function_id)
        for field, users in sorted(wanted.items()):
            alternatives = set().union(*users.values())
            name = next(iter(users))
            if len(alternatives) > 1:
                self.warnings.append(f"{name}: its pins are from different locations; PORTMUX selects only one (here: {max(alternatives)})")
            alt = max(alternatives)
            if field not in portmux:
                if alt:
                    self.warnings.append(f"{name}: no PORTMUX field for {field}")
                continue
            register, mask, _ = portmux[field]
            if field.startswith("EVOUT") and register == "CTRLA":      # 0/1-series: the bit enables the output
                alt = 1
            if alt:
                registers[register].append((mask, alt << _lowest(mask), f"{field}: alternative {alt}"))
        lines = []
        for register, fields in sorted(registers.items()):
            mask = sum(f[0] for f in fields)
            value = sum(f[1] for f in fields)
            lines.append(f"PORTMUX.{register} = (PORTMUX.{register} & (uint8_t)~0x{mask:02X}) | 0x{value:02X};   /* {', '.join(f[2] for f in fields)} */")
        self.section("Routes", lines)

    def pins(self) -> None:
        lines = []
        for port, mask in self.ports(lambda a: a.peripheral == "spi0" and a.signal == "ss").items():
            lines.append(f"PORT{port}.OUTSET = 0x{mask:02X};          /* SS high */")
        for port, mask in self.ports(lambda a: a.peripheral[:4] == "uart" and a.signal == "tx").items():
            lines.append(f"PORT{port}.OUTSET = 0x{mask:02X};          /* TXD idles high */")
        for port, mask in self.ports(self.is_output).items():
            lines.append(f"PORT{port}.DIRSET = 0x{mask:02X};")
        for port, mask in self.ports(lambda a: not self.is_output(a) and not self.is_analog(a)).items():
            lines.append(f"PORT{port}.DIRCLR = 0x{mask:02X};")
        for a in self.a:
            m = re.match(r"P([A-F])(\d)$", a.pin_name)
            if not m:
                continue
            if a.bias_pull_down:
                self.warnings.append(f"{a.pin_name}: AVR pins have no pull-down; fit a resistor")
            if a.drive_open_drain and a.peripheral[:3] != "i2c":
                self.warnings.append(f"{a.pin_name}: no open-drain mode; switch DIR instead of OUT to emulate it")
            if self.is_analog(a):
                lines.append(f"PORT{m[1]}.PIN{m[2]}CTRL = PORT_ISC_INPUT_DISABLE_gc;   /* analog: digital buffer off */")
            elif a.bias_pull_up and not self.is_output(a):
                lines.append(f"PORT{m[1]}.PIN{m[2]}CTRL = PORT_PULLUPEN_bm;")
        self.section("Pins", lines)

    def gpio_macros(self) -> list[str]:
        lines = []
        for a in self.a:
            if not self.is_gpio(a):
                continue
            port, bit, name = a.pin_name[1], a.pin_name[2], self.names[id(a)]
            lines += [f"/* {a.display_name}: {a.pin_name} */",
                      f"#define {name}_HIGH()    (VPORT{port}.OUT |= (1 << {bit}))",
                      f"#define {name}_LOW()     (VPORT{port}.OUT &= (uint8_t)~(1 << {bit}))",
                      f"#define {name}_TOGGLE()  (PORT{port}.OUTTGL = (1 << {bit}))",
                      f"#define {name}_READ()    ((VPORT{port}.IN >> {bit}) & 1)"]
        return lines

    def uart(self, n: int, signals: dict) -> None:
        baud = self.baud()
        value = self.uart_rate(baud)[0]
        enable = " | ".join([bit for bit, s in (("USART_RXEN_bm", "rx"), ("USART_TXEN_bm", "tx")) if s in signals]) or "0"
        self.section(f"USART{n}: {baud} baud 8N1", [f"USART{n}.BAUD = {value};", f"USART{n}.CTRLC = USART_CHSIZE_8BIT_gc;",
                                                    f"USART{n}.CTRLB = {enable};"])
        if "xdir" in signals:
            self.warnings.append(f"uart{n}: set USART{n}.CTRLA.RS485 to drive XDIR")
        if "tx" in signals:
            self.declare(f"void uart{n}_write(uint8_t byte)", f"""
                while (!(USART{n}.STATUS & USART_DREIF_bm)) {{ }}
                USART{n}.TXDATAL = byte;""")
        if "rx" in signals:
            self.declare(f"uint8_t uart{n}_read(void)", f"""
                while (!(USART{n}.STATUS & USART_RXCIF_bm)) {{ }}
                return USART{n}.RXDATAL;""")

    def spi(self, n: int, signals: dict) -> None:
        divider, name = next(((d, g) for d, g in ((4, "DIV4"), (16, "DIV16"), (64, "DIV64"), (128, "DIV128")) if self.f_cpu / d <= 2 * SPI_HZ), (128, "DIV128"))
        self.section(f"SPI{n} host: {self.f_cpu / divider / 1e6:g} MHz, mode 0, MSB first", [
            f"SPI{n}.CTRLB = SPI_SSD_bm | SPI_MODE_0_gc;", f"SPI{n}.CTRLA = SPI_MASTER_bm | SPI_PRESC_{name}_gc | SPI_ENABLE_bm;"])
        self.declare(f"uint8_t spi{n}_transfer(uint8_t byte)", f"""
            SPI{n}.DATA = byte;
            while (!(SPI{n}.INTFLAGS & SPI_IF_bm)) {{ }}
            return SPI{n}.DATA;""")

    def i2c(self, n: int, signals: dict) -> None:
        if set(signals) & {"scl", "sda"} != {"scl", "sda"}:
            self.warnings.append(f"i2c{n}: assign both SCL and SDA")
        baud = min(max(round((self.f_cpu / I2C_HZ - 10) / 2), 1), 255)
        self.section(f"TWI{n} host: {self.f_cpu / (10 + 2 * baud) / 1000:.0f} kHz (external pull-ups needed)", [
            f"TWI{n}.MBAUD = {baud};", f"TWI{n}.MCTRLA = TWI_ENABLE_bm;", f"TWI{n}.MSTATUS = TWI_BUSSTATE_IDLE_gc;"])
        wait = f"while (!(TWI{n}.MSTATUS & (TWI_WIF_bm | TWI_RIF_bm))) {{ }}"
        self.declare(f"uint8_t i2c{n}_start(uint8_t address_rw)", f"""
            TWI{n}.MADDR = address_rw;
            {wait}
            return !(TWI{n}.MSTATUS & (TWI_RXACK_bm | TWI_ARBLOST_bm | TWI_BUSERR_bm));   /* acknowledged */""")
        self.declare(f"uint8_t i2c{n}_write(uint8_t byte)", f"""
            TWI{n}.MDATA = byte;
            {wait}
            return !(TWI{n}.MSTATUS & TWI_RXACK_bm);""")
        self.declare(f"uint8_t i2c{n}_read(uint8_t ack)", f"""
            uint8_t byte;
            while (!(TWI{n}.MSTATUS & TWI_RIF_bm)) {{ }}
            byte = TWI{n}.MDATA;
            TWI{n}.MCTRLB = ack ? TWI_MCMD_RECVTRANS_gc : (TWI_ACKACT_NACK_gc | TWI_MCMD_STOP_gc);
            return byte;""")
        self.declare(f"void i2c{n}_stop(void)", f"TWI{n}.MCTRLB = TWI_ACKACT_NACK_gc | TWI_MCMD_STOP_gc;")

    def pwm(self, n: int, signals: dict) -> None:
        kind = "tca" if f"tca{n}" in self.by_periph and signals is self.by_periph[f"tca{n}"] else "tcb"
        if kind == "tcb":
            self.section(f"TCB{n}: 8-bit PWM, {self.f_cpu / 2 / 256 / 1000:.1f} kHz", [
                f"TCB{n}.CCMPL = 255;", f"TCB{n}.CCMPH = 0;", f"TCB{n}.CTRLB = TCB_CCMPEN_bm | TCB_CNTMODE_PWM8_gc;",
                f"TCB{n}.CTRLA = (1 << TCB_CLKSEL_gp) | TCB_ENABLE_bm;   /* CLK_PER / 2 */"])
            self.declare(f"void pwm_tcb{n}_set(uint8_t duty)", f"TCB{n}.CCMPH = duty;")
            return
        outputs = sorted(int(s[2:]) for s in signals if re.fullmatch(r"wo\d", s))
        enable = " | ".join(f"TCA_SPLIT_{'L' if o < 3 else 'H'}CMP{o % 3}EN_bm" for o in outputs)
        self.section(f"TCA{n}: split mode, 8-bit PWM, {self.f_cpu / 64 / 256:.0f} Hz", [
            f"TCA{n}.SPLIT.CTRLD = TCA_SPLIT_SPLITM_bm;", f"TCA{n}.SPLIT.LPER = 255;", f"TCA{n}.SPLIT.HPER = 255;",
            *[f"TCA{n}.SPLIT.{'L' if o < 3 else 'H'}CMP{o % 3} = 0;" for o in outputs],
            f"TCA{n}.SPLIT.CTRLB = {enable};", f"TCA{n}.SPLIT.CTRLA = TCA_SPLIT_CLKSEL_DIV64_gc | TCA_SPLIT_ENABLE_bm;"])
        for o in outputs:
            self.declare(f"void pwm_tca{n}_wo{o}_set(uint8_t duty)", f"TCA{n}.SPLIT.{'L' if o < 3 else 'H'}CMP{o % 3} = duty;")

    def adc(self) -> None:
        for n in (0, 1):
            signals = self.by_periph.get(f"adc{n}", {})
            channels = sorted(int(s[3:]) for s in signals if s.startswith("ain"))
            if not channels:
                continue
            if self.two_series:
                divider = next((d for d in (4, 8, 16, 20, 32, 64) if self.f_cpu / d <= 3_000_000), 64)
                self.section(f"ADC{n}: 12-bit, {self.f_cpu / divider / 1e6:g} MHz clock, reference VDD", [
                    f"ADC{n}.CTRLB = ADC_PRESC_DIV{divider}_gc;",
                    f"ADC{n}.CTRLC = ADC_REFSEL_VDD_gc | ({round(self.f_cpu / 1e6)} << ADC_TIMEBASE_gp);",
                    f"ADC{n}.CTRLE = 10;                    /* sample duration */", f"ADC{n}.CTRLA = ADC_ENABLE_bm;"])
                body = f"""
                    ADC{n}.MUXPOS = channel;
                    ADC{n}.COMMAND = ADC_MODE_SINGLE_12BIT_gc | ADC_START_IMMEDIATE_gc;
                    while (!(ADC{n}.INTFLAGS & ADC_RESRDY_bm)) {{ }}
                    return (uint16_t)ADC{n}.RESULT;"""
            else:
                divider = next((d for d in (2, 4, 8, 16, 32, 64, 128, 256) if self.f_cpu / d <= 1_500_000), 256)
                self.section(f"ADC{n}: 10-bit, {self.f_cpu / divider / 1e6:g} MHz clock, reference VDD", [
                    f"ADC{n}.CTRLC = ADC_SAMPCAP_bm | ADC_REFSEL_VDDREF_gc | ADC_PRESC_DIV{divider}_gc;", f"ADC{n}.CTRLA = ADC_ENABLE_bm;"])
                body = f"""
                    ADC{n}.MUXPOS = channel;
                    ADC{n}.COMMAND = ADC_STCONV_bm;
                    while (!(ADC{n}.INTFLAGS & ADC_RESRDY_bm)) {{ }}
                    return ADC{n}.RES;"""
            self.header.append(self.channel_list(f"ADC{n}", signals, channels))
            self.declare(f"uint16_t adc{n}_read(uint8_t channel)", body)


_CMAKE = """\
# Generated by Pin Configurator: bare-metal avr-gcc project for {part}.
cmake_minimum_required(VERSION 3.20)
if(NOT CMAKE_TOOLCHAIN_FILE)
  set(CMAKE_TOOLCHAIN_FILE "${{CMAKE_CURRENT_SOURCE_DIR}}/avr-gcc.cmake")
endif()
project({name} C)
set(CMAKE_C_STANDARD 11)

# Optional device pack (a .atpack unpacked): needed when the compiler does not know the part.
set(AVR_DFP "$ENV{{AVR_DFP}}" CACHE PATH "Unpacked Microchip ATtiny_DFP / ATmega_DFP")
set(AVR_PROGRAMMER "{programmer}" CACHE STRING "avrdude programmer (avrdude -c ?)")
set(AVR_PORT "" CACHE STRING "avrdude port, e.g. /dev/ttyUSB0")

add_executable(${{PROJECT_NAME}} main.c pin_config.c)
set_target_properties(${{PROJECT_NAME}} PROPERTIES SUFFIX ".elf")
set(CPU_FLAGS -mmcu={mcu})
if(AVR_DFP)
  list(APPEND CPU_FLAGS -B "${{AVR_DFP}}/gcc/dev/{mcu}")
  target_include_directories(${{PROJECT_NAME}} SYSTEM PRIVATE "${{AVR_DFP}}/include")
endif()
target_compile_options(${{PROJECT_NAME}} PRIVATE ${{CPU_FLAGS}} -Os -g -Wall -ffunction-sections -fdata-sections)
target_link_options(${{PROJECT_NAME}} PRIVATE ${{CPU_FLAGS}} -Wl,--gc-sections -Wl,-Map=${{PROJECT_NAME}}.map)

add_custom_command(TARGET ${{PROJECT_NAME}} POST_BUILD
  COMMAND ${{CMAKE_OBJCOPY}} -O ihex -R .eeprom $<TARGET_FILE:${{PROJECT_NAME}}> ${{PROJECT_NAME}}.hex
  COMMAND ${{CMAKE_SIZE}} $<TARGET_FILE:${{PROJECT_NAME}}>
  VERBATIM)

# cmake --build build --target flash
set(_port)
if(AVR_PORT)
  set(_port -P ${{AVR_PORT}})
endif()
add_custom_target(flash
  COMMAND avrdude -c ${{AVR_PROGRAMMER}} ${{_port}} -p {mcu} -U flash:w:${{PROJECT_NAME}}.hex:i
  DEPENDS ${{PROJECT_NAME}}
  VERBATIM)
"""

_TOOLCHAIN = """\
# CMake toolchain file for avr-gcc. Put the toolchain on PATH, or set AVR_GCC_PATH to its bin/ folder.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR avr)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

if(DEFINED ENV{AVR_GCC_PATH})
  set(_avr_prefix "$ENV{AVR_GCC_PATH}/avr-")
else()
  set(_avr_prefix "avr-")
endif()

set(CMAKE_C_COMPILER "${_avr_prefix}gcc")
set(CMAKE_OBJCOPY    "${_avr_prefix}objcopy" CACHE FILEPATH "objcopy")
set(CMAKE_SIZE       "${_avr_prefix}size" CACHE FILEPATH "size")

set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
"""


def generate_avr(assignments: list, board: str, part: str, scope: str, names: dict, f_cpu: int, uart_baud: int, banner, project_name: str,
                 ) -> tuple[dict[str, str], list[str]]:
    """Files and warnings of the bare-metal project for an AVR part."""
    data = device(part)
    gen = (Xt if data["arch"] == "xt" else Classic)(assignments, board, part, names, f_cpu, uart_baud)
    gen.run()
    files = {}
    macros = gen.gpio_macros()
    files["pin_config.h"] = banner("pin_config.h", "pin and peripheral setup", board) + "\n".join(
        ["#ifndef PIN_CONFIG_H", "#define PIN_CONFIG_H", "", "#ifndef F_CPU", f"#define F_CPU {gen.f_cpu}UL", "#endif", "",
         "#include <stdint.h>", "#include <avr/io.h>", "", "/* Clock, pins and peripherals; call it first in main(). */",
         "void pin_config_apply(void);", ""]
        + (gen.header + [""] if gen.header else []) + (macros + [""] if macros else []) + ["#endif", ""])
    comments = [f"/* {a.peripheral}.{a.signal} -> {a.display_name} ({a.pin_name}) */" for a in assignments]
    body = []
    for title, lines in gen.setup:
        body += [f"    /* {title} */"] + [f"    {line}" for line in lines] + [""]
    source = banner("pin_config.c", f"pin and peripheral setup ({part}, avr-gcc)", board)
    source += '#include "pin_config.h"\n' + ("#include <avr/xmega.h>\n" if data["arch"] == "xt" else "") + "\n"
    source += "\n".join(comments or ["/* No assigned pins */"]) + "\n\nvoid pin_config_apply(void)\n{\n"
    source += "\n".join(body).rstrip("\n") + "\n}\n"
    if gen.functions:
        source += "\n" + "\n\n".join(gen.functions) + "\n"
    files["pin_config.c"] = source
    if scope == "project":
        programmer = "serialupdi" if data["arch"] == "xt" else "usbasp"
        files["main.c"] = banner("main.c", "application entry", board) + textwrap.dedent("""\
            #include "pin_config.h"

            int main(void)
            {
                pin_config_apply();

                for (;;) {
                    /* Application code */
                }
            }
        """)
        files["CMakeLists.txt"] = _CMAKE.format(part=part, name=project_name, mcu=part.lower(), programmer=programmer)
        files["avr-gcc.cmake"] = _TOOLCHAIN
    return files, gen.warnings
