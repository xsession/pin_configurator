# SPDX-License-Identifier: Apache-2.0
"""Overlays for STM32, nRF and MSPM0: their text, and Zephyr's own devicetree parser on the real chip files.

The second part needs a Zephyr tree in ZEPHYR_BASE, a C preprocessor and PyYAML; it is skipped without them.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from src.clock_registry import generate_clock_config, get_all_clock_trees
from src.dts_generator import ExternalDeviceConfig, PeripheralConfig, PinAssignment, generate

ZEPHYR = pathlib.Path(os.environ.get("ZEPHYR_BASE", "/nonexistent"))


def pin(name, af, periph, signal, direction="io", mux="", pincm=1):
    return PinAssignment(pin_name=name, pincm=pincm, function_id=af, af_name=f"{periph}_{signal}".upper(), peripheral=periph,
                         signal=signal, direction=direction, zephyr_pinmux=mux)


def on(*names):
    return [PeripheralConfig(name=n, dts_node=f"&{n}", compatible="", enabled=True) for n in names]


STM32 = ([pin("PA2", 7, "usart2", "tx", "out"), pin("PA3", 7, "usart2", "rx", "in"), pin("PB8", 4, "i2c1", "scl"),
          pin("PB9", 4, "i2c1", "sda"), pin("PA5", 5, "spi1", "sck"), pin("PA6", 5, "spi1", "miso", "in"),
          pin("PA7", 5, "spi1", "mosi", "out"), pin("PB6", 2, "tim4", "ch1", "out"), pin("PC13", 1, "gpioc", "13", "out")],
         on("usart2", "i2c1", "spi1", "tim4", "gpioc"))
NRF = ([pin("P0.06", -1, "uart0", "tx", "out"), pin("P1.08", -1, "uart0", "rx", "in"), pin("P0.26", -1, "i2c0", "sda"),
        pin("P0.27", -1, "i2c0", "scl"), pin("P0.13", -1, "pwm0", "out0", "out")], on("uart0", "i2c0", "pwm0"))


def zephyr(case, board, soc=""):
    out = generate(*case, board, targets=["zephyr"], target_options={"baremetal": {"soc": soc}} if soc else None)
    return out, out.target_meta["zephyr"]


def test_stm32_overlay_uses_the_stm32_pin_control():
    out, meta = zephyr(STM32, "lp_stm32l476")
    assert meta == {"buildable": True}
    assert "stm32-pinctrl.h" in out.overlay and "MSPM0" not in out.overlay.upper() and "input-enable" not in out.overlay
    assert "pinmux = <STM32_PINMUX('A', 2, AF7)>;" in out.overlay
    assert "&timers4 {" in out.overlay and "gpioc_13" not in out.overlay
    assert {"CONFIG_SERIAL=y", "CONFIG_I2C=y", "CONFIG_SPI=y", "CONFIG_PWM=y", "CONFIG_GPIO=y"} <= set(out.prj_conf.split("\n"))


def test_nrf_overlay_uses_the_nordic_pin_control():
    out, meta = zephyr(NRF, "lp_nrf52840")
    assert meta["buildable"]
    assert "nrf-pinctrl.h" in out.overlay and "MSPM0" not in out.overlay.upper()
    assert "psels = <NRF_PSEL(UART_RX, 1, 8)>;" in out.overlay and "low-power-enable;" in out.overlay


def test_what_cannot_be_written_is_named():
    out, meta = zephyr(([pin("PA8", 10, "lcd", "com0")], on("lcd")), "lp_stm32l476")
    assert "lcd: no devicetree node" in meta["warnings"][0] and "lcd: no devicetree node" in out.overlay
    assert "pinctrl {" not in out.overlay


@pytest.mark.parametrize("board, soc", [("my_board", "STM32F103CB"), ("my_board", "PIC18F47Q43"), ("my_board", "")])
def test_other_families_get_a_reason_and_no_files(board, soc):
    out, meta = zephyr(STM32, board, soc)
    assert out.targets["zephyr"] == {} and not meta["buildable"] and meta["reason"]
    assert "PINMUX" not in out.overlay


CLOCK_TREES = [t["id"] for t in get_all_clock_trees()]


@pytest.mark.parametrize("tree", CLOCK_TREES)
def test_clock_overlays_name_no_invented_properties(tree):
    result = generate_clock_config(tree, {"pll-n": 30, "hfxt-enable": True, "lfclk-source": "LFXO"})
    assert "&clocks" not in result["overlay"]


def test_clock_limits():
    ok = generate_clock_config("stm32l476", {})
    assert ok["warnings"] == [] and ok["frequencies"]["sysclk_mux"] == 80_000_000
    assert "mul-n = <20>;" in ok["overlay"] and "clock-frequency = <80000000>;" in ok["overlay"]
    for tree, values, word in (("stm32l476", {"pll-n": 400}, "PLL N"), ("stm32l476", {"pll-n": 40}, "SYSCLK"),
                               ("stm32f411", {"apb1-prescaler": 1}, "PCLK1"), ("stm32f429", {"pll-m": 2}, "PLL input"),
                               ("stm32l476", {"pll-source": "HSE"}, "HSE"), ("mspm0g3507", {"syspll-enable": True, "syspll-qdiv": 100}, "SYSPLL")):
        bad = generate_clock_config(tree, values)
        assert any(word in w for w in bad["warnings"]), (tree, values, bad["warnings"])
        assert "&" not in bad["overlay"], "nothing is written for clocks the chip cannot run"
    generic = generate_clock_config("stm32_generic", {})
    assert "&" not in generic["overlay"] and any("sketch" in w for w in generic["warnings"])


# ── with Zephyr ─────────────────────────────────────────────────────────

CHIPS = {
    "stm32l476": ("#include <st/l4/stm32l476Xg.dtsi>", STM32, "lp_stm32l476"),
    "stm32f411": ("#include <st/f4/stm32f411Xe.dtsi>", STM32, "lp_stm32f411"),
    "stm32f429": ("#include <st/f4/stm32f429Xi.dtsi>", STM32, "lp_stm32f429"),
    "nrf52": ("#include <nordic/nrf52840_qiaa.dtsi>", NRF, "lp_nrf52840"),
    "mspm0g3507": ("#include <ti/mspm0/g/mspm0g3507.dtsi>", None, "lp_mspm0g3507"),
}


@pytest.mark.skipif(not (ZEPHYR / "dts" / "bindings").is_dir() or not shutil.which("cpp"), reason="needs ZEPHYR_BASE and cpp")
@pytest.mark.parametrize("chip", CHIPS)
def test_zephyr_accepts_the_overlays(chip, tmp_path):
    pytest.importorskip("yaml")
    include, case, board = CHIPS[chip]
    # adc and memory nodes of a board: not the subject here
    text = f'/dts-v1/;\n{include}\n/ {{ model = "test"; compatible = "test,board"; }};\n'
    if case:
        text += zephyr(case, board)[0].overlay
    values = {"mspm0g3507": {"syspll-enable": True, "syspll-qdiv": 5, "syspll-pdiv": 1, "mclk-source": "SYSPLL_CLK0", "ulpclk-divider": 2},
              "stm32l476": {"hse-enable": True, "pll-source": "HSE", "pll-n": 40, "lse-enable": True}}.get(chip, {})
    clock = generate_clock_config(chip, values)
    assert clock["warnings"] == []
    text += clock["overlay"]
    source, dts = tmp_path / "in.dts", tmp_path / "out.dts"
    source.write_text(text)
    paths = ["include", "dts", "dts/common", "dts/arm", "dts/vendor", "include/zephyr"]
    run = subprocess.run(["cpp", "-nostdinc", "-undef", "-x", "assembler-with-cpp", "-P", "-D__DTS__",
                          *[f"-I{ZEPHYR / p}" for p in paths], str(source), "-o", str(dts)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    sys.path.insert(0, str(ZEPHYR / "scripts" / "dts" / "python-devicetree" / "src"))
    from devicetree import edtlib

    edt = edtlib.EDT(str(dts), [str(ZEPHYR / "dts" / "bindings")], warn_reg_unit_address_mismatch=False)
    if chip.startswith("stm32"):
        uart = edt.label2node["usart2"]
        assert uart.status == "okay" and [n.labels[0] for n in uart.pinctrls[0].conf_nodes] == ["usart2_rx_pa3", "usart2_tx_pa2"]
        rx = edt.label2node["usart2_rx_pa3"]
        assert rx.props["pinmux"].val == (3 << 5) | 7
        assert edt.label2node["pll"].status == "okay"
        assert edt.label2node["rcc"].props["clock-frequency"].val == clock["frequencies"]["hclk"]
    elif chip == "nrf52":
        uart = edt.label2node["uart0"]
        assert uart.status == "okay" and [p.name for p in uart.pinctrls] == ["default", "sleep"]
    else:
        assert edt.label2node["mclk"].props["clock-frequency"].val == 80_000_000


# ── the board builder's parts ───────────────────────────────────────────

PARTS = json.loads((pathlib.Path(__file__).resolve().parents[1] / "web" / "board-parts.json").read_text(encoding="utf-8"))
BUS = {"i2c": "i2c1", "spi": "spi1", "uart": "usart2", "can": "can1", "": ""}


def part(entry, first=0):
    """A part as the builder sends it: every signal that is not the bus's own is on a GPIO."""
    own = {"SDA", "SCL", "SCK", "CLK", "MOSI", "MISO", "DIN", "TX", "RX", "RO", "DI", "CAN_TX", "CAN_RX"} if entry["bus_family"] else set()
    wires = {s: f"gpiob {first + n}" for n, s in enumerate(s for s in entry["required_signals"] if s not in own)}
    return ExternalDeviceConfig(id=entry["id"], display=entry["display"], category=entry["category"], bus=BUS[entry["bus_family"]], wires=wires,
                                compatible=entry["compatible"], address=entry["address"], frameworks=entry["frameworks"], notes=entry["notes"],
                                width=entry.get("width", 0), height=entry.get("height", 0))


