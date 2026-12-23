"""
Zephyr DTS overlay & prj.conf generator from pin configurator state.

Takes the current pin assignments and generates:
  1. A ``<board>.overlay``  – pinctrl nodes + peripheral enables
  2. A ``prj.conf`` fragment – Kconfig enables for used peripherals

Output is valid Zephyr DTS that can be dropped into any application folder.
"""

from __future__ import annotations

import json
import pathlib
import re
import textwrap
from dataclasses import dataclass, field
from typing import Optional

from .microchip_avr import arduino_pin_macros, arduino_profile
from .zephyr_family import RENDERERS, zephyr_family


@dataclass
class PinAssignment:
    """One pin ↔ function binding from the UI."""
    pin_name: str       # e.g. "PA10"
    pincm: int          # PINCMx index (1-based)
    function_id: int    # MSPM0_PIN_FUNCTION_x
    af_name: str        # e.g. "UART0_TX"
    peripheral: str     # e.g. "uart0"
    signal: str         # e.g. "tx"
    direction: str      # "in", "out", "io", "analog"
    zephyr_pinmux: str = ""
    custom_name: str = ""
    # Optional pin properties
    bias_pull_up: bool = False
    bias_pull_down: bool = False
    drive_open_drain: bool = False
    input_enable: bool = False

    @property
    def display_name(self) -> str:
        return self.custom_name.strip() or self.pin_name


@dataclass
class PeripheralConfig:
    """Peripheral enable state from the UI."""
    name: str           # e.g. "uart0"
    dts_node: str       # e.g. "&uart0"
    compatible: str     # e.g. "ti,mspm0-uart"
    enabled: bool = False
    core_id: str = ""


def text_map(value: object) -> dict[str, str]:
    """A table of texts out of a request; {} for anything else."""
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


@dataclass
class ExternalDeviceConfig:
    id: str
    display: str
    category: str = "device"
    bus: str = ""
    compatible: str = ""
    address: str = ""
    required_signals: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    notes: str = ""
    # what the board builder adds: the GPIO of each wired signal ({"DC": "gpiob 3"}), and the devicetree property of a
    # signal for parts out of the Zephyr catalogue ({"INT": "int-gpios"})
    wires: dict[str, str] = field(default_factory=dict)
    gpio_properties: dict[str, str] = field(default_factory=dict)
    # the pixels of a display, when they are not those of its usual module
    width: int = 0
    height: int = 0


@dataclass
class GeneratedOutput:
    overlay: str
    prj_conf: str
    targets: dict[str, dict[str, str]] = field(default_factory=dict)
    target_meta: dict[str, dict[str, object]] = field(default_factory=dict)


# ── Kconfig mapping ───────────────────────────────────────────────────

_KCONFIG_MAP = {
    "ti,mspm0-uart":      ["CONFIG_SERIAL=y", "CONFIG_UART_CONSOLE=y"],
    "ti,mspm0-spi":       ["CONFIG_SPI=y"],
    "ti,mspm0-i2c":       ["CONFIG_I2C=y"],
    "ti,mspm0-can":       ["CONFIG_CAN=y"],
    "ti,mspm0-gpio":      ["CONFIG_GPIO=y"],
    "ti,mspm0-timer":     ["CONFIG_COUNTER=y"],
    "ti,mspm0-timer-pwm": ["CONFIG_PWM=y"],
    "ti,mspm0-adc":       ["CONFIG_ADC=y"],
    "ti,mspm0-dac":       [],
    "ti,mspm0-comp":      [],
    # Current RP2040 compatibles used by Zephyr 4.4.x.
    "raspberrypi,pico-uart": ["CONFIG_SERIAL=y", "CONFIG_UART_CONSOLE=y"],
    "raspberrypi,pico-spi": ["CONFIG_SPI=y"],
    "raspberrypi,pico-i2c": ["CONFIG_I2C=y"],
    "raspberrypi,pico-pwm": ["CONFIG_PWM=y"],
    "raspberrypi,pico-adc": ["CONFIG_ADC=y"],
    "raspberrypi,pico-gpio-port": ["CONFIG_GPIO=y"],
    # Backward-compatible aliases for saved projects created by older releases.
    "raspberrypi,rp2040-uart": ["CONFIG_SERIAL=y", "CONFIG_UART_CONSOLE=y"],
    "raspberrypi,rp2040-spi": ["CONFIG_SPI=y"],
    "raspberrypi,rp2040-i2c": ["CONFIG_I2C=y"],
    "raspberrypi,rp2040-pwm": ["CONFIG_PWM=y"],
    "raspberrypi,rp2040-adc": ["CONFIG_ADC=y"],
    "raspberrypi,rp2040-gpio": ["CONFIG_GPIO=y"],
}

_DEVICE_KCONFIG_MAP = {
    "bosch,bme280": ["CONFIG_SENSOR=y", "CONFIG_BME280=y"],
    "st,lis2dh": ["CONFIG_SENSOR=y", "CONFIG_LIS2DH=y"],
    "solomon,ssd1306fb": ["CONFIG_DISPLAY=y", "CONFIG_SSD1306=y"],
    "sitronix,st7789v": ["CONFIG_DISPLAY=y", "CONFIG_ST7789V=y"],
}

