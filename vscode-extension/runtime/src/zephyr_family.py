# SPDX-License-Identifier: Apache-2.0
"""Zephyr pin control for STM32 and nRF, and the check which family a board belongs to.

The pin control nodes of Zephyr are written differently for every vendor. ``dts_generator`` writes MSPM0 and
RP2040; this module writes STM32 (``st,stm32-pinctrl``) and Nordic (``nordic,nrf-pinctrl``) and names the families
nothing is written for: a wrong overlay is worse than none. ``backend_ts/src/zephyr_family.ts`` is its twin.
"""

from __future__ import annotations

import re

MSPM0, RP2040, STM32, NRF = "mspm0", "rp2040", "stm32", "nrf"

# STM32 families with another pin control than st,stm32-pinctrl
_STM32_OTHER = ("stm32f1", "stm32n6", "stm32mp")


def _clean(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def zephyr_family(board_name: str, soc: str, assignments, peripherals) -> tuple[str, str]:
    """``(family, "")`` or ``("", reason)``."""
    for text in (_clean(soc), re.sub(r"^lp", "", _clean(board_name))):
        if text.startswith(("rp2040", "rpipico")):
            return RP2040, ""
        if text.startswith("mspm0"):
            return MSPM0, ""
        if text.startswith(_STM32_OTHER):
            return "", f"No Zephyr pin control generator for {soc or board_name}: its pin control differs from the other STM32 families"
        if text.startswith("stm32"):
            return STM32, ""
        if text.startswith(("nrf51", "nrf52", "nrf53", "nrf54l", "nrf91")):
            return NRF, ""
    # a board definition of the user's own: what its parts say
    compatibles = [p.compatible for p in peripherals if p.compatible]
    for prefix, family in (("ti,mspm0", MSPM0), ("raspberrypi,", RP2040), ("st,stm32", STM32), ("nordic,", NRF)):
        if any(c.startswith(prefix) for c in compatibles):
            return family, ""
    muxes = [a.zephyr_pinmux.strip() for a in assignments if a.zephyr_pinmux]
    for prefix, family in (("MSP_PINMUX", MSPM0), ("STM32_PINMUX", STM32), ("NRF_PSEL", NRF)):
        if any(m.startswith(prefix) for m in muxes):
            return family, ""
    if any(m.startswith(("UART", "I2C", "SPI", "PWM", "ADC", "PIO")) for m in muxes):
        return RP2040, ""
    if not assignments:
        return MSPM0, ""        # nothing to write for any family
    return "", f"No Zephyr pin control generator for {soc or board_name}: supported are STM32, nRF, MSPM0 and RP2040"


def _label(*parts: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", "_".join(p for p in parts if p).lower()).strip("_")


def _node(ref: str, lines: list[str], core: str = "") -> str:
    body = ([f"/* assigned-core: {core} */"] if core else []) + lines
    return f"{ref} {{\n" + "".join(f"\t{line}\n" if line else "\n" for line in body) + "};\n"


def _name_comment(a, indent: str) -> str:
    return f"{indent}/* {a.display_name} -> {a.pin_name} */\n" if a.custom_name.strip() else ""


# ── STM32 ───────────────────────────────────────────────────────────────

def _stm32_target(name: str) -> tuple[str, str, str, str] | None:
    """Peripheral of the board file -> (devicetree reference, kind, property line, Kconfig)."""
    for pattern, kind, extra, kconfig in (
            (r"(?:lp)?us?art\d+", "uart", "current-speed = <115200>;", "CONFIG_SERIAL=y"),
            (r"i2c\d+", "i2c", "clock-frequency = <I2C_BITRATE_STANDARD>;", "CONFIG_I2C=y"),
            (r"spi\d+", "spi", "", "CONFIG_SPI=y"),
            (r"(?:fd)?can\d+", "can", "", "CONFIG_CAN=y"),
            (r"adc\d+", "adc", "", "CONFIG_ADC=y")):
        if re.fullmatch(pattern, name):
            return f"&{name}", kind, extra, kconfig
    if m := re.fullmatch(r"tim(\d+)", name):
        return f"&timers{m[1]}", "pwm", "", "CONFIG_PWM=y"
    if name in ("otg", "usb"):
        return "&usbotg_fs", "usb", "", ""
    return None


_STM32_SIGNALS = {
    "uart": r"tx|rx|rts(_de)?|cts|ck|de", "i2c": r"scl|sda|smba", "spi": r"sck|miso|mosi|nss", "can": r"tx|rx",
    "adc": r".*", "pwm": r"ch\d+n?", "usb": r"fs_d[mp]|fs_id|fs_sof",
}


def stm32_overlay(assignments, enabled) -> tuple[list[str], list[str], set[str], list[str]]:
    """Pin nodes, peripheral blocks, Kconfig lines and notes about what was left out."""
    nodes: dict[str, str] = {}
    blocks: list[str] = []
    kconfig: set[str] = set()
    notes: list[str] = []
    by_periph: dict[str, list] = {}
    for a in sorted(assignments, key=lambda a: (a.peripheral, a.signal, a.pin_name)):
        if not a.peripheral.startswith("gpio"):
            by_periph.setdefault(a.peripheral, []).append(a)

    for name, pins in sorted(by_periph.items()):
        target = _stm32_target(name)
        if target is None:
            notes.append(f"{name}: no devicetree node is written for this peripheral ({', '.join(a.pin_name for a in pins)})")
            continue
        ref, kind, extra, kconf = target
        labels = []
        for a in pins:
            port = re.fullmatch(r"P([A-KZ])(\d{1,2})", a.pin_name.upper())
            analog = a.direction == "analog" or kind == "adc"
            if not re.fullmatch(_STM32_SIGNALS[kind], a.signal.lower()):
                notes.append(f"{a.af_name or name} on {a.pin_name}: signal not used by the {kind} driver")
                continue
            if not port or not (analog or 0 <= a.function_id <= 15):
                notes.append(f"{a.af_name or name} on {a.pin_name}: no alternate function number in the board data")
                continue
            label = _label(name, a.signal, a.pin_name)
            mode = "ANALOG" if analog else f"AF{a.function_id}"
            text = f"\t{label}: {label} {{\n" + _name_comment(a, "\t\t")
            text += f"\t\tpinmux = <STM32_PINMUX('{port[1]}', {int(port[2])}, {mode})>;\n"
            if a.bias_pull_up or (kind == "i2c" and not a.bias_pull_down):
                text += "\t\tbias-pull-up;\n"
            if a.bias_pull_down:
                text += "\t\tbias-pull-down;\n"
            if a.drive_open_drain or kind == "i2c":
                text += "\t\tdrive-open-drain;\n"
            nodes[label] = text + "\t};\n"
            labels.append(f"&{label}")
        periph = enabled.get(name)
        if periph is None or not labels:
            continue
        control = [f"pinctrl-0 = <{' '.join(labels)}>;", 'pinctrl-names = "default";', 'status = "okay";']
        if kind == "pwm":
            lines = ['status = "okay";', "", "pwm {", *(f"\t{line}" for line in control), "};"]
        else:
            lines = control + ([extra] if extra else [])
        if kind == "adc":
            notes.append(f"{name}: some STM32 families also need st,adc-clock-source and st,adc-prescaler")
        blocks.append(_node(ref, lines, periph.core_id))
        if kconf:
            kconfig.add(kconf)
    if any(p.startswith("gpio") for p in enabled):
        kconfig.add("CONFIG_GPIO=y")
    return list(nodes.values()), blocks, kconfig, notes


# ── nRF ─────────────────────────────────────────────────────────────────

def _nrf_function(name: str, signal: str) -> tuple[str, str] | None:
    """(devicetree reference, NRF_FUN name)."""
    s = signal.lower()
    m = re.fullmatch(r"(uarte?|i2c|twim?|spim?|pwm|qspi|pdm)(\d*)", name)
    if not m:
        return None
    kind, index = m[1].rstrip("e") if m[1] == "uarte" else m[1], m[2]
    if kind == "uart" and s in ("tx", "rx", "rts", "cts"):
        return f"&uart{index}", f"UART_{s.upper()}"
    if kind in ("i2c", "twi", "twim") and s in ("scl", "sda"):
        return f"&i2c{index}", f"TWIM_{s.upper()}"
    if kind in ("spi", "spim") and s in ("sck", "mosi", "miso"):
        return f"&spi{index}", f"SPIM_{s.upper()}"
    if kind == "pwm" and (ch := re.fullmatch(r"(?:out|ch)?([0-3])", s)):
        return f"&pwm{index}", f"PWM_OUT{ch[1]}"
    if kind == "qspi" and re.fullmatch(r"sck|csn|io[0-3]", s):
        return "&qspi", f"QSPI_{s.upper()}"
    if kind == "pdm" and s in ("clk", "din"):
        return f"&pdm{index}", f"PDM_{s.upper()}"
    return None


_NRF_KCONFIG = {"uart": "CONFIG_SERIAL=y", "i2c": "CONFIG_I2C=y", "spi": "CONFIG_SPI=y", "pwm": "CONFIG_PWM=y"}


def nrf_overlay(assignments, enabled) -> tuple[list[str], list[str], set[str], list[str]]:
    nodes: list[str] = []
    blocks: list[str] = []
    kconfig: set[str] = set()
    notes: list[str] = []
    groups: dict[str, list[tuple]] = {}
    cores: dict[str, str] = {}
    for a in sorted(assignments, key=lambda a: (a.peripheral, a.signal, a.pin_name)):
        if a.peripheral.startswith("gpio"):
            continue
        function = _nrf_function(a.peripheral, a.signal)
        port = re.fullmatch(r"P(\d)[._]?(\d{2})", a.pin_name.upper().split("/")[0])
        if function is None or port is None:
            notes.append(f"{a.af_name or a.peripheral} on {a.pin_name}: no pin control function for it")
            continue
        groups.setdefault(function[0], []).append((a, f"NRF_PSEL({function[1]}, {int(port[1])}, {int(port[2])})"))
        if a.peripheral in enabled:
            cores[function[0]] = enabled[a.peripheral].core_id
    for ref, pins in sorted(groups.items()):
        base = f"pcfg_{ref[1:]}"
        for state in ("default", "sleep"):
            text = f"\t{base}_{state}: {base}_{state} {{\n"
            for i, (a, psel) in enumerate(pins, start=1):
                text += f"\t\tgroup{i} {{\n" + _name_comment(a, "\t\t\t") + f"\t\t\tpsels = <{psel}>;\n"
                if a.bias_pull_up:
                    text += "\t\t\tbias-pull-up;\n"
                if a.bias_pull_down:
                    text += "\t\t\tbias-pull-down;\n"
                if state == "sleep":
                    text += "\t\t\tlow-power-enable;\n"
                text += "\t\t};\n"
            nodes.append(text + "\t};\n")
        if ref not in cores:
            continue
        kind = re.sub(r"\d+$", "", ref[1:])
        lines = [f"pinctrl-0 = <&{base}_default>;", f"pinctrl-1 = <&{base}_sleep>;", 'pinctrl-names = "default", "sleep";', 'status = "okay";']
        if kind == "uart":
            lines.append("current-speed = <115200>;")
        if kind == "i2c":
            lines.append("clock-frequency = <I2C_BITRATE_STANDARD>;")
        blocks.append(_node(ref, lines, cores[ref]))
        if kind in _NRF_KCONFIG:
            kconfig.add(_NRF_KCONFIG[kind])
    for index in {ref[4:] for ref in cores if ref.startswith("&i2c")} & {ref[4:] for ref in cores if ref.startswith("&spi")}:
        if index in ("0", "1"):
            notes.append(f"i2c{index} and spi{index} are one hardware block on nRF52: only one of them can be on")
    if any(p.startswith("gpio") for p in enabled):
        kconfig.add("CONFIG_GPIO=y")
    return nodes, blocks, kconfig, notes


RENDERERS = {STM32: (stm32_overlay, "stm32-pinctrl.h"), NRF: (nrf_overlay, "nrf-pinctrl.h")}