def test_every_part_has_what_the_builder_needs():
    assert len({p["id"] for p in PARTS}) == len(PARTS) > 60
    for p in PARTS:
        assert p["bus_family"] in BUS and p["required_signals"] and p["display"], p["id"]
        assert p["bus_family"] != "i2c" or 0 < int(p["address"], 16) < 0x80, p["id"]
    assert {"display", "sensor", "touch", "input", "output", "memory", "comms"} == {p["category"] for p in PARTS}


def test_a_display_gets_its_pins_and_two_parts_share_a_bus():
    by_id = {p["id"]: p for p in PARTS}
    out = generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[part(by_id["st7789v_spi"]), part(by_id["w25q64"], 8)])
    assert "dc-gpios = <&gpiob 1 GPIO_ACTIVE_HIGH>;" in out.overlay and "reset-gpios = <&gpiob 2 GPIO_ACTIVE_LOW>;" in out.overlay
    assert "cs-gpios = <&gpiob 0 GPIO_ACTIVE_LOW>, <&gpiob 8 GPIO_ACTIVE_LOW>;" in out.overlay
    assert "w25q64: spi_nor@1" in out.overlay and "zephyr,display = &st7789v_spi;" in out.overlay
    bare = part(by_id["st7789v_spi"])
    bare.wires = {"CS": "gpiob 0"}
    assert "not written, DC not wired" in generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[bare]).overlay
    bare.wires = {"CS": "gpiob 0", "DC": "gpiob 1>; evil = <"}
    assert "evil" not in generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[bare]).overlay