_DEVICE_CATEGORY_KCONFIG = {
    "sensor": ["CONFIG_SENSOR=y"],
    "display": ["CONFIG_DISPLAY=y"],
}

_ARDUINO_DEVICE_SNIPPETS = {
    "bosch,bme280": [
        "  // Example: Adafruit_BME280 bme280;",
        "  // bme280.begin(0x76);",
    ],
    "solomon,ssd1306fb": [
        "  // Example: Adafruit_SSD1306 display(128, 64, &Wire);",
        "  // display.begin(SSD1306_SWITCHCAPVCC, 0x3C);",
    ],
    "sitronix,st7789v": [
        "  // Example: Adafruit_ST7789 display(TFT_CS, TFT_DC, TFT_RST);",
        "  // display.init(240, 320);",
    ],
}

# Exact build profiles are intentionally limited to physical boards for which the
# repository pin model matches a real Arduino/PlatformIO board definition. Generic
# MCU package definitions can still emit source, but need an explicit target mapping.
_BOARD_BUILD_PROFILES: dict[str, dict[str, dict[str, str]]] = {
    "rpi_pico": {
        "arduino": {
            "fqbn": "arduino:mbed_rp2040:pico",
        },
        "platformio": {
            "platform": "raspberrypi",
            "board": "pico",
            "framework": "arduino",
            "monitor_speed": "115200",
        },
    },
}

SUPPORTED_TARGETS = ("zephyr", "arduino", "platformio", "baremetal", "ti-sysconfig")


def _normalize_targets(targets: Optional[list[str]]) -> list[str]:
    requested = list(SUPPORTED_TARGETS) if targets is None else targets
    normalized: list[str] = []
    for raw in requested:
        target = str(raw).strip().lower()
        if not target:
            continue
        if target not in SUPPORTED_TARGETS:
            raise ValueError(
                f"Unsupported output target {raw!r}; supported targets: {', '.join(SUPPORTED_TARGETS)}"
            )
        if target not in normalized:
            normalized.append(target)
    if not normalized:
        raise ValueError("At least one output target is required")
    return normalized


def _target_profile(board_name: str, target: str, target_options: Optional[dict[str, dict[str, str]]]) -> dict[str, str]:
    profile = dict(_BOARD_BUILD_PROFILES.get(board_name, {}).get(target, {}) or arduino_profile(board_name, target))
    override = (target_options or {}).get(target, {})
    if isinstance(override, dict):
        for key, value in override.items():
            text = str(value).strip()
            if text:
                profile[str(key)] = text
    return profile


def _yaml_scalar(value: str) -> str:
    # FQBNs and profile identifiers are simple strings, but JSON quoting also gives
    # valid YAML and prevents ':' or '#' from changing the parsed value.
    import json
    return json.dumps(value)



