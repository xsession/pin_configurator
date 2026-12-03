# SPDX-License-Identifier: Apache-2.0
"""TI SysConfig output for MSPM0 devices.

Turns the pin assignments into:

- ``<board>.syscfg``: a SysConfig project description. Open it in SysConfig
  (stand-alone, CCS or the VS Code extension) to keep editing the
  configuration there.
- ``ti_msp_dl_config.c`` / ``ti_msp_dl_config.h``: the DriverLib start-up code
  (``SYSCFG_DL_init``) for the same configuration, with the names SysConfig
  uses (``UART_0_INST``, ``GPIO_A_LED_PIN``, ...). They build with the MSPM0
  SDK as they are; regenerating them with SysConfig from the ``.syscfg`` gives
  equivalent code.

Pin facts (IOMUX PINCM index, the signals each pin can carry, package balls)
come from TI's SysConfig device data, see ``src/data/mspm0_pinmux.json`` and
``scripts/maintenance/extract_mspm0_pinmux.py``. An assignment the silicon
cannot do is left out and reported in the warnings instead of producing a
project SysConfig would refuse.

Defaults match SysConfig's: 32 MHz SYSOSC, UART 115200 8N1, SPI controller
8 MHz mode 0, I2C controller 100 kHz, PWM edge aligned with period 1000,
ADC12 on VDDA. CAN-FD (MCAN) needs a fast clock: it is set up for a 40 MHz
HFXT crystal on PA5/PA6, at 250 kbit/s arbitration and 2 Mbit/s data rate.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

TARGET = "ti-sysconfig"
SYSCONFIG_C = "ti_msp_dl_config.c"
SYSCONFIG_H = "ti_msp_dl_config.h"

_DATA_FILE = Path(__file__).resolve().parent / "data" / "mspm0_pinmux.json"

UART_BAUD = 115_200
I2C_BUS_SPEED = 100_000
PWM_PERIOD = 1000
HFXT_FREQ_MHZ = 40
HFXT_PINS = ("PA5", "PA6")
SWD_PINS = ("PA19", "PA20")

# Timers with four capture/compare channels; the others have two.
_FOUR_CC_TIMERS = {"TIMA0"}


# ── Device data ───────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _pinmux_data() -> dict:
    return json.loads(_DATA_FILE.read_text(encoding="utf-8"))["families"]


def device_family(soc: str) -> Optional[str]:
    """``MSPM0G3507`` -> ``MSPM0G350X``, if SysConfig knows that family."""
    soc = (soc or "").strip().upper()
    if not soc.startswith("MSPM0") or len(soc) < 6:
        return None
    family = soc[:-1] + "X"
    return family if family in _pinmux_data() else None


def sysconfig_package(family: str, package: str, pin_count: int = 0) -> Optional[str]:
    """Match a board's package name (``QFP-48``, ``VQFN-32`` ...) to SysConfig's (``LQFP-48(PT)``)."""
    packages = list(_pinmux_data()[family]["packages"])
    text = (package or "").upper()
    if text in packages:
        return text
    digits = re.findall(r"\d+", text)
    count = int(digits[-1]) if digits else pin_count
    kind = re.sub(r"[^A-Z]", "", text.split("(")[0])
    same_count = [name for name in packages if re.findall(r"\d+", name.split("(")[0])[-1:] == [str(count)]]
    for name in same_count:
        name_kind = re.sub(r"[^A-Z]", "", name.split("(")[0])
        if kind and (name_kind == kind or name_kind.endswith(kind) or kind.endswith(name_kind)):
            return name
    return same_count[0] if len(same_count) == 1 else None


# ── Signal mapping ────────────────────────────────────────────────────

_SPI_CS = {"cs0": "CS0", "cs1": "CS1_POCI1", "cs2": "CS2_POCI2", "cs3": "CS3_CD_POCI3"}


def ti_signal(peripheral: str, signal: str) -> Optional[str]:
    """The SysConfig pin function for one of our (peripheral, signal) pairs, e.g. ``UART0.TX``."""
    p, s = peripheral.lower(), signal.lower()
    if m := re.fullmatch(r"uart(\d+)", p):
        if s in ("tx", "rx", "rts", "cts"):
            return f"UART{m[1]}.{s.upper()}"
    elif m := re.fullmatch(r"spi(\d+)", p):
        if s in ("sclk", "pico", "poci"):
            return f"SPI{m[1]}.{s.upper()}"
        if s in _SPI_CS:
            return f"SPI{m[1]}.{_SPI_CS[s]}"
    elif m := re.fullmatch(r"i2c(\d+)", p):
        if s in ("scl", "sda"):
            return f"I2C{m[1]}.{s.upper()}"
    elif m := re.fullmatch(r"(?:can|mcan|canfd)(\d+)", p):
        if s in ("tx", "rx"):
            return f"CANFD{m[1]}.CAN{s.upper()}"
    elif m := re.fullmatch(r"(tim[ag]\d+)", p):
        if c := re.fullmatch(r"ccp(\d)", s):
            return f"{m[1].upper()}.CCP{c[1]}"
    elif m := re.fullmatch(r"adc(\d+)", p):
        if c := re.fullmatch(r"(?:ch|a)?(\d+)", s):
            return f"ADC{m[1]}.{int(c[1])}"
    elif m := re.fullmatch(r"dac(\d+)", p):
        if s == "out":
            return f"DAC{m[1]}.OUT"
    return None


def _is_gpio(peripheral: str) -> Optional[str]:
    m = re.fullmatch(r"gpio([a-z])", peripheral.lower())
    return m[1].upper() if m else None


def _c_name(text: str, fallback: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]", "_", text.strip()).strip("_").upper()
    name = re.sub(r"_+", "_", name)
    if not name:
        name = fallback
    if name[0].isdigit():
        name = f"PIN_{name}"
    return name


# ── Configuration model ───────────────────────────────────────────────

@dataclass
class _Pin:
    name: str               # PA10
    pincm: int              # IOMUX PINCM index
    function: str = ""      # UART0.TX; "" for plain GPIO
    ball: str = ""          # package pin

    @property
    def assign(self) -> str:
        """SysConfig pin value. Assign by package ball: SysConfig names some pins
        "PA17/OPA1.IN0-" and others "PA18", but ``ball.N`` is always accepted."""
        return f'"ball.{self.ball}"; // {self.name}'

    @property
    def port(self) -> str:
        return self.name[1]

    @property
    def bit(self) -> int:
        return int(self.name[2:])

    @property
    def iomux(self) -> str:
        return f"IOMUX_PINCM{self.pincm}"

    @property
    def iomux_func(self) -> str:
        if self.function.startswith("DAC"):
            return f"IOMUX_PINCM{self.pincm}_PF_UNCONNECTED"
        periph, sig = self.function.split(".")
        return f"IOMUX_PINCM{self.pincm}_PF_{periph}_{sig}"


@dataclass
class _GpioPin:
    name: str
    pin: _Pin
    output: bool
    resistor: str = "NONE"      # NONE | PULL_UP | PULL_DOWN
    open_drain: bool = False
    ball: str = ""


@dataclass
class _Config:
    family: str
    package: str
    board_name: str
    gpio: dict[str, list[_GpioPin]] = field(default_factory=dict)     # port letter -> pins
    uart: dict[int, dict[str, _Pin]] = field(default_factory=dict)
    spi: dict[int, dict[str, _Pin]] = field(default_factory=dict)
    i2c: dict[int, dict[str, _Pin]] = field(default_factory=dict)
    mcan: dict[int, dict[str, _Pin]] = field(default_factory=dict)
    pwm: dict[str, dict[int, _Pin]] = field(default_factory=dict)     # TIMA0 -> cc index -> pin
    adc: dict[int, dict[int, _Pin]] = field(default_factory=dict)     # ADC0 -> channel -> pin
    dac: Optional[_Pin] = None
    warnings: list[str] = field(default_factory=list)

    @property
    def uses_hfxt(self) -> bool:
        return bool(self.mcan)

    @property
    def swd_disabled(self) -> bool:
        """PA19/PA20 are used by the application, so the SWD debug port is turned off."""
        return self._swd_used

    _swd_used: bool = False

    @property
    def cpuclk(self) -> int:
        """SYSOSC base frequency: 24 MHz on MSPM0C, 32 MHz elsewhere."""
        return 24_000_000 if self.family.startswith("MSPM0C") else 32_000_000

    @property
    def ports(self) -> list[str]:
        """GPIO ports with pins on this package."""
        return sorted({pin[1] for pin in _pinmux_data()[self.family]["packages"][self.package].values()})

    @property
    def uses_clock_tree(self) -> bool:
        return bool(self.mcan or self.dac)


def _build_config(assignments: Iterable, family: str, package: str, board_name: str) -> _Config:
    data = _pinmux_data()[family]
    pins, balls = data["pins"], data["packages"][package]
    ball_of = {pin: ball for ball, pin in balls.items()}
    cfg = _Config(family=family, package=package, board_name=board_name)
    seen_names: set[str] = set()
    used: dict[str, str] = {}

    for a in assignments:
        pin_name = str(a.pin_name).strip().upper()
        label = f"{pin_name} ({a.af_name or f'{a.peripheral} {a.signal}'})"
        if pin_name not in pins:
            cfg.warnings.append(f"{label}: {pin_name} is not an I/O pin of {family}; left out")
            continue
        if pin_name not in ball_of:
            cfg.warnings.append(f"{label}: {pin_name} is not bonded out in the {package} package; left out")
            continue
        if pin_name in used:
            cfg.warnings.append(f"{label}: {pin_name} is already used by {used[pin_name]}; left out")
            continue
        facts = pins[pin_name]

        port = _is_gpio(a.peripheral)
        if port:
            pin = _Pin(pin_name, facts["pincm"], "", ball_of[pin_name])
            base = _c_name(getattr(a, "custom_name", "") or "", pin_name)
            name, n = base, 2
            while name in seen_names:
                name, n = f"{base}_{n}", n + 1
            seen_names.add(name)
            output = a.direction != "in" and not (a.input_enable and a.direction != "out")
            resistor = "PULL_UP" if a.bias_pull_up else "PULL_DOWN" if a.bias_pull_down else "NONE"
            cfg.gpio.setdefault(pin.port, []).append(
                _GpioPin(name, pin, output, resistor, bool(a.drive_open_drain and output), ball_of[pin_name])
            )
            used[pin_name] = f"GPIO {name}"
            continue

        function = ti_signal(a.peripheral, a.signal)
        if function is None:
            cfg.warnings.append(f"{label}: {a.peripheral} {a.signal} has no SysConfig export yet; left out")
            continue
        if function not in facts["functions"]:
            cfg.warnings.append(
                f"{label}: {pin_name} cannot carry {function} on {family} (TI device data); left out"
            )
            continue
        pin = _Pin(pin_name, facts["pincm"], function, ball_of[pin_name])
        periph, sig = function.split(".")
        index = int(re.search(r"(\d+)$", periph)[1])
        if periph.startswith("UART"):
            cfg.uart.setdefault(index, {})[sig.lower()] = pin
        elif periph.startswith("SPI"):
            cfg.spi.setdefault(index, {})[sig.split("_")[0].lower()] = pin
        elif periph.startswith("I2C"):
            cfg.i2c.setdefault(index, {})[sig.lower()] = pin
        elif periph.startswith("CANFD"):
            cfg.mcan.setdefault(index, {})[sig[3:].lower()] = pin
        elif periph.startswith("TIM"):
            cfg.pwm.setdefault(periph, {})[int(sig[3:])] = pin
        elif periph.startswith("ADC"):
            cfg.adc.setdefault(index, {})[int(sig)] = pin
        elif periph.startswith("DAC"):
            cfg.dac = pin
        used[pin_name] = function

    for index, sigs in list(cfg.uart.items()):
        if "tx" not in sigs and "rx" not in sigs:
            cfg.warnings.append(f"UART{index}: RTS/CTS without TX or RX; left out")
            del cfg.uart[index]
    for index, sigs in list(cfg.spi.items()):
        if "sclk" not in sigs or not ({"pico", "poci"} & set(sigs)):
            cfg.warnings.append(f"SPI{index}: needs SCLK and PICO or POCI; left out")
            del cfg.spi[index]
    for index, sigs in list(cfg.i2c.items()):
        if set(sigs) != {"scl", "sda"}:
            cfg.warnings.append(f"I2C{index}: needs both SCL and SDA; left out")
            del cfg.i2c[index]
    for index, sigs in list(cfg.mcan.items()):
        if set(sigs) != {"tx", "rx"}:
            cfg.warnings.append(f"CANFD{index}: needs both CAN TX and CAN RX; left out")
            del cfg.mcan[index]
    swd = [pin for pin in SWD_PINS if pin in used]
    if swd:
        cfg._swd_used = True
        cfg.warnings.append(
            f"{', '.join(swd)} are the SWD debug pins: SYSCFG_DL_init() turns debugging off to use them. "
            "To reflash, hold NRST low during power-up"
        )
    if cfg.uses_hfxt:
        clash = [f"{pin} ({used[pin]})" for pin in HFXT_PINS if pin in used]
        if clash:
            cfg.warnings.append(
                "CAN-FD is clocked from a 40 MHz HFXT crystal on PA5/PA6, but "
                + ", ".join(clash) + " use those pins; CAN-FD left out"
            )
            cfg.mcan.clear()
        else:
            cfg.warnings.append(
                f"CAN-FD assumes a {HFXT_FREQ_MHZ} MHz crystal on PA5/PA6 (HFXT); change the clock tree in SysConfig if the board differs"
            )
    return cfg


# ── .syscfg ───────────────────────────────────────────────────────────

def _render_syscfg(cfg: _Config) -> str:
    out = [
        "/**",
        " * Generated by Zephyr Pin Configurator for board " + cfg.board_name + ".",
        " * Open this file in TI SysConfig to edit the configuration, or run:",
        " *   sysconfig_cli --product <mspm0_sdk>/.metadata/product.json --output . " + f"{cfg.board_name}.syscfg",
        " * @cliArgs --device \"%s\" --package \"%s\" --part \"Default\"" % (cfg.family, cfg.package),
        " * @v2CliArgs --device \"%s\" --package \"%s\"" % (cfg.family, cfg.package),
        " */",
        "",
    ]
    if cfg.warnings:
        out.append("/* Not exported:")
        out.extend(f" *  - {w}" for w in cfg.warnings)
        out.extend([" */", ""])

    lines: list[str] = []
    imports: list[str] = []

    def module(name: str, path: str, multi: bool = True) -> None:
        args = ', {}, false' if multi else ""
        imports.append(f'const {name} = scripting.addModule("/ti/driverlib/{path}"{args});')

    if cfg.gpio:
        module("GPIO", "GPIO")
        for port, gpins in sorted(cfg.gpio.items()):
            var = f"GPIO_{port}"
            imports.append(f"const {var} = GPIO.addInstance();")
            lines += [f'{var}.$name = "GPIO_{port}";', f'{var}.port = "PORT{port}";',
                      f"{var}.associatedPins.create({len(gpins)});"]
            for i, g in enumerate(gpins):
                p = f"{var}.associatedPins[{i}]"
                lines.append(f'{p}.$name = "{g.name}";')
                if not g.output:
                    lines.append(f'{p}.direction = "INPUT";')
                if g.resistor != "NONE":
                    lines.append(f'{p}.internalResistor = "{g.resistor}";')
                if g.open_drain:
                    lines.append(f'{p}.hiZ = "ENABLE";')
                lines.append(f'{p}.pin.$assign = {g.pin.assign}')
            lines.append("")

    if cfg.uart:
        module("UART", "UART")
        for index, sigs in sorted(cfg.uart.items()):
            var = f"UART_{index}"
            imports.append(f"const {var} = UART.addInstance();")
            lines.append(f'{var}.$name = "UART_{index}";')
            if UART_BAUD != 9600:
                lines.append(f"{var}.targetBaudRate = {UART_BAUD};")
            if "tx" in sigs and "rx" not in sigs:
                lines.append(f'{var}.direction = "TX";')
            elif "rx" in sigs and "tx" not in sigs:
                lines.append(f'{var}.direction = "RX";')
            flow = "_".join(s.upper() for s in ("rts", "cts") if s in sigs)
            if flow:
                lines.append(f'{var}.flowControl = "{flow}";')
            lines.append(f'{var}.peripheral.$assign = "UART{index}";')
            for sig in ("tx", "rx", "rts", "cts"):
                if sig in sigs:
                    lines.append(f'{var}.peripheral.{sig}Pin.$assign = {sigs[sig].assign}')
            lines.append("")

    if cfg.spi:
        module("SPI", "SPI")
        for index, sigs in sorted(cfg.spi.items()):
            var = f"SPI_{index}"
            imports.append(f"const {var} = SPI.addInstance();")
            lines.append(f'{var}.$name = "SPI_{index}";')
            cs = [s[2:] for s in ("cs0", "cs1", "cs2", "cs3") if s in sigs]
            if cs:
                if cs != ["0"]:
                    lines.append(f"{var}.chipSelect = {json.dumps(cs)};")
            else:
                lines += [f'{var}.frameFormat = "MOTO3";', f"{var}.chipSelect = [];"]
            if "pico" in sigs and "poci" not in sigs:
                lines.append(f'{var}.direction = "PICO";')
            elif "poci" in sigs and "pico" not in sigs:
                lines.append(f'{var}.direction = "POCI";')
            lines.append(f'{var}.peripheral.$assign = "SPI{index}";')
            names = {"sclk": "sclkPin", "pico": "mosiPin", "poci": "misoPin"}
            names.update({f"cs{n}": f"cs{n}Pin" for n in range(4)})
            for sig, prop in names.items():
                if sig in sigs:
                    lines.append(f'{var}.peripheral.{prop}.$assign = {sigs[sig].assign}')
            lines.append("")

    if cfg.i2c:
        module("I2C", "I2C")
        for index, sigs in sorted(cfg.i2c.items()):
            var = f"I2C_{index}"
            imports.append(f"const {var} = I2C.addInstance();")
            lines += [f'{var}.$name = "I2C_{index}";', f"{var}.basicEnableController = true;",
                      f'{var}.peripheral.$assign = "I2C{index}";',
                      f'{var}.peripheral.sclPin.$assign = {sigs["scl"].assign}',
                      f'{var}.peripheral.sdaPin.$assign = {sigs["sda"].assign}', ""]

    if cfg.mcan:
        module("MCAN", "MCAN")
        for index, sigs in sorted(cfg.mcan.items()):
            var = f"MCAN_{index}"
            imports.append(f"const {var} = MCAN.addInstance();")
            lines += [f'{var}.$name = "MCAN{index}";', f"{var}.desiredNomRate = 250;",
                      f"{var}.desiredDataRate = 2;", f'{var}.peripheral.$assign = "CANFD{index}";',
                      f'{var}.peripheral.txPin.$assign = {sigs["tx"].assign}',
                      f'{var}.peripheral.rxPin.$assign = {sigs["rx"].assign}', ""]

    if cfg.pwm:
        module("PWM", "PWM")
        for timer, channels in sorted(cfg.pwm.items()):
            var = f"PWM_{timer}"
            imports.append(f"const {var} = PWM.addInstance();")
            lines += [f'{var}.$name = "PWM_{timer}";', f"{var}.ccIndex = {json.dumps(sorted(channels))};",
                      f'{var}.peripheral.$assign = "{timer}";']
            for cc, pin in sorted(channels.items()):
                lines.append(f'{var}.peripheral.ccp{cc}Pin.$assign = {pin.assign}')
            lines.append("")

    if cfg.adc:
        module("ADC12", "ADC12")
        for index, channels in sorted(cfg.adc.items()):
            var = f"ADC12_{index}"
            imports.append(f"const {var} = ADC12.addInstance();")
            lines.append(f'{var}.$name = "ADC12_{index}";')
            chans = sorted(channels)
            if len(chans) > 1:
                lines += [f'{var}.samplingOperationMode = "sequence";', f"{var}.endAdd = {len(chans) - 1};"]
            for mem, ch in enumerate(chans):
                lines.append(f'{var}.adcMem{mem}chansel = "DL_ADC12_INPUT_CHAN_{ch}";')
            lines.append(f'{var}.peripheral.$assign = "ADC{index}";')
            for ch in chans:
                lines.append(f'{var}.peripheral.adcPin{ch}.$assign = {channels[ch].assign}')
            lines.append("")

    if cfg.dac:
        module("DAC12", "DAC12", multi=False)
        lines += ["DAC12.dacOutputPinEn = true;", f'DAC12.peripheral.OutPin.$assign = {cfg.dac.assign}', ""]

    if cfg.swd_disabled:
        module("Board", "Board", multi=False)
        lines += ["Board.debugOn = false;", ""]
    module("SYSCTL", "SYSCTL", multi=False)
    if cfg.dac:
        lines += ['const mfpclkGate = system.clockTree["MFPCLKGATE"];', "mfpclkGate.enable = true;",
                  "SYSCTL.MFPCLKEn = true;"]
    if cfg.uses_hfxt:
        lines += ['const exhfMux = system.clockTree["EXHFMUX"];', 'exhfMux.inputSelect = "EXHFMUX_XTAL";',
                  'const hfclkExt = system.clockTree["HFCLKEXT"];', f"hfclkExt.inputFreq = {HFXT_FREQ_MHZ};",
                  'const hfxt = system.clockTree["HFXT"];', "hfxt.enable = true;",
                  f"hfxt.inputFreq = {HFXT_FREQ_MHZ};", "hfxt.HFXTStartup = 10;"]
    if cfg.uses_clock_tree:
        lines += ["SYSCTL.forceDefaultClkConfig = true;", "SYSCTL.clockTreeEn = true;"]

    out += ["/**", " * Import the modules used in this configuration.", " */", *imports, "",
            "/**", " * Write custom configuration values to the imported modules.", " */", *lines]
    return "\n".join(out).rstrip() + "\n"


# ── ti_msp_dl_config.h / .c ───────────────────────────────────────────

def _define(name: str, value: object) -> str:
    return f"#define {name:<44} {value}"


def _pin_defines(prefix: str, sig: str, pin: _Pin, func: bool = True) -> list[str]:
    lines = [_define(f"GPIO_{prefix}_{sig}_PORT", f"GPIO{pin.port}"),
             _define(f"GPIO_{prefix}_{sig}_PIN", f"DL_GPIO_PIN_{pin.bit}"),
             _define(f"GPIO_{prefix}_IOMUX_{sig}", f"({pin.iomux})")]
    if func:
        lines.append(_define(f"GPIO_{prefix}_IOMUX_{sig}_FUNC", pin.iomux_func))
    return lines


def _uart_divisors(baud: int, clock: int) -> tuple[int, int, float]:
    div = clock / (16 * baud)
    ibrd = int(div)
    fbrd = round((div - ibrd) * 64)
    if fbrd == 64:
        ibrd, fbrd = ibrd + 1, 0
    actual = clock / (16 * (ibrd + fbrd / 64))
    return ibrd, fbrd, actual


def _timer_api(timer: str) -> str:
    return "TimerA" if timer.startswith("TIMA") else "TimerG"


def _render_header(cfg: _Config) -> str:
    h: list[str] = []
    for port, gpins in sorted(cfg.gpio.items()):
        h += [f"/* Port definition for Pin Group GPIO_{port} */", _define(f"GPIO_{port}_PORT", f"(GPIO{port})"), ""]
        for g in gpins:
            h += [f"/* Defines for {g.name}: GPIO{port}.{g.pin.bit} with pinCMx {g.pin.pincm} on package pin {g.ball} */",
                  _define(f"GPIO_{port}_{g.name}_PIN", f"(DL_GPIO_PIN_{g.pin.bit})"),
                  _define(f"GPIO_{port}_{g.name}_IOMUX", f"({g.pin.iomux})")]
        h.append("")
    for timer, channels in sorted(cfg.pwm.items()):
        inst = f"PWM_{timer}"
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", timer),
              _define(f"{inst}_INST_IRQHandler", f"{timer}_IRQHandler"),
              _define(f"{inst}_INST_INT_IRQN", f"({timer}_INT_IRQn)"),
              _define(f"{inst}_INST_CLK_FREQ", cfg.cpuclk)]
        for cc, pin in sorted(channels.items()):
            h += [f"/* GPIO defines for channel {cc} */",
                  _define(f"GPIO_{inst}_C{cc}_PORT", f"GPIO{pin.port}"),
                  _define(f"GPIO_{inst}_C{cc}_PIN", f"DL_GPIO_PIN_{pin.bit}"),
                  _define(f"GPIO_{inst}_C{cc}_IOMUX", f"({pin.iomux})"),
                  _define(f"GPIO_{inst}_C{cc}_IOMUX_FUNC", pin.iomux_func),
                  _define(f"GPIO_{inst}_C{cc}_IDX", f"DL_TIMER_CC_{cc}_INDEX")]
        h.append("")
    for index, sigs in sorted(cfg.i2c.items()):
        inst = f"I2C_{index}"
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", f"I2C{index}"),
              _define(f"{inst}_INST_IRQHandler", f"I2C{index}_IRQHandler"),
              _define(f"{inst}_INST_INT_IRQN", f"I2C{index}_INT_IRQn"),
              _define(f"{inst}_BUS_SPEED_HZ", I2C_BUS_SPEED)]
        h += _pin_defines(inst, "SDA", sigs["sda"]) + _pin_defines(inst, "SCL", sigs["scl"]) + [""]
    for index, sigs in sorted(cfg.uart.items()):
        inst = f"UART_{index}"
        ibrd, fbrd, _ = _uart_divisors(UART_BAUD, cfg.cpuclk)
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", f"UART{index}"),
              _define(f"{inst}_INST_IRQHandler", f"UART{index}_IRQHandler"),
              _define(f"{inst}_INST_INT_IRQN", f"UART{index}_INT_IRQn")]
        for sig in ("rx", "tx", "rts", "cts"):
            if sig in sigs:
                h += _pin_defines(inst, sig.upper(), sigs[sig])
        mhz = cfg.cpuclk // 1_000_000
        h += [_define(f"{inst}_BAUD_RATE", f"({UART_BAUD})"),
              _define(f"{inst}_IBRD_{mhz}_MHZ_{UART_BAUD}_BAUD", f"({ibrd})"),
              _define(f"{inst}_FBRD_{mhz}_MHZ_{UART_BAUD}_BAUD", f"({fbrd})"), ""]
    for index, sigs in sorted(cfg.spi.items()):
        inst = f"SPI_{index}"
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", f"SPI{index}"),
              _define(f"{inst}_INST_IRQHandler", f"SPI{index}_IRQHandler"),
              _define(f"{inst}_INST_INT_IRQN", f"SPI{index}_INT_IRQn")]
        for sig in ("pico", "poci", "sclk", "cs0", "cs1", "cs2", "cs3"):
            if sig in sigs:
                h += _pin_defines(inst, sig.upper(), sigs[sig])
        h.append("")
    for index, channels in sorted(cfg.adc.items()):
        inst = f"ADC12_{index}"
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", f"ADC{index}"),
              _define(f"{inst}_INST_IRQHandler", f"ADC{index}_IRQHandler"),
              _define(f"{inst}_INST_INT_IRQN", f"(ADC{index}_INT_IRQn)")]
        for mem, ch in enumerate(sorted(channels)):
            h += [_define(f"{inst}_ADCMEM_{mem}", f"DL_ADC12_MEM_IDX_{mem}"),
                  _define(f"{inst}_ADCMEM_{mem}_REF", "DL_ADC12_REFERENCE_VOLTAGE_VDDA"),
                  _define(f"{inst}_ADCMEM_{mem}_REF_VOLTAGE_V", "3.3")]
        for ch, pin in sorted(channels.items()):
            h += [_define(f"GPIO_{inst}_C{ch}_PORT", f"GPIO{pin.port}"),
                  _define(f"GPIO_{inst}_C{ch}_PIN", f"DL_GPIO_PIN_{pin.bit}")]
        h.append("")
    if cfg.dac:
        h += ["/* Defines for DAC12 */", _define("DAC12_IRQHandler", "DAC0_IRQHandler"),
              _define("DAC12_INT_IRQN", "(DAC0_INT_IRQn)")]
        h += _pin_defines("DAC12", "OUT", cfg.dac) + [""]
    for index, sigs in sorted(cfg.mcan.items()):
        inst = f"MCAN{index}"
        h += [f"/* Defines for {inst} */", _define(f"{inst}_INST", f"CANFD{index}")]
        h += _pin_defines(inst, "CAN_TX", sigs["tx"]) + _pin_defines(inst, "CAN_RX", sigs["rx"])
        ram = [("STD_ID_FILT_START_ADDR", "0"), ("STD_ID_FILTER_NUM", "1"), ("EXT_ID_FILT_START_ADDR", "48"),
               ("EXT_ID_FILTER_NUM", "1"), ("TX_BUFF_START_ADDR", "148"), ("TX_BUFF_SIZE", "2"),
               ("FIFO_1_START_ADDR", "192"), ("FIFO_1_NUM", "2"), ("TX_EVENT_START_ADDR", "164"),
               ("TX_EVENT_SIZE", "2"), ("EXT_ID_AND_MASK", "0x1FFFFFFFU"), ("RX_BUFF_START_ADDR", "208"),
               ("FIFO_0_START_ADDR", "172"), ("FIFO_0_NUM", "3")]
        h += [f"/* Defines for {inst} MCAN RAM configuration */"]
        h += [_define(f"{inst}_INST_MCAN_{name}", f"({value})") for name, value in ram] + [""]

    clock = [_define("POWER_STARTUP_DELAY", "(16)"), ""]
    if cfg.uses_hfxt:
        clock += [_define("GPIO_HFXT_PORT", "GPIOA"),
                  _define("GPIO_HFXIN_PIN", "DL_GPIO_PIN_5"), _define("GPIO_HFXIN_IOMUX", f"(IOMUX_PINCM{_pincm(cfg, 'PA5')})"),
                  _define("GPIO_HFXOUT_PIN", "DL_GPIO_PIN_6"), _define("GPIO_HFXOUT_IOMUX", f"(IOMUX_PINCM{_pincm(cfg, 'PA6')})")]
    clock += [_define("CPUCLK_FREQ", cfg.cpuclk), ""]

    protos = ["void SYSCFG_DL_init(void);", "void SYSCFG_DL_initPower(void);", "void SYSCFG_DL_GPIO_init(void);",
              "void SYSCFG_DL_SYSCTL_init(void);"]
    if cfg.swd_disabled:
        protos.append("void SYSCFG_DL_DEBUG_init(void);")
    protos += [f"void SYSCFG_DL_{name}_init(void);" for name in _module_inits(cfg)]
    if _backups(cfg):
        protos += ["", "bool SYSCFG_DL_saveConfiguration(void);", "bool SYSCFG_DL_restoreConfiguration(void);"]

    return "\n".join([
        _file_banner(SYSCONFIG_H, "Configured MSPM0 DriverLib module declarations", cfg),
        "#ifndef ti_msp_dl_config_h",
        "#define ti_msp_dl_config_h",
        "",
        f"#define CONFIG_{cfg.family}",
        "",
        "#if defined(__ti_version__) || defined(__TI_COMPILER_VERSION__)",
        "#define SYSCONFIG_WEAK __attribute__((weak))",
        "#elif defined(__IAR_SYSTEMS_ICC__)",
        "#define SYSCONFIG_WEAK __weak",
        "#elif defined(__GNUC__)",
        "#define SYSCONFIG_WEAK __attribute__((weak))",
        "#endif",
        "",
        "#include <ti/devices/msp/msp.h>",
        "#include <ti/driverlib/driverlib.h>",
        "#include <ti/driverlib/m0p/dl_core.h>",
        "",
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "",
        "/* clang-format off */",
        "",
        *clock,
        *h,
        "/* clang-format on */",
        "",
        *protos,
        "",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "",
        "#endif /* ti_msp_dl_config_h */",
        "",
    ])


def _pincm(cfg: _Config, pin: str) -> int:
    return _pinmux_data()[cfg.family]["pins"][pin]["pincm"]


def _file_banner(filename: str, what: str, cfg: _Config) -> str:
    return "\n".join([
        "/*",
        f" *  ============ {filename} =============",
        f" *  {what}",
        " *",
        f" *  Generated by Zephyr Pin Configurator for the {cfg.family} ({cfg.package}),",
        f" *  board {cfg.board_name}. {cfg.board_name}.syscfg describes the same",
        " *  configuration: regenerate this file with TI SysConfig after editing it there.",
        " */",
        "",
    ])


def _module_inits(cfg: _Config) -> list[str]:
    names = [f"PWM_{t}" for t in sorted(cfg.pwm)]
    names += [f"I2C_{i}" for i in sorted(cfg.i2c)]
    names += [f"UART_{i}" for i in sorted(cfg.uart)]
    names += [f"SPI_{i}" for i in sorted(cfg.spi)]
    names += [f"ADC12_{i}" for i in sorted(cfg.adc)]
    if cfg.dac:
        names.append("DAC12")
    names += [f"MCAN{i}" for i in sorted(cfg.mcan)]
    return names


# Peripherals in power domain PD1 of MSPM0G devices: they lose their registers in
# STOP/STANDBY, so SysConfig adds save/restore helpers for them (as its PWM,
# UART, SPI and MCAN modules decide).
_RETENTION_TIMERS = re.compile(r"TIMA|TIMG6|TIMG7")
_RETENTION_UARTS = {3}


def _backups(cfg: _Config) -> list[tuple[str, str, str]]:
    """(type, variable, instance) of the peripherals that lose their state in STOP/STANDBY."""
    if not cfg.family.startswith("MSPM0G"):
        return []
    out = [(f"DL_{_timer_api(t)}_backupConfig", f"gPWM_{t}Backup", f"PWM_{t}_INST")
           for t in sorted(cfg.pwm) if _RETENTION_TIMERS.match(t)]
    out += [("DL_UART_Main_backupConfig", f"gUART_{i}Backup", f"UART_{i}_INST")
            for i in sorted(cfg.uart) if i in _RETENTION_UARTS]
    out += [("DL_SPI_backupConfig", f"gSPI_{i}Backup", f"SPI_{i}_INST") for i in sorted(cfg.spi)]
    out += [("DL_MCAN_backupConfig", f"gMCAN{i}Backup", f"MCAN{i}_INST") for i in sorted(cfg.mcan)]
    return out


def _render_source(cfg: _Config) -> str:
    c: list[str] = [_file_banner(SYSCONFIG_C, "Configured MSPM0 DriverLib module definitions", cfg),
                    f'#include "{SYSCONFIG_H}"', ""]
    backups = _backups(cfg)
    c += [f"{typ} {var};" for typ, var, _ in backups]
    if backups:
        c.append("")

    inits = _module_inits(cfg)
    c += ["/*", " *  ======== SYSCFG_DL_init ========", " *  Perform any initialization needed before using any board APIs", " */",
          "SYSCONFIG_WEAK void SYSCFG_DL_init(void)", "{",
          "    SYSCFG_DL_initPower();", "    SYSCFG_DL_GPIO_init();", "    /* Module-Specific Initializations*/"]
    if cfg.swd_disabled:
        c.append("    SYSCFG_DL_DEBUG_init();")
    c.append("    SYSCFG_DL_SYSCTL_init();")
    c += [f"    SYSCFG_DL_{name}_init();" for name in inits]
    if backups:
        c.append("    /* Ensure backup structures have no valid state */")
        c += [f"    {var}.backupRdy = false;" for _, var, _ in backups]
    c += ["}", ""]

    if backups:
        c += ["/*", " * User should take care to save and restore register configuration in application.",
              " * See Retention Configuration section for more details.", " */",
              "SYSCONFIG_WEAK bool SYSCFG_DL_saveConfiguration(void)", "{", "    bool retStatus = true;", ""]
        for typ, var, inst in backups:
            api = typ[3:].split("_backupConfig")[0]
            c.append(f"    retStatus &= DL_{api}_saveConfiguration({inst}, &{var});")
        c += ["", "    return retStatus;", "}", "", "SYSCONFIG_WEAK bool SYSCFG_DL_restoreConfiguration(void)", "{",
              "    bool retStatus = true;", ""]
        for typ, var, inst in backups:
            api = typ[3:].split("_backupConfig")[0]
            extra = ", false" if api.startswith("Timer") else ""
            c.append(f"    retStatus &= DL_{api}_restoreConfiguration({inst}, &{var}{extra});")
        c += ["", "    return retStatus;", "}", ""]

    # Power
    power: list[tuple[str, str]] = [("GPIO", f"GPIO{port}") for port in cfg.ports]
    power += [(_timer_api(t), f"PWM_{t}_INST") for t in sorted(cfg.pwm)]
    power += [("I2C", f"I2C_{i}_INST") for i in sorted(cfg.i2c)]
    power += [("UART_Main", f"UART_{i}_INST") for i in sorted(cfg.uart)]
    power += [("SPI", f"SPI_{i}_INST") for i in sorted(cfg.spi)]
    power += [("ADC12", f"ADC12_{i}_INST") for i in sorted(cfg.adc)]
    if cfg.dac:
        power.append(("DAC12", "DAC0"))
    power += [("MCAN", f"MCAN{i}_INST") for i in sorted(cfg.mcan)]
    c += ["SYSCONFIG_WEAK void SYSCFG_DL_initPower(void)", "{"]
    c += [f"    DL_{api}_reset({inst});" for api, inst in power]
    c.append("")
    c += [f"    DL_{api}_enablePower({inst});" for api, inst in power]
    c += ["    delay_cycles(POWER_STARTUP_DELAY);", "}", ""]

    c += _render_gpio_init(cfg)
    if cfg.swd_disabled:
        c += ["SYSCONFIG_WEAK void SYSCFG_DL_DEBUG_init(void)", "{",
              "    /* Set the DISABLE bit in the SWDCFG register in SYSCTL along with KEY */",
              "    SYSCTL->SOCLOCK.SWDCFG = (SYSCTL_SWDCFG_KEY_VALUE | SYSCTL_SWDCFG_DISABLE_TRUE);", "}", ""]
    c += _render_sysctl_init(cfg)
    for timer in sorted(cfg.pwm):
        c += _render_pwm(cfg, timer, cfg.pwm[timer])
    for index in sorted(cfg.i2c):
        c += _render_i2c(cfg, index)
    for index in sorted(cfg.uart):
        c += _render_uart(cfg, index, cfg.uart[index])
    for index in sorted(cfg.spi):
        c += _render_spi(cfg, index, cfg.spi[index])
    for index in sorted(cfg.adc):
        c += _render_adc(cfg, index, cfg.adc[index])
    if cfg.dac:
        c += _DAC_INIT
    for index in sorted(cfg.mcan):
        c += _render_mcan(index)
    return "\n".join(c).rstrip() + "\n"


def _render_gpio_init(cfg: _Config) -> list[str]:
    c = ["SYSCONFIG_WEAK void SYSCFG_DL_GPIO_init(void)", "{"]
    if cfg.uses_hfxt:
        c += ["    DL_GPIO_initPeripheralAnalogFunction(GPIO_HFXIN_IOMUX);",
              "    DL_GPIO_initPeripheralAnalogFunction(GPIO_HFXOUT_IOMUX);", ""]

    def out_fn(prefix: str, sig: str) -> list[str]:
        return [f"    DL_GPIO_initPeripheralOutputFunction(GPIO_{prefix}_IOMUX_{sig}, GPIO_{prefix}_IOMUX_{sig}_FUNC);"]

    def in_fn(prefix: str, sig: str) -> list[str]:
        return [f"    DL_GPIO_initPeripheralInputFunction(GPIO_{prefix}_IOMUX_{sig}, GPIO_{prefix}_IOMUX_{sig}_FUNC);"]

    for timer, channels in sorted(cfg.pwm.items()):
        for cc in sorted(channels):
            p = f"GPIO_PWM_{timer}_C{cc}"
            c += [f"    DL_GPIO_initPeripheralOutputFunction({p}_IOMUX, {p}_IOMUX_FUNC);",
                  f"    DL_GPIO_enableOutput({p}_PORT, {p}_PIN);"]
    for index in sorted(cfg.i2c):
        inst = f"I2C_{index}"
        for sig in ("SDA", "SCL"):
            c += [f"    DL_GPIO_initPeripheralInputFunctionFeatures(GPIO_{inst}_IOMUX_{sig},",
                  f"        GPIO_{inst}_IOMUX_{sig}_FUNC, DL_GPIO_INVERSION_DISABLE,",
                  "        DL_GPIO_RESISTOR_NONE, DL_GPIO_HYSTERESIS_DISABLE,",
                  "        DL_GPIO_WAKEUP_DISABLE);"]
        c += [f"    DL_GPIO_enableHiZ(GPIO_{inst}_IOMUX_SDA);", f"    DL_GPIO_enableHiZ(GPIO_{inst}_IOMUX_SCL);"]
    for index, sigs in sorted(cfg.uart.items()):
        inst = f"UART_{index}"
        for sig in ("tx", "rts"):
            if sig in sigs:
                c += out_fn(inst, sig.upper())
        for sig in ("rx", "cts"):
            if sig in sigs:
                c += in_fn(inst, sig.upper())
    for index, sigs in sorted(cfg.spi.items()):
        inst = f"SPI_{index}"
        for sig in ("sclk", "pico"):
            if sig in sigs:
                c += out_fn(inst, sig.upper())
        if "poci" in sigs:
            c += in_fn(inst, "POCI")
        for sig in ("cs0", "cs1", "cs2", "cs3"):
            if sig in sigs:
                c += out_fn(inst, sig.upper())
    for port, gpins in sorted(cfg.gpio.items()):
        for g in gpins:
            iomux = f"GPIO_{port}_{g.name}_IOMUX"
            resistor = f"DL_GPIO_RESISTOR_{g.resistor}"
            if g.output and (g.open_drain or g.resistor != "NONE"):
                hiz = "DL_GPIO_HIZ_ENABLE" if g.open_drain else "DL_GPIO_HIZ_DISABLE"
                c += [f"    DL_GPIO_initDigitalOutputFeatures({iomux},",
                      f"        DL_GPIO_INVERSION_DISABLE, {resistor},",
                      f"        DL_GPIO_DRIVE_STRENGTH_LOW, {hiz});"]
            elif g.output:
                c.append(f"    DL_GPIO_initDigitalOutput({iomux});")
            elif g.resistor != "NONE":
                c += [f"    DL_GPIO_initDigitalInputFeatures({iomux},",
                      f"        DL_GPIO_INVERSION_DISABLE, {resistor},",
                      "        DL_GPIO_HYSTERESIS_DISABLE, DL_GPIO_WAKEUP_DISABLE);"]
            else:
                c.append(f"    DL_GPIO_initDigitalInput({iomux});")
        outputs = " |\n        ".join(f"GPIO_{port}_{g.name}_PIN" for g in gpins if g.output)
        if outputs:
            c += [f"    DL_GPIO_clearPins(GPIO_{port}_PORT, {outputs});",
                  f"    DL_GPIO_enableOutput(GPIO_{port}_PORT, {outputs});"]

    for index in sorted(cfg.mcan):
        c += out_fn(f"MCAN{index}", "CAN_TX") + in_fn(f"MCAN{index}", "CAN_RX")
    c += ["}", ""]
    return c


def _render_sysctl_init(cfg: _Config) -> list[str]:
    c = ["SYSCONFIG_WEAK void SYSCFG_DL_SYSCTL_init(void)", "{",
         "    /* Low Power Mode is configured to be SLEEP0 */",
         "    DL_SYSCTL_setBORThreshold(DL_SYSCTL_BOR_THRESHOLD_LEVEL_0);", "",
         "    DL_SYSCTL_setSYSOSCFreq(DL_SYSCTL_SYSOSC_FREQ_BASE);"]
    if cfg.uses_clock_tree:
        c += ["    /* Set default configuration */", "    DL_SYSCTL_disableHFXT();", "    DL_SYSCTL_disableSYSPLL();"]
    else:
        if cfg.family.startswith("MSPM0G"):
            c.append("    DL_SYSCTL_setULPCLKDivider(DL_SYSCTL_ULPCLK_DIV_1);")
        c.append("    DL_SYSCTL_setMCLKDivider(DL_SYSCTL_MCLK_DIVIDER_DISABLE);")
    if cfg.uses_hfxt:
        c += ["    DL_SYSCTL_setHFCLKSourceHFXTParams(DL_SYSCTL_HFXT_RANGE_32_48_MHZ, 10, false);"]
    if cfg.dac:
        c += ["    DL_SYSCTL_enableMFPCLK();", "    DL_SYSCTL_setMFPCLKSource(DL_SYSCTL_MFPCLK_SOURCE_SYSOSC);"]
    c += ["}", ""]
    return c


def _render_pwm(cfg: _Config, timer: str, channels: dict[int, _Pin]) -> list[str]:
    api, inst, var = _timer_api(timer), f"PWM_{timer}_INST", f"gPWM_{timer}"
    four_cc = "    .isTimerWithFourCC = %s,\n" % ("true" if timer in _FOUR_CC_TIMERS else "false") if api == "TimerA" else ""
    c = ["/*", f" * Timer clock configuration to be sourced by BUSCLK / 1 ({cfg.cpuclk} Hz)",
         " * timerClkFreq = (timerClkSrc / (timerClkDivRatio * (timerClkPrescale + 1)))", " */",
         f"static const DL_{api}_ClockConfig {var}ClockConfig = {{",
         "    .clockSel = DL_TIMER_CLOCK_BUSCLK,", "    .divideRatio = DL_TIMER_CLOCK_DIVIDE_1,",
         "    .prescale = 0U", "};", "",
         f"static const DL_{api}_PWMConfig {var}Config = {{",
         "    .pwmMode = DL_TIMER_PWM_MODE_EDGE_ALIGN,", f"    .period = {PWM_PERIOD},",
         four_cc + "    .startTimer = DL_TIMER_STOP,", "};", "",
         f"SYSCONFIG_WEAK void SYSCFG_DL_PWM_{timer}_init(void)", "{",
         f"    DL_{api}_setClockConfig({inst}, (DL_{api}_ClockConfig *) &{var}ClockConfig);", "",
         f"    DL_{api}_initPWMMode({inst}, (DL_{api}_PWMConfig *) &{var}Config);", ""]
    upper = api.upper()
    for cc in sorted(channels):
        c += [f"    DL_{api}_setCaptureCompareOutCtl({inst}, DL_TIMER_CC_OCTL_INIT_VAL_LOW,",
              "        DL_TIMER_CC_OCTL_INV_OUT_DISABLED, DL_TIMER_CC_OCTL_SRC_FUNCVAL,",
              f"        DL_{upper}_CAPTURE_COMPARE_{cc}_INDEX);",
              f"    DL_{api}_setCaptCompUpdateMethod({inst}, DL_TIMER_CC_UPDATE_METHOD_IMMEDIATE, DL_{upper}_CAPTURE_COMPARE_{cc}_INDEX);",
              f"    DL_{api}_setCaptureCompareValue({inst}, {PWM_PERIOD}, DL_TIMER_CC_{cc}_INDEX);", ""]
    directions = " | ".join(f"DL_TIMER_CC{cc}_OUTPUT" for cc in sorted(channels))
    c += [f"    DL_{api}_enableClock({inst});", f"    DL_{api}_setCCPDirection({inst}, {directions});", "}", ""]
    return c


def _render_i2c(cfg: _Config, index: int) -> list[str]:
    inst, var = f"I2C_{index}_INST", f"gI2C_{index}"
    period = cfg.cpuclk // (10 * I2C_BUS_SPEED) - 1
    return [f"static const DL_I2C_ClockConfig {var}ClockConfig = {{",
            "    .clockSel = DL_I2C_CLOCK_BUSCLK,", "    .divideRatio = DL_I2C_CLOCK_DIVIDE_1,", "};", "",
            f"SYSCONFIG_WEAK void SYSCFG_DL_I2C_{index}_init(void)", "{",
            f"    DL_I2C_setClockConfig({inst}, (DL_I2C_ClockConfig *) &{var}ClockConfig);",
            f"    DL_I2C_setAnalogGlitchFilterPulseWidth({inst}, DL_I2C_ANALOG_GLITCH_FILTER_WIDTH_50NS);",
            f"    DL_I2C_enableAnalogGlitchFilter({inst});", "",
            "    /* Configure Controller Mode */",
            f"    DL_I2C_resetControllerTransfer({inst});",
            f"    /* Set frequency to {I2C_BUS_SPEED} Hz */",
            f"    DL_I2C_setTimerPeriod({inst}, {period});",
            f"    DL_I2C_setControllerTXFIFOThreshold({inst}, DL_I2C_TX_FIFO_LEVEL_EMPTY);",
            f"    DL_I2C_setControllerRXFIFOThreshold({inst}, DL_I2C_RX_FIFO_LEVEL_BYTES_1);",
            f"    DL_I2C_enableControllerClockStretching({inst});", "",
            "    /* Enable module */", f"    DL_I2C_enableController({inst});", "}", ""]


def _render_uart(cfg: _Config, index: int, sigs: dict[str, _Pin]) -> list[str]:
    inst, var = f"UART_{index}_INST", f"gUART_{index}"
    direction = "TX_RX" if {"tx", "rx"} <= set(sigs) else ("TX" if "tx" in sigs else "RX")
    flow = {(): "NONE", ("rts",): "RTS", ("cts",): "CTS", ("rts", "cts"): "RTS_CTS"}[
        tuple(s for s in ("rts", "cts") if s in sigs)]
    ibrd, fbrd, actual = _uart_divisors(UART_BAUD, cfg.cpuclk)
    mhz = cfg.cpuclk // 1_000_000
    return [f"static const DL_UART_Main_ClockConfig {var}ClockConfig = {{",
            "    .clockSel    = DL_UART_MAIN_CLOCK_BUSCLK,", "    .divideRatio = DL_UART_MAIN_CLOCK_DIVIDE_RATIO_1", "};", "",
            f"static const DL_UART_Main_Config {var}Config = {{",
            "    .mode        = DL_UART_MAIN_MODE_NORMAL,", f"    .direction   = DL_UART_MAIN_DIRECTION_{direction},",
            f"    .flowControl = DL_UART_MAIN_FLOW_CONTROL_{flow},", "    .parity      = DL_UART_MAIN_PARITY_NONE,",
            "    .wordLength  = DL_UART_MAIN_WORD_LENGTH_8_BITS,", "    .stopBits    = DL_UART_MAIN_STOP_BITS_ONE", "};", "",
            f"SYSCONFIG_WEAK void SYSCFG_DL_UART_{index}_init(void)", "{",
            f"    DL_UART_Main_setClockConfig({inst}, (DL_UART_Main_ClockConfig *) &{var}ClockConfig);", "",
            f"    DL_UART_Main_init({inst}, (DL_UART_Main_Config *) &{var}Config);",
            "    /*", "     * Configure baud rate by setting oversampling and baud rate divisors.",
            f"     *  Target baud rate: {UART_BAUD}", f"     *  Actual baud rate: {actual:.2f}", "     */",
            f"    DL_UART_Main_setOversampling({inst}, DL_UART_OVERSAMPLING_RATE_16X);",
            f"    DL_UART_Main_setBaudRateDivisor({inst}, UART_{index}_IBRD_{mhz}_MHZ_{UART_BAUD}_BAUD, "
            f"UART_{index}_FBRD_{mhz}_MHZ_{UART_BAUD}_BAUD);", "",
            f"    DL_UART_Main_enable({inst});", "}", ""]


def _render_spi(cfg: _Config, index: int, sigs: dict[str, _Pin]) -> list[str]:
    inst, var = f"SPI_{index}_INST", f"gSPI_{index}"
    cs = [s for s in ("cs0", "cs1", "cs2", "cs3") if s in sigs]
    frame = "MOTO4_POL0_PHA0" if cs else "MOTO3_POL0_PHA0"
    lines = [f"static const DL_SPI_Config {var}_config = {{",
             "    .mode        = DL_SPI_MODE_CONTROLLER,", f"    .frameFormat = DL_SPI_FRAME_FORMAT_{frame},",
             "    .parity      = DL_SPI_PARITY_NONE,", "    .dataSize    = DL_SPI_DATA_SIZE_8,",
             "    .bitOrder    = DL_SPI_BIT_ORDER_MSB_FIRST,"]
    if cs:
        lines.append(f"    .chipSelectPin = DL_SPI_CHIP_SELECT_{cs[0][2]},")
    lines += ["};", "", f"static const DL_SPI_ClockConfig {var}_clockConfig = {{",
              "    .clockSel    = DL_SPI_CLOCK_BUSCLK,", "    .divideRatio = DL_SPI_CLOCK_DIVIDE_RATIO_1", "};", "",
              f"SYSCONFIG_WEAK void SYSCFG_DL_SPI_{index}_init(void)", "{",
              f"    DL_SPI_setClockConfig({inst}, (DL_SPI_ClockConfig *) &{var}_clockConfig);", "",
              f"    DL_SPI_init({inst}, (DL_SPI_Config *) &{var}_config);", "",
              "    /* Configure Controller mode */", "    /*",
              "     * Set the bit rate clock divider to generate the serial output clock",
              "     *     outputBitRate = (spiInputClock) / ((1 + SCR) * 2)",
              f"     *     {cfg.cpuclk // 4} = ({cfg.cpuclk})/((1 + 1) * 2)", "     */",
              f"    DL_SPI_setBitRateSerialClockDivider({inst}, 1);",
              "    /* Set RX and TX FIFO threshold levels */",
              f"    DL_SPI_setFIFOThreshold({inst}, DL_SPI_RX_FIFO_LEVEL_1_2_FULL, DL_SPI_TX_FIFO_LEVEL_1_2_EMPTY);", "",
              "    /* Enable module */", f"    DL_SPI_enable({inst});", "}", ""]
    return lines


def _render_adc(cfg: _Config, index: int, channels: dict[int, _Pin]) -> list[str]:
    inst, var = f"ADC12_{index}_INST", f"gADC12_{index}"
    chans = sorted(channels)
    c = [f"/* ADC12_{index} Initialization */", f"static const DL_ADC12_ClockConfig {var}ClockConfig = {{",
         "    .clockSel       = DL_ADC12_CLOCK_SYSOSC,", "    .divideRatio    = DL_ADC12_CLOCK_DIVIDE_1,",
         f"    .freqRange      = DL_ADC12_CLOCK_FREQ_RANGE_{'20_TO_24' if cfg.cpuclk == 24_000_000 else '24_TO_32'},", "};",
         f"SYSCONFIG_WEAK void SYSCFG_DL_ADC12_{index}_init(void)", "{",
         f"    DL_ADC12_setClockConfig({inst}, (DL_ADC12_ClockConfig *) &{var}ClockConfig);"]
    # MSPM0C has a 10-bit ADC; the others reset to 12-bit single conversions.
    resolution = "10_BIT" if cfg.family.startswith("MSPM0C") else "12_BIT"
    if len(chans) > 1:
        c += [f"    DL_ADC12_initSeqSample({inst},",
              "        DL_ADC12_REPEAT_MODE_DISABLED, DL_ADC12_SAMPLING_SOURCE_AUTO, DL_ADC12_TRIG_SRC_SOFTWARE,",
              f"        DL_ADC12_SEQ_START_ADDR_00, DL_ADC12_SEQ_END_ADDR_{len(chans) - 1:02d}, DL_ADC12_SAMP_CONV_RES_{resolution},",
              "        DL_ADC12_SAMP_CONV_DATA_FORMAT_UNSIGNED);"]
    elif resolution != "12_BIT":
        c += [f"    DL_ADC12_initSingleSample({inst},",
              "        DL_ADC12_REPEAT_MODE_DISABLED, DL_ADC12_SAMPLING_SOURCE_AUTO, DL_ADC12_TRIG_SRC_SOFTWARE,",
              f"        DL_ADC12_SAMP_CONV_RES_{resolution}, DL_ADC12_SAMP_CONV_DATA_FORMAT_UNSIGNED);"]
    for mem, ch in enumerate(chans):
        c += [f"    DL_ADC12_configConversionMem({inst}, ADC12_{index}_ADCMEM_{mem},",
              f"        DL_ADC12_INPUT_CHAN_{ch}, DL_ADC12_REFERENCE_VOLTAGE_VDDA, DL_ADC12_SAMPLE_TIMER_SOURCE_SCOMP0, "
              "DL_ADC12_AVERAGING_MODE_DISABLED,",
              "        DL_ADC12_BURN_OUT_SOURCE_DISABLED, DL_ADC12_TRIGGER_MODE_AUTO_NEXT, DL_ADC12_WINDOWS_COMP_MODE_DISABLED);"]
    c += [f"    DL_ADC12_enableConversions({inst});", "}", ""]
    return c


_DAC_INIT = [
    "static const DL_DAC12_Config gDAC12Config = {",
    "    .outputEnable              = DL_DAC12_OUTPUT_ENABLED,",
    "    .resolution                = DL_DAC12_RESOLUTION_12BIT,",
    "    .representation            = DL_DAC12_REPRESENTATION_BINARY,",
    "    .voltageReferenceSource    = DL_DAC12_VREF_SOURCE_VDDA_VSSA,",
    "    .amplifierSetting          = DL_DAC12_AMP_OFF_TRISTATE,",
    "    .fifoEnable                = DL_DAC12_FIFO_DISABLED,",
    "    .fifoTriggerSource         = DL_DAC12_FIFO_TRIGGER_SAMPLETIMER,",
    "    .dmaTriggerEnable          = DL_DAC12_DMA_TRIGGER_DISABLED,",
    "    .dmaTriggerThreshold       = DL_DAC12_FIFO_THRESHOLD_ONE_QTR_EMPTY,",
    "    .sampleTimeGeneratorEnable = DL_DAC12_SAMPLETIMER_DISABLE,",
    "    .sampleRate                = DL_DAC12_SAMPLES_PER_SECOND_500,",
    "};",
    "SYSCONFIG_WEAK void SYSCFG_DL_DAC12_init(void)",
    "{",
    "    DL_DAC12_init(DAC0, (DL_DAC12_Config *) &gDAC12Config);",
    "    DL_DAC12_enable(DAC0);",
    "}",
    "",
]


def _render_mcan(index: int) -> list[str]:
    inst, var, ram = f"MCAN{index}_INST", f"gMCAN{index}", f"MCAN{index}_INST_MCAN_"
    return [
        f"static const DL_MCAN_ClockConfig {var}ClockConf = {{",
        "    .clockSel = DL_MCAN_FCLK_HFCLK,", "    .divider  = DL_MCAN_FCLK_DIV_1,", "};", "",
        f"static const DL_MCAN_InitParams {var}InitParams = {{",
        "    .fdMode            = true,", "    .brsEnable         = true,", "    .txpEnable         = false,",
        "    .efbi              = false,", "    .pxhddisable       = false,", "    .darEnable         = false,",
        "    .wkupReqEnable     = false,", "    .autoWkupEnable    = false,", "    .emulationEnable   = false,",
        "    .tdcEnable         = false,", "    .wdcPreload        = 255,",
        "    /* Transmitter Delay Compensation parameters. */",
        "    .tdcConfig.tdcf    = 10,", "    .tdcConfig.tdco    = 6,", "};", "",
        f"static const DL_MCAN_MsgRAMConfigParams {var}MsgRAMConfigParams = {{",
        f"    .flssa                = {ram}STD_ID_FILT_START_ADDR,",
        f"    .lss                  = {ram}STD_ID_FILTER_NUM,",
        f"    .flesa                = {ram}EXT_ID_FILT_START_ADDR,",
        f"    .lse                  = {ram}EXT_ID_FILTER_NUM,",
        f"    .txStartAddr          = {ram}TX_BUFF_START_ADDR,",
        f"    .txBufNum             = {ram}TX_BUFF_SIZE,",
        "    .txFIFOSize           = 0,", "    .txBufMode            = 0,",
        "    .txBufElemSize        = DL_MCAN_ELEM_SIZE_64BYTES,",
        f"    .txEventFIFOStartAddr = {ram}TX_EVENT_START_ADDR,",
        f"    .txEventFIFOSize      = {ram}TX_EVENT_SIZE,",
        "    .txEventFIFOWaterMark = 3,",
        f"    .rxFIFO0startAddr     = {ram}FIFO_0_START_ADDR,",
        f"    .rxFIFO0size          = {ram}FIFO_0_NUM,",
        "    .rxFIFO0waterMark     = 3,", "    .rxFIFO0OpMode        = 0,",
        f"    .rxFIFO1startAddr     = {ram}FIFO_1_START_ADDR,",
        f"    .rxFIFO1size          = {ram}FIFO_1_NUM,",
        "    .rxFIFO1waterMark     = 3,", "    .rxFIFO1OpMode        = 0,",
        f"    .rxBufStartAddr       = {ram}RX_BUFF_START_ADDR,",
        "    .rxBufElemSize        = DL_MCAN_ELEM_SIZE_64BYTES,",
        "    .rxFIFO0ElemSize      = DL_MCAN_ELEM_SIZE_64BYTES,",
        "    .rxFIFO1ElemSize      = DL_MCAN_ELEM_SIZE_64BYTES,", "};", "",
        f"/* {HFXT_FREQ_MHZ} MHz CAN clock: 250 kbit/s arbitration, 2 Mbit/s data phase */",
        f"static const DL_MCAN_BitTimingParams {var}BitTimes = {{",
        "    .nomRatePrescalar   = 0,", "    .nomTimeSeg1        = 138,", "    .nomTimeSeg2        = 19,",
        "    .nomSynchJumpWidth  = 19,", "    .dataRatePrescalar  = 0,", "    .dataTimeSeg1       = 16,",
        "    .dataTimeSeg2       = 1,", "    .dataSynchJumpWidth = 1,", "};", "",
        f"SYSCONFIG_WEAK void SYSCFG_DL_MCAN{index}_init(void)", "{",
        f"    DL_MCAN_RevisionId revid_MCAN{index};", "",
        f"    DL_MCAN_enableModuleClock({inst});",
        f"    DL_MCAN_setClockConfig({inst}, (DL_MCAN_ClockConfig *) &{var}ClockConf);",
        f"    DL_MCAN_getRevisionId({inst}, &revid_MCAN{index});",
        "    /* Wait for Memory initialization to be completed. */",
        f"    while (false == DL_MCAN_isMemInitDone({inst}));",
        "    /* Put MCAN in SW initialization mode. */",
        f"    DL_MCAN_setOpMode({inst}, DL_MCAN_OPERATION_MODE_SW_INIT);",
        f"    while (DL_MCAN_OPERATION_MODE_SW_INIT != DL_MCAN_getOpMode({inst}));",
        f"    DL_MCAN_init({inst}, (DL_MCAN_InitParams *) &{var}InitParams);",
        f"    DL_MCAN_setBitTime({inst}, (DL_MCAN_BitTimingParams *) &{var}BitTimes);",
        f"    DL_MCAN_msgRAMConfig({inst}, (DL_MCAN_MsgRAMConfigParams *) &{var}MsgRAMConfigParams);",
        f"    DL_MCAN_setExtIDAndMask({inst}, {ram}EXT_ID_AND_MASK);",
        "    /* Take MCAN out of the SW initialization mode */",
        f"    DL_MCAN_setOpMode({inst}, DL_MCAN_OPERATION_MODE_NORMAL);",
        f"    while (DL_MCAN_OPERATION_MODE_NORMAL != DL_MCAN_getOpMode({inst}));",
        "}", ""]


def _render_readme(cfg: _Config) -> str:
    lines = [
        f"# TI SysConfig project for {cfg.board_name}", "",
        f"Device {cfg.family}, package {cfg.package}.", "",
        f"- `{cfg.board_name}.syscfg`: open it in TI SysConfig (stand-alone, Code Composer Studio or the VS Code extension).",
        f"- `{SYSCONFIG_C}`, `{SYSCONFIG_H}`: DriverLib start-up code; call `SYSCFG_DL_init()` first thing in `main()`.", "",
        "Regenerate the C files after editing the configuration in SysConfig, or from the command line:", "",
        "```bash",
        f"<sysconfig>/sysconfig_cli.sh --product <mspm0_sdk>/.metadata/product.json --compiler gcc --output . {cfg.board_name}.syscfg",
        "```", "",
        "Defaults: 32 MHz SYSOSC; UART 115200 8N1; SPI controller, 8 MHz, mode 0; I2C controller, 100 kHz; "
        "PWM edge aligned, period 1000; ADC12 against VDDA.",
    ]
    if cfg.mcan:
        lines.append(f"CAN-FD: {HFXT_FREQ_MHZ} MHz HFXT crystal on PA5/PA6, 250 kbit/s arbitration, 2 Mbit/s data.")
    if cfg.warnings:
        lines += ["", "## Not exported", ""] + [f"- {w}" for w in cfg.warnings]
    return "\n".join(lines) + "\n"


# ── Entry point ───────────────────────────────────────────────────────

def with_board_options(target_options: Optional[dict], board) -> dict:
    """Add the board's device and package to ``target_options["ti-sysconfig"]``
    and ``target_options["baremetal"]`` (values already given win)."""
    options = dict(target_options or {})
    if board is not None:
        for target in (TARGET, "baremetal"):
            target_options_ = dict(options.get(target, {}))
            target_options_.setdefault("soc", getattr(board, "soc", "") or "")
            target_options_.setdefault("package", getattr(board, "package", "") or "")
            target_options_.setdefault("pin_count", str(len(getattr(board, "pins", []) or [])))
            options[target] = target_options_
    return options


def generate_ti_sysconfig(
    assignments: Iterable,
    board_name: str,
    soc: str,
    package: str,
    pin_count: int = 0,
) -> tuple[dict[str, str], dict[str, object]]:
    """Return (files, meta) for the ``ti-sysconfig`` target."""
    family = device_family(soc)
    if family is None:
        return {}, {"buildable": False,
                    "reason": f"TI SysConfig export supports MSPM0 devices only (board SoC: {soc or 'unknown'})"}
    ti_package = sysconfig_package(family, package, pin_count)
    if ti_package is None:
        known = ", ".join(_pinmux_data()[family]["packages"])
        return {}, {"buildable": False,
                    "reason": f"Package {package or '?'} is not one SysConfig knows for {family} ({known})"}
    cfg = _build_config(assignments, family, ti_package, board_name)
    files = {
        f"{board_name}.syscfg": _render_syscfg(cfg),
        SYSCONFIG_C: _render_source(cfg),
        SYSCONFIG_H: _render_header(cfg),
        "README.md": _render_readme(cfg),
    }
    return files, {"buildable": True, "device": family, "package": ti_package, "warnings": cfg.warnings}