@pytest.mark.skipif(not (ZEPHYR / "dts" / "bindings").is_dir() or not shutil.which("cpp"), reason="needs ZEPHYR_BASE and cpp")
def test_zephyr_accepts_every_part(tmp_path):
    """All parts on one board: their required properties are there and each finds its driver's binding."""
    pytest.importorskip("yaml")
    sys.path.insert(0, str(ZEPHYR / "scripts" / "dts" / "python-devicetree" / "src"))
    from devicetree import edtlib

    overlay = generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[part(p) for p in PARTS]).overlay
    assert "not written" not in overlay
    clock = generate_clock_config("stm32l476", {})["overlay"]
    source, dts = tmp_path / "in.dts", tmp_path / "out.dts"
    source.write_text(f'/dts-v1/;\n{CHIPS["stm32l476"][0]}\n/ {{ model = "test"; compatible = "test,board"; }};\n{overlay}\n{clock}')
    paths = [f"-I{ZEPHYR / p}" for p in ("include", "dts", "dts/common", "dts/arm", "dts/vendor", "include/zephyr")]
    run = subprocess.run(["cpp", "-nostdinc", "-undef", "-x", "assembler-with-cpp", "-P", "-D__DTS__", *paths, str(source), "-o", str(dts)],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    edt = edtlib.EDT(str(dts), [str(ZEPHYR / "dts" / "bindings")], warn_reg_unit_address_mismatch=False)
    lost = [p["id"] for p in PARTS if p["compatible"] and not p["compatible"].startswith("gpio-")
            and (p["id"] not in edt.label2node or edt.label2node[p["id"]].matching_compat != p["compatible"])]
    assert lost == []
    assert edt.label2node["button"].parent.matching_compat == "gpio-keys"


def test_the_pixels_of_a_display_are_the_overlay_s():
    entry = next(p for p in PARTS if p["id"] == "ili9341_spi")
    upright = generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[part(entry)]).overlay
    assert "width = <240>;" in upright and "height = <320>;" in upright and "rotation = <0>;" in upright
    turned = generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[part({**entry, "width": 320, "height": 240})]).overlay
    assert "width = <320>;" in turned and "rotation = <90>;" in turned
    low = next(p for p in PARTS if p["id"] == "ssd1306_i2c")
    assert "multiplex-ratio = <31>;" in generate(*STM32, "lp_stm32l476", targets=["zephyr"], external_devices=[part({**low, "height": 32})]).overlay