def _sanitize_node_name(value: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_") or "device"


def _parse_address(address: str) -> Optional[int]:
    text = address.strip().lower()
    if not text:
        return None
    try:
        return int(text, 16) if text.startswith("0x") else int(text, 10)
    except ValueError:
        return None


def _bus_kind(bus: str) -> str:
    lowered = bus.lower()
    for prefix in ("i2c", "spi", "uart"):
        if lowered.startswith(prefix):
            return prefix
    return lowered


def _dts_comment_text(value: str) -> str:
    """Return a single-line string that is safe inside a DTS C comment."""
    return re.sub(r"\s+", " ", str(value)).replace("*/", "* /").strip()


# What Zephyr's driver of a part needs beside its bus: which signal is which GPIO property, required values, the node
# around it (mipi-dbi for displays, w1 for 1-Wire), Kconfig. The TypeScript backend has a copy (backend_ts/src/generated).
_DEVICE_DRIVERS: dict = json.loads((pathlib.Path(__file__).parent / "data" / "device_drivers.json").read_text(encoding="utf-8"))
_DEVICE_ALIASES = {"solomon,ssd1306fb": "solomon,ssd1306"}          # its name in older Zephyr releases


def _gpio_phandle(wire: str, flags: str) -> str:
    """``gpiob 3`` as ``<&gpiob 3 GPIO_ACTIVE_HIGH>``; "" for anything that is no GPIO."""
    match = re.fullmatch(r"(gpio[a-z0-9]*) (\d{1,3})", str(wire))
    if not match:
        return ""
    words = flags.split() or ["high"]
    active = "GPIO_ACTIVE_LOW" if words[0] == "low" else "GPIO_ACTIVE_HIGH"
    more = " | ".join([active, *words[1:]])
    return f"<&{match[1]} {int(match[2])} {f'({more})' if words[1:] else more}>"


def pixels(value) -> int:
    """A width or height out of a request: 0 when there is none."""
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return number if 8 <= number <= 4096 else 0


def _sized(props: list[str], width: int, height: int) -> list[str]:
    """The properties of a panel with this many pixels. The ILI9341 is 240 wide and 320 high; the other way round it is turned."""
    if not width or not height or not any(p.startswith("width = ") for p in props):
        return props
    changed = {"width": f"<{width}>", "height": f"<{height}>", "multiplex-ratio": f"<{height - 1}>", "rotation": "<90>" if width > height else "<0>"}
    return [f"{name} = {changed[name]};" if (name := p.split(" = ")[0]) in changed else p for p in props]


def _gpio_lines(gpios: dict, wires: dict[str, str]) -> list[str]:
    lines = []
    for signal, target in gpios.items():
        prop, _, flags = str(target).partition(" ")
        pin = _gpio_phandle(wires.get(signal, ""), flags)
        if pin and re.fullmatch(r"[a-z0-9,-]*gpios", prop):
            lines.append(f"{prop} = {pin};")
    return lines


def _generate_external_device_zephyr(devices: list[ExternalDeviceConfig]) -> tuple[list[str], set[str]]:
    blocks: list[str] = []
    kconfigs: set[str] = set()
    selects: dict[str, list[str]] = {}
    chosen = ""

    for device in devices:
        if "zephyr" not in device.frameworks or not device.compatible:
            continue
        compatible = _DEVICE_ALIASES.get(device.compatible, device.compatible)
        driver = _DEVICE_DRIVERS.get(compatible, {})
        parent = driver.get("parent")
        if not device.bus and not parent and not driver.get("root"):
            continue
        wires = {str(k).upper(): str(v) for k, v in device.wires.items()}
        if wires:
            needs = [*driver.get("needs", []), *(driver.get("spi_needs", []) if _bus_kind(device.bus) == "spi" else [])]
            missing = [signal for signal in needs if not _gpio_phandle(wires.get(signal, ""), "")]
            if missing:
                blocks.append(f"/* {_dts_comment_text(device.display)}: not written, {', '.join(missing)} not wired to a GPIO */\n")
                continue
        elif driver.get("needs") and not device.bus:
            continue                                    # nothing but pins, and none is known

        node_id = _sanitize_node_name(device.id)
        if not node_id[0].isalpha():
            node_id = f"part_{node_id}"
        compat_tail = _sanitize_node_name(compatible.split(",", 1)[-1])
        spi = _bus_kind(device.bus) == "spi"
        address_value = _parse_address(device.address)
        select = next((_gpio_phandle(wires[s], "low") for s in ("CS", "CSN", "CE", "NSS", "SS") if wires.get(s)), "") if spi else ""
        if select:                                      # its place in the bus's list of chip selects
            selects.setdefault(device.bus, []).append(select)
            address_value = len(selects[device.bus]) - 1
        elif spi and address_value is None:
            address_value = 0
        on_bus = bool(device.bus) and _bus_kind(device.bus) != "uart"
        lines = [f'compatible = "{compatible}";']
        if on_bus and address_value is not None:
            lines.append(f"reg = <0x{address_value:x}>;")
        if spi and not (parent and parent.get("spi_dev")):
            lines.append(f"spi-max-frequency = <{int(driver.get('mhz', 1)) * 1000000}>;")
        if device.display:
            lines.append(f"/* display: {_dts_comment_text(device.display)} */")
        if device.notes:
            lines.append(f"/* {_dts_comment_text(device.notes)} */")
        lines += _gpio_lines({**device.gpio_properties, **driver.get("gpios", {})}, wires)
        for prop, signals in driver.get("lists", {}).items():
            cells = [_gpio_phandle(wires.get(s, ""), "") or "<0>" for s in signals]
            lines.append(f"{prop} = {', '.join(cells)};")
        lines += _sized(driver.get("props", []), device.width, device.height)

        name = f"{compat_tail}@{address_value:x}" if on_bus and address_value is not None else node_id
        if parent:
            # the driver sits below a node of its own at the root
            around = [f'compatible = "{parent["compatible"]}";', *([f"spi-dev = <&{device.bus}>;"] if parent.get("spi_dev") else []),
                      *_gpio_lines(parent["gpios"], wires), *parent["lines"]]
            if driver.get("child"):                     # one key or LED: the child has no compatible of its own
                lines = lines[1:]
            elif not parent.get("spi_dev"):
                lines = [line for line in lines if not line.startswith("reg =")]
            inner = "".join(f"\t\t\t{line}\n" for line in lines)
            if not driver.get("child"):
                inner += "\t\t\tstatus = \"okay\";\n"
            blocks.append(f"/ {{\n\t{node_id}_{_sanitize_node_name(parent['compatible'].split(',')[-1])} {{\n" + "".join(f"\t\t{line}\n" for line in around)
                          + f"\n\t\t{node_id}: {name} {{\n{inner}\t\t}};\n\t}};\n}};\n")
        else:
            inner = "".join(f"\t\t{line}\n" for line in lines)
            where = "/" if driver.get("root") else f"&{device.bus}"
            blocks.append(f"{where} {{\n\t{node_id}: {name} {{\n{inner}\t\tstatus = \"okay\";\n\t}};\n}};\n")
        if wires and device.category == "display" and compatible != "hit,hd44780":
            chosen = chosen or node_id

        for line in _DEVICE_CATEGORY_KCONFIG.get(device.category, []) if compatible != "hit,hd44780" else []:
            kconfigs.add(line)
        for line in [*_DEVICE_KCONFIG_MAP.get(device.compatible, []), *driver.get("kconfig", [])]:
            kconfigs.add(line)
        if parent and parent.get("spi_dev"):
            kconfigs.add("CONFIG_MIPI_DBI=y")

    for bus, pins in selects.items():
        blocks.append(f"&{bus} {{\n\tcs-gpios = {', '.join(pins)};\n}};\n")
    if chosen:
        blocks.append(f"/ {{\n\tchosen {{\n\t\tzephyr,display = &{chosen};\n\t}};\n}};\n")
    return blocks, kconfigs


def _generate_external_device_arduino(devices: list[ExternalDeviceConfig]) -> tuple[list[str], list[str]]:
    include_lines: list[str] = []
    setup_lines: list[str] = []
    started_buses: set[str] = set()

    for device in devices:
        if "arduino" not in device.frameworks:
            continue

        kind = _bus_kind(device.bus)
        if kind == "i2c":
            if "#include <Wire.h>" not in include_lines:
                include_lines.append("#include <Wire.h>")
            if device.bus not in started_buses:
                setup_lines.append(f"  // {device.bus} for external devices")
                setup_lines.append("  Wire.begin();")
                started_buses.add(device.bus)
        elif kind == "spi":
            if "#include <SPI.h>" not in include_lines:
                include_lines.append("#include <SPI.h>")
            if device.bus not in started_buses:
                setup_lines.append(f"  // {device.bus} for external devices")
                setup_lines.append("  SPI.begin();")
                started_buses.add(device.bus)

        setup_lines.append(
            f"  // Device: {device.display} on {device.bus or 'unassigned bus'}"
            + (f" ({device.address})" if device.address else "")
        )
        if device.notes:
            setup_lines.append(f"  // {device.notes}")
        setup_lines.extend(_ARDUINO_DEVICE_SNIPPETS.get(device.compatible, _ARDUINO_DEVICE_SNIPPETS.get("solomon,ssd1306fb") if device.compatible == "solomon,ssd1306" else [
            f"  // Compatible: {device.compatible}",
        ]))

    return include_lines, setup_lines


def _function_macro(function_id: int) -> str:
    """Return the DTS macro name for a function id."""
    names = {
        0: "MSPM0_PIN_FUNCTION_ANALOG",
        1: "MSPM0_PIN_FUNCTION_GPIO",
    }
    return names.get(function_id, f"MSPM0_PIN_FUNCTION_{function_id}")


def _sanitize_symbol(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_") or "PIN"


def _pin_numeric_value(pin_name: str, fallback: int) -> int:
    match = re.search(r"(\d+)$", pin_name)
    if match:
        return int(match.group(1))
    return fallback


def _baremetal_mode(direction: str) -> str:
    if direction == "analog":
        return "PIN_MODE_ANALOG"
    if direction == "out":
        return "PIN_MODE_OUTPUT"
    return "PIN_MODE_INPUT"


def _arduino_mode(assignment: PinAssignment) -> str:
    if assignment.direction == "analog":
        return "INPUT"
    if assignment.direction == "out":
        return "OUTPUT"
    if assignment.bias_pull_up:
        return "INPUT_PULLUP"
    return "INPUT"


def _pinctrl_node_name(assignment: PinAssignment) -> str:
    """
    Generate a DTS node label like ``uart0_tx_pa10``.
    """
    periph = assignment.peripheral
    sig = assignment.signal
    pin = assignment.pin_name.lower()
    return f"{periph}_{sig}_{pin}"


def _is_rp2040_target(assignments: list[PinAssignment], board_name: str) -> bool:
    if board_name == "rpi_pico":
        return True
    return any(assignment.zephyr_pinmux.startswith(("UART", "I2C", "SPI", "PWM", "ADC", "PIO")) for assignment in assignments)


def _zephyr_pinmux_expr(assignment: PinAssignment, *, rp2040: bool = False) -> str:
    if assignment.zephyr_pinmux:
        expression = assignment.zephyr_pinmux.strip()
        if rp2040:
            # Zephyr's RP2040 pinctrl binding uses different spellings for a
            # few function families than the RP2040 datasheet / UI model.
            # Examples: UART0_TX_GP0 -> UART0_TX_P0,
            # PWM0_A_GP16 -> PWM_0A_P16, ADC0_GP26 -> ADC_CH0_P26.
            pwm = re.fullmatch(r"PWM(\d+)_([AB])_GP(\d+)", expression)
            if pwm:
                return f"PWM_{pwm.group(1)}{pwm.group(2)}_P{pwm.group(3)}"
            adc = re.fullmatch(r"ADC(\d+)_GP(\d+)", expression)
            if adc:
                return f"ADC_CH{adc.group(1)}_P{adc.group(2)}"
            expression = re.sub(r"_GP(?=\d+$)", "_P", expression)
        return expression
    return f"MSP_PINMUX({assignment.pincm},{_function_macro(assignment.function_id)})"


def _zephyr_header(
    assignments: list[PinAssignment], board_name: str, peripherals: list[PeripheralConfig], pinctrl_header: str = ""
) -> str:
    includes = []
    if pinctrl_header:
        includes.append(f"#include <zephyr/dt-bindings/pinctrl/{pinctrl_header}>")
    elif _is_rp2040_target(assignments, board_name):
        includes.append("#include <zephyr/dt-bindings/pinctrl/rpi-pico-rp2040-pinctrl.h>")
    else:
        includes.append("#include <zephyr/dt-bindings/pinctrl/mspm0-pinctrl.h>")

    if any(peripheral.enabled and peripheral.name.startswith("i2c") for peripheral in peripherals):
        includes.append("#include <zephyr/dt-bindings/i2c/i2c.h>")

    include_block = "\n".join(includes)
    return (
        f"/*\n"
        f" * Auto-generated DTS overlay for {board_name}\n"
        f" * Created by Zephyr Pin Configurator\n"
        f" *\n"
        f" * SPDX-License-Identifier: Apache-2.0\n"
        f" */\n\n"
        f"{include_block}\n\n"
    )

def _pin_properties(
    assignment: PinAssignment,
    *,
    indent: str,
    supports_drive_open_drain: bool = True,
) -> list[str]:
    props = [f"{indent}pinmux = <{{pinmux}}>;"]
    if assignment.input_enable or assignment.direction in ("in", "io"):
        props.append(f"{indent}input-enable;")
    if assignment.bias_pull_up:
        props.append(f"{indent}bias-pull-up;")
    if assignment.bias_pull_down:
        props.append(f"{indent}bias-pull-down;")
    # Zephyr's RP2040/Raspberry Pi Pico pinctrl binding does not expose the
    # generic drive-open-drain property.  Keep the internal assignment flag so
    # Arduino/bare-metal emitters can still see the intent, but do not write an
    # unsupported devicetree property into RP2040 overlays.
    if assignment.drive_open_drain and supports_drive_open_drain:
        props.append(f"{indent}drive-open-drain;")
    return props


def _generate_family_output(
    family: str,
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    external_devices: list[ExternalDeviceConfig],
    board_name: str,
) -> tuple[str, str, list[str]]:
    """Overlay, prj.conf and notes for the families in ``zephyr_family.RENDERERS``."""
    render, header = RENDERERS[family]
    enabled = {p.name: p for p in peripherals if p.enabled}
    nodes, blocks, kconfig, notes = render(assignments, enabled)
    overlay = _zephyr_header(assignments, board_name, peripherals, header)
    if notes:
        overlay += "/*\n * Not written:\n" + "".join(f" *   {_dts_comment_text(note)}\n" for note in notes) + " */\n\n"
    if nodes:
        overlay += "&pinctrl {\n" + "\n".join(nodes) + "};\n\n"
    device_blocks, device_kconfigs = _generate_external_device_zephyr(external_devices)
    overlay += "".join(block + "\n" for block in [*blocks, *device_blocks])
    lines = sorted({"CONFIG_CLOCK_CONTROL=y", *kconfig, *device_kconfigs})
    return overlay.rstrip() + "\n", "# Auto-generated by Zephyr Pin Configurator\n\n" + "\n".join(lines) + "\n", notes


def _generate_zephyr_output(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    external_devices: list[ExternalDeviceConfig],
    board_name: str,
) -> tuple[str, str]:
    periph_pins: dict[str, list[PinAssignment]] = {}
    for assignment in assignments:
        periph_pins.setdefault(assignment.peripheral, []).append(assignment)

    enabled_periphs = {peripheral.name: peripheral for peripheral in peripherals if peripheral.enabled}
    rp2040 = _is_rp2040_target(assignments, board_name)

    # Several logical UI peripherals may refer to one Zephyr device-tree node.
    # RP2040 PWM is the important example: eight slices are all configured via
    # the single &pwm controller. Grouping by dts_node prevents duplicate blocks
    # from repeatedly replacing pinctrl-0.
    node_groups: dict[str, list[PeripheralConfig]] = {}
    for pname, pconf in sorted(enabled_periphs.items()):
        if pname.startswith("gpio"):
            continue
        node_groups.setdefault(pconf.dts_node, []).append(pconf)

    pinctrl_nodes: list[str] = []
    pinctrl_state_labels: dict[str, str] = {}

    if rp2040:
        # Zephyr's RP2040 pinctrl binding requires a state node with group
        # children. Prefix all generated labels so they cannot collide with the
        # rpi_pico board's built-in uart0_default/i2c0_default/... labels.
        for dts_node, configs in sorted(node_groups.items()):
            pins = [
                assignment
                for pconf in configs
                for assignment in periph_pins.get(pconf.name, [])
            ]
            if not pins:
                continue
            node_id = _sanitize_node_name(dts_node.lstrip("&"))
            state_label = f"pcfg_{node_id}_default"
            for pconf in configs:
                pinctrl_state_labels[pconf.name] = state_label
            node = f"\t{state_label}: {state_label} {{\n"
            for group_index, assignment in enumerate(sorted(pins, key=lambda item: item.pincm), start=1):
                node += f"\t\tgroup{group_index} {{\n"
                if assignment.custom_name.strip():
                    node += f"\t\t\t/* {assignment.display_name} -> {assignment.pin_name} */\n"
                props = _pin_properties(
                    assignment,
                    indent="\t\t\t",
                    supports_drive_open_drain=False,
                )
                props[0] = props[0].format(pinmux=_zephyr_pinmux_expr(assignment, rp2040=True))
                node += "\n".join(props) + "\n"
                node += "\t\t};\n"
            node += "\t};\n"
            pinctrl_nodes.append(node)
    else:
        for assignment in sorted(assignments, key=lambda item: item.pincm):
            label = _pinctrl_node_name(assignment)
            props = _pin_properties(assignment, indent="\t\t")
            props[0] = props[0].format(pinmux=_zephyr_pinmux_expr(assignment))
            node = f"\t{label}: {label} {{\n"
            if assignment.custom_name.strip():
                node += f"\t\t/* {assignment.display_name} -> {assignment.pin_name} */\n"
            node += "\n".join(props) + "\n"
            node += "\t};\n"
            pinctrl_nodes.append(node)

    periph_blocks: list[str] = []

    # Enable GPIO nodes once even if multiple logical entries point to one node.
    gpio_nodes: dict[str, list[PeripheralConfig]] = {}
    for pname, pconf in sorted(enabled_periphs.items()):
        if pname.startswith("gpio"):
            gpio_nodes.setdefault(pconf.dts_node, []).append(pconf)
    for dts_node, configs in sorted(gpio_nodes.items()):
        core_ids = sorted({p.core_id for p in configs if p.core_id})
        core_comment = f"\t/* assigned-core: {', '.join(core_ids)} */\n" if core_ids else ""
        periph_blocks.append(f"{dts_node} {{\n{core_comment}\tstatus = \"okay\";\n}};\n")

    no_pin_required = {"adc0", "dac0", "comp0", "comp1"}
    for dts_node, configs in sorted(node_groups.items()):
        names = [pconf.name for pconf in configs]
        pins_for = [
            assignment
            for pname in names
            for assignment in periph_pins.get(pname, [])
        ]
        if not pins_for and not any(name in no_pin_required for name in names):
            continue

        block = f"{dts_node} {{\n"
        core_ids = sorted({p.core_id for p in configs if p.core_id})
        if core_ids:
            block += f"\t/* assigned-core: {', '.join(core_ids)} */\n"
        block += '\tstatus = "okay";\n'

        if pins_for:
            if rp2040:
                state_label = next((pinctrl_state_labels.get(name) for name in names if pinctrl_state_labels.get(name)), None)
                if state_label:
                    block += f"\tpinctrl-0 = <&{state_label}>;\n"
                    block += '\tpinctrl-names = "default";\n'
            else:
                labels = " ".join(
                    f"&{_pinctrl_node_name(assignment)}"
                    for assignment in sorted(pins_for, key=lambda item: item.pincm)
                )
                block += f"\tpinctrl-0 = <{labels}>;\n"
                block += '\tpinctrl-names = "default";\n'

        if any(name.startswith("uart") for name in names):
            block += "\tcurrent-speed = <115200>;\n"
        if any(name.startswith("i2c") for name in names):
            block += "\tclock-frequency = <I2C_BITRATE_STANDARD>;\n"

        block += "};\n"
        periph_blocks.append(block)

    overlay = _zephyr_header(assignments, board_name, peripherals)

    if pinctrl_nodes:
        overlay += "&pinctrl {\n"
        overlay += "\n".join(pinctrl_nodes)
        overlay += "};\n\n"

    for block in periph_blocks:
        overlay += block + "\n"

    device_blocks, device_kconfigs = _generate_external_device_zephyr(external_devices)
    for block in device_blocks:
        overlay += block + "\n"

    kconfigs: set[str] = {"CONFIG_CLOCK_CONTROL=y"}
    for pconf in peripherals:
        if pconf.enabled:
            for line in _KCONFIG_MAP.get(pconf.compatible, []):
                kconfigs.add(line)
    kconfigs.update(device_kconfigs)

    prj_conf = "# Auto-generated by Zephyr Pin Configurator\n\n"
    prj_conf += "\n".join(sorted(kconfigs)) + "\n"
    return overlay.rstrip() + "\n", prj_conf

def _arduino_sources(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    external_devices: list[ExternalDeviceConfig],
    board_name: str,
) -> tuple[str, str]:
    constants: list[str] = []
    setup_lines: list[str] = []
    periph_cores = {peripheral.name: peripheral.core_id for peripheral in peripherals if peripheral.core_id}
    avr_pins = arduino_pin_macros(board_name, [assignment.pin_name for assignment in assignments])
    if avr_pins:
        constants += ["// Pin numbers of the official Arduino core; other cores define PIN_Pxn themselves.", *avr_pins, ""]

    for index, assignment in enumerate(sorted(assignments, key=lambda item: item.pincm), start=1):
        symbol = f"PIN_{_sanitize_symbol(assignment.peripheral)}_{_sanitize_symbol(assignment.signal)}"
        # AVR: pin numbers depend on the core, so name the port pin (PB5 is D13 on an Uno)
        if avr_pins is None:
            pin_value = _pin_numeric_value(assignment.pin_name, index)
        else:       # analog-only inputs are A6/A7
            pin_value = f"A{assignment.pin_name[3:]}" if assignment.pin_name.startswith("ADC") else f"PIN_{assignment.pin_name}"
        alias_comment = f" // {assignment.display_name} -> {assignment.pin_name}" if assignment.custom_name.strip() else ""
        constants.append(f"constexpr uint8_t {symbol} = {pin_value};{alias_comment}")
        if assignment.peripheral in periph_cores:
            setup_lines.append(f"  // {assignment.peripheral} owned by {periph_cores[assignment.peripheral]}")
        if assignment.custom_name.strip():
            setup_lines.append(f"  // {assignment.display_name} uses physical pin {assignment.pin_name}")
        setup_lines.append(f"  pinMode({symbol}, {_arduino_mode(assignment)});")

    include_lines, device_setup_lines = _generate_external_device_arduino(external_devices)

    header = textwrap.dedent("""\
        #pragma once
        #include <Arduino.h>

    """) + "\n".join(constants) + ("\n" if constants else "")

    sketch = textwrap.dedent(f"""\
        #include "pin_config.h"
        {chr(10).join(include_lines)}

        // Auto-generated Arduino pin map for {board_name}
        void setup() {{
    """)
    combined_setup = setup_lines + device_setup_lines
    sketch += "\n".join(combined_setup) if combined_setup else "  // No assigned pins"
    sketch += textwrap.dedent("""
        }

        void loop() {
        }
    """)
    return header, sketch


def _generate_arduino_output(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    external_devices: list[ExternalDeviceConfig],
    board_name: str,
    profile: dict[str, str],
) -> dict[str, str]:
    header, sketch = _arduino_sources(assignments, peripherals, external_devices, board_name)
    files = {
        "pin_config.h": header,
        f"{board_name}.ino": sketch,
    }
    fqbn = profile.get("fqbn", "").strip()
    if fqbn:
        files["sketch.yaml"] = f"default_fqbn: {_yaml_scalar(fqbn)}\n"
        files["README.generated.md"] = (
            "# Generated Arduino project\n\n"
            f"Board FQBN: `{fqbn}`\n\n"
            "Compile from this sketch directory with:\n\n"
            "```sh\narduino-cli compile .\n```\n"
        )
    else:
        files["TARGET_MAPPING_REQUIRED.md"] = (
            "# Arduino board mapping required\n\n"
            "The pin source was generated, but this MCU/package definition is not mapped to an exact Arduino board. "
            "Pass `target_options.arduino.fqbn` to `/api/generate` or select a physical board mapping before compiling.\n"
        )
    return files


def _generate_platformio_output(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    external_devices: list[ExternalDeviceConfig],
    board_name: str,
    profile: dict[str, str],
) -> dict[str, str]:
    header, sketch = _arduino_sources(assignments, peripherals, external_devices, board_name)
    main_cpp = sketch
    files: dict[str, str] = {
        "include/pin_config.h": header,
        "src/main.cpp": main_cpp,
    }

    platform = profile.get("platform", "").strip()
    board = profile.get("board", "").strip()
    framework = profile.get("framework", "arduino").strip() or "arduino"
    if platform and board:
        env_name = _sanitize_node_name(profile.get("environment", board_name))
        ini = (
            "; Auto-generated by Pin Configurator\n"
            "[platformio]\n"
            f"default_envs = {env_name}\n\n"
            f"[env:{env_name}]\n"
            f"platform = {platform}\n"
            f"board = {board}\n"
            f"framework = {framework}\n"
        )
        monitor_speed = profile.get("monitor_speed", "").strip()
        if monitor_speed:
            ini += f"monitor_speed = {monitor_speed}\n"
        files["platformio.ini"] = ini
        files["README.generated.md"] = (
            "# Generated PlatformIO project\n\n"
            f"Environment: `{env_name}`  \n"
            f"Platform: `{platform}`  \n"
            f"Board: `{board}`  \n"
            f"Framework: `{framework}`\n\n"
            "Compile from this directory with:\n\n"
            "```sh\npio run\n```\n"
        )
    else:
        files["platformio.ini.example"] = (
            "; Fill in the exact physical board mapping, then rename this file to platformio.ini.\n"
            "[env:generated]\n"
            "platform = <platform-id>\n"
            "board = <board-id>\n"
            f"framework = {framework}\n"
        )
        files["TARGET_MAPPING_REQUIRED.md"] = (
            "# PlatformIO board mapping required\n\n"
            "The source tree is complete, but PlatformIO requires an exact physical board ID. "
            "Pass `target_options.platformio.platform` and `target_options.platformio.board` to `/api/generate` "
            "for generic MCU/package definitions.\n"
        )
    return files


def _generate_baremetal_output(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    board_name: str,
) -> dict[str, str]:
    entries: list[str] = []
    comments: list[str] = []
    periph_cores = {peripheral.name: peripheral.core_id for peripheral in peripherals if peripheral.core_id}

    for index, assignment in enumerate(sorted(assignments, key=lambda item: item.pincm), start=1):
        pin_value = _pin_numeric_value(assignment.pin_name, index)
        entries.append(
            f'  {{ "{assignment.pin_name}", {pin_value}, {_baremetal_mode(assignment.direction)} }},'
        )
        if assignment.peripheral in periph_cores:
            comments.append(f"  /* {assignment.peripheral} owned by {periph_cores[assignment.peripheral]} */")
        comments.append(
            f"  /* {assignment.peripheral}.{assignment.signal} -> {assignment.display_name} ({assignment.pin_name}) */"
        )

    header = textwrap.dedent("""\
        #pragma once

        typedef enum {
          PIN_MODE_INPUT,
          PIN_MODE_OUTPUT,
          PIN_MODE_ANALOG,
        } pin_mode_t;

        typedef struct {
          const char *name;
          unsigned int pin;
          pin_mode_t mode;
        } pin_config_entry_t;

        void pin_config_apply(void);
    """)

    source = textwrap.dedent(f"""\
        #include "pin_config.h"

        static const pin_config_entry_t board_pin_config[] = {{
    """)
    source += "\n".join(entries) if entries else "  { 0, 0, PIN_MODE_INPUT },"
    source += textwrap.dedent("""
        };

        void pin_config_apply(void) {
    """)
    source += "\n".join(comments) if comments else "  /* No assigned pins */"
    source += (
        "\n\n"
        "  (void)board_pin_config;\n"
        f"  /* Add MCU-specific register writes for {board_name} here. */\n"
        "}\n"
    )
    return {
        "pin_config.h": header,
        "pin_config.c": source,
    }


def generate(
    assignments: list[PinAssignment],
    peripherals: list[PeripheralConfig],
    board_name: str = "custom_board",
    targets: Optional[list[str]] = None,
    external_devices: Optional[list[ExternalDeviceConfig]] = None,
    target_options: Optional[dict[str, dict[str, str]]] = None,
) -> GeneratedOutput:
    """
    Generate a Zephyr DTS overlay and prj.conf fragment.

    Parameters
    ----------
    assignments : list[PinAssignment]
        All pins that the user has assigned to a function.
    peripherals : list[PeripheralConfig]
        Peripheral enable / disable state.
    board_name : str
        Used in the comment header.

    Returns
    -------
    GeneratedOutput
        .overlay and .prj_conf as strings.
    """

    from .microchip_avr import part_of_board as avr_part

    requested_targets = _normalize_targets(targets)

    device_configs = external_devices or []
    soc = next((o["soc"] for o in (target_options or {}).values() if isinstance(o, dict) and o.get("soc")), "")
    family, no_zephyr = zephyr_family(board_name, soc, assignments, peripherals)
    zephyr_notes: list[str] = []
    if avr_part(board_name):
        family, no_zephyr = "", "Zephyr has no AVR (8-bit) port; use the baremetal, arduino or platformio target"
    if no_zephyr:
        # no files: an overlay in another family's words would only mislead
        overlay, prj_conf = f"/* {_dts_comment_text(no_zephyr)} */\n", f"# {no_zephyr}\n"
    elif family in RENDERERS:
        overlay, prj_conf, zephyr_notes = _generate_family_output(
            family, assignments, peripherals, device_configs, board_name)
    else:
        overlay, prj_conf = _generate_zephyr_output(assignments, peripherals, device_configs, board_name)
    generated_targets: dict[str, dict[str, str]] = {}
    target_meta: dict[str, dict[str, object]] = {}

    if "zephyr" in requested_targets:
        if no_zephyr:
            generated_targets["zephyr"] = {}
            target_meta["zephyr"] = {"buildable": False, "reason": no_zephyr}
        else:
            generated_targets["zephyr"] = {
                f"{board_name}.overlay": overlay,
                "prj.conf": prj_conf,
            }
            target_meta["zephyr"] = {"buildable": True}
            if zephyr_notes:
                target_meta["zephyr"]["warnings"] = zephyr_notes

    if "arduino" in requested_targets:
        arduino_profile = _target_profile(board_name, "arduino", target_options)
        generated_targets["arduino"] = _generate_arduino_output(
            assignments, peripherals, device_configs, board_name, arduino_profile
        )
        target_meta["arduino"] = {
            "buildable": bool(arduino_profile.get("fqbn")),
            "fqbn": arduino_profile.get("fqbn", ""),
        }

    if "platformio" in requested_targets:
        platformio_profile = _target_profile(board_name, "platformio", target_options)
        generated_targets["platformio"] = _generate_platformio_output(
            assignments, peripherals, device_configs, board_name, platformio_profile
        )
        target_meta["platformio"] = {
            "buildable": bool(platformio_profile.get("platform") and platformio_profile.get("board")),
            "platform": platformio_profile.get("platform", ""),
            "board": platformio_profile.get("board", ""),
            "framework": platformio_profile.get("framework", "arduino"),
        }

    if "baremetal" in requested_targets:
        from .baremetal_codegen import generate_baremetal

        vendor = generate_baremetal(assignments, board_name, (target_options or {}).get("baremetal", {}))
        if vendor is not None:
            generated_targets["baremetal"], target_meta["baremetal"] = vendor
        else:
            generated_targets["baremetal"] = _generate_baremetal_output(assignments, peripherals, board_name)
            target_meta["baremetal"] = {
                "buildable": False,
                "reason": "No vendor-SDK generator for this board; MCU-specific startup/register glue is required",
            }

    if "ti-sysconfig" in requested_targets:
        from .ti_sysconfig import generate_ti_sysconfig

        ti_options = (target_options or {}).get("ti-sysconfig", {})
        files, meta = generate_ti_sysconfig(
            assignments,
            board_name,
            soc=ti_options.get("soc", ""),
            package=ti_options.get("package", ""),
            pin_count=int(ti_options.get("pin_count") or 0),
        )
        generated_targets["ti-sysconfig"] = files
        target_meta["ti-sysconfig"] = meta

    return GeneratedOutput(
        overlay=overlay,
        prj_conf=prj_conf,
        targets=generated_targets,
        target_meta=target_meta,
    )
