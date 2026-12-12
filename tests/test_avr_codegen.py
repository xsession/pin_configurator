# SPDX-License-Identifier: Apache-2.0
"""Microchip / Atmel AVR boards (ATmega, ATtiny) and their avr-gcc bare-metal and Arduino output.

The compile tests need an avr-gcc that knows the parts, and the unpacked device packs; the Arduino test arduino-cli
with the arduino:avr core:

    AVR_GCC_PATH=<xc8>/avr/bin AVR_PACKS="<ATmega_DFP>:<ATtiny_DFP>" [ARDUINO_CLI=arduino-cli] pytest tests/test_avr_codegen.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from boards import BOARDS
from src.dts_generator import PinAssignment, generate
from src.microchip_avr import arduino_pin_macros, build_board, devices, packages, part_of_board
from src.ti_sysconfig import with_board_options


def _assign(board, pin_name, peripheral, signal, name="", direction=None, alt=None, **extra):
    pin = next(p for p in board.pins if p.name == pin_name)
    function = next(a for a in pin.alt_functions if a.peripheral == peripheral and a.signal == signal
                    and (alt is None or a.function_id == alt))
    return PinAssignment(pin_name=pin_name, pincm=function.pincm, function_id=function.function_id, af_name=function.name,
                         peripheral=peripheral, signal=signal, direction=direction or function.direction, custom_name=name, **extra)


def _generate(board, assignments, scope="project", target="baremetal", **options):
    all_options = with_board_options({"baremetal": {"scope": scope, **options}}, board)
    out = generate(assignments, [], board_name=board.board, targets=[target], target_options=all_options)
    return out.targets[target], out.target_meta[target]


def test_boards_cover_the_families_and_packages():
    assert {"atmega328p", "atmega328p_pdip28", "atmega2560", "atmega32u4", "atmega4809", "attiny85", "attiny1614",
            "attiny3227", "attiny10"} <= set(BOARDS)
    assert len(devices()) > 150
    assert BOARDS["atmega328p"].summary == {"name": "ATmega328P", "board": "atmega328p", "vendor": "microchip",
                                            "package": "TQFP32", "pin_count": 32}
    for part, data in devices().items():
        assert data["flash"] and data["ram"] and data["pads"], part
        for package in packages(part):
            board = build_board(part, package)
            assert board.pin_count == len(board.pins) and part_of_board(board.board) == part
            assert any(p.kind.value == "power" for p in board.pins) or "BGA" in package or "WLCSP" in package, board.board


def test_pin_functions():
    uno = BOARDS["atmega328p_pdip28"]()
    by_name = {p.name: p for p in uno.pins}
    assert by_name["PB5"].number == 19 and by_name["PC6"].default_function == "RESET"
    assert {("OC1A", "tc1", "oca"), ("GPIOB1", "gpiob", "1")} <= {(a.name, a.peripheral, a.signal) for a in by_name["PB1"].alt_functions}
    tqfp = {p.name: p for p in BOARDS["atmega328p"]().pins}
    assert [a.signal for a in tqfp["ADC6"].alt_functions] == ["ain6"]       # analog only, no port
    tiny = {p.name: p for p in BOARDS["attiny1614"]().pins}
    assert ("USART0_TXD (ALT1)", 1) in {(a.name, a.function_id) for a in tiny["PA1"].alt_functions}
    assert tiny["PA0"].default_function == "UPDI/RESET"


def test_classic_registers():
    board = BOARDS["atmega328p"]()
    files, meta = _generate(board, [
        _assign(board, "PD1", "uart0", "tx"), _assign(board, "PD0", "uart0", "rx"),
        _assign(board, "PB5", "gpiob", "5", "led", direction="out"),
        _assign(board, "PD2", "gpiod", "2", "button", direction="in", bias_pull_up=True),
        _assign(board, "PC0", "adc", "ain0"), _assign(board, "PD6", "tc0", "oca"),
    ])
    source = files["pin_config.c"]
    assert meta["family"] == "avr" and meta["buildable"] is True and "sdk_env" not in meta
    assert "CLKPR = 1 << CLKPCE;" in source and "UBRR0L = 25;" in source        # 38400 at 8 MHz, U2X
    assert "DDRB |= 0x20;" in source and "PORTD |= 0x04;" in source and "DIDR0 |= 0x01;" in source
    assert "TCCR0A = (1 << COM0A1) | (1 << WGM01) | (1 << WGM00);" in source
    assert "ADMUX = (uint8_t)(1 << REFS0) | channel;" in source
    header = files["pin_config.h"]
    assert "#define F_CPU 8000000UL" in header and "#define LED_TOGGLE()" in header
    assert "void uart0_write(uint8_t byte);" in header and "void pwm_tc0a_set(uint8_t duty);" in header
    assert {"main.c", "CMakeLists.txt", "avr-gcc.cmake", "README.md"} <= set(files)
    assert "-mmcu=atmega328p" in files["CMakeLists.txt"]
    files, _ = _generate(board, [_assign(board, "PD1", "uart0", "tx")], f_cpu=16_000_000, uart_baud=115200)
    assert "F_CPU 16000000UL" in files["pin_config.h"] and "UBRR0L = 16;" in files["pin_config.c"]


def test_avrxt_registers_and_routes():
    board = BOARDS["attiny1614"]()
    files, meta = _generate(board, [
        _assign(board, "PA1", "uart0", "tx", alt=1), _assign(board, "PA2", "uart0", "rx", alt=1),
        _assign(board, "PB0", "i2c0", "scl"), _assign(board, "PB1", "i2c0", "sda"),
        _assign(board, "PA5", "tcb0", "wo0"), _assign(board, "PB3", "tca0", "wo0", alt=1),
        _assign(board, "PA6", "adc0", "ain6"),
    ])
    source = files["pin_config.c"]
    assert "PORTMUX.CTRLB = (PORTMUX.CTRLB & (uint8_t)~0x01) | 0x01;" in source
    assert "PORTMUX.CTRLC = (PORTMUX.CTRLC & (uint8_t)~0x01) | 0x01;" in source
    assert "USART0.BAUD = 694;" in source and "PORTA.OUTSET = 0x02;" in source
    assert "PORTA.PIN6CTRL = PORT_ISC_INPUT_DISABLE_gc;" in source
    assert "_PROTECTED_WRITE(CLKCTRL.MCLKCTRLB, 0);" in source
    assert meta["warnings"] == []
    # mixed locations of one peripheral are reported
    _, meta = _generate(board, [_assign(board, "PA1", "uart0", "tx", alt=1), _assign(board, "PB3", "uart0", "rx")])
    assert any("different locations" in w for w in meta["warnings"])
    mega = BOARDS["atmega4809"]()
    files, _ = _generate(mega, [_assign(mega, "PC0", "tca0", "wo0", alt=2)])
    assert "PORTMUX.TCAROUTEA = (PORTMUX.TCAROUTEA & (uint8_t)~0x07) | 0x02;" in files["pin_config.c"]


def test_warnings():
    board = BOARDS["atmega1284p"]()
    files, meta = _generate(board, [_assign(board, "PC3", "gpioc", "3", "led", direction="out", bias_pull_down=True)])
    assert files["pin_config.c"].count("MCUCR |= 1 << JTD;") == 2           # PC3 is TMS after reset
    assert any("no pull-down" in w for w in meta["warnings"])
    tiny = BOARDS["attiny85"]()
    _, meta = _generate(tiny, [_assign(tiny, "PB5", "gpiob", "5")])
    assert any("RSTDISBL" in w for w in meta["warnings"])
    old = BOARDS["atmega16a"]()
    files, meta = _generate(old, [_assign(old, "PD1", "uart0", "tx")])
    assert "UCSRC = (1 << URSEL)" in files["pin_config.c"] and "UBRRL = 12;" in files["pin_config.c"]   # 9600 at 1 MHz


def test_init_scope():
    board = BOARDS["attiny85"]()
    files, meta = _generate(board, [], scope="init")
    assert set(files) == {"pin_config.h", "pin_config.c", "README.md"} and meta["buildable"] is False


def test_arduino_and_platformio():
    board = BOARDS["atmega328p"]()
    led = _assign(board, "PB5", "gpiob", "5", "led", direction="out")
    files, meta = _generate(board, [led], target="arduino")
    assert meta["fqbn"] == "arduino:avr:uno" and "#define PIN_PB5 13" in files["pin_config.h"]
    assert "constexpr uint8_t PIN_GPIOB_5 = PIN_PB5;" in files["pin_config.h"]
    files, meta = _generate(board, [led], target="platformio")
    assert "board = uno" in files["platformio.ini"] and meta["buildable"] is True
    assert arduino_pin_macros("atmega2560", ["PB7"])[1] == "#define PIN_PB7 13"
    assert arduino_pin_macros("rpi_pico", ["GP1"]) is None
    tiny = BOARDS["attiny85"]()
    files, meta = _generate(tiny, [_assign(tiny, "PB1", "gpiob", "1", direction="out")], target="arduino")
    assert meta["buildable"] is False and "= PIN_PB1;" in files["pin_config.h"]


def everything(board, variant=0):
    """As many functions as the part has pins for: one function per pin, every signal once, one location per peripheral."""
    used, signals, location, result = set(), set(), {}, []
    for kind in ("uart", "spi", "i2c", "tca", "tcb", "tc", "adc"):
        for pin in (board.pins if not variant else board.pins[::-1]):
            for a in pin.alt_functions:
                key = (a.peripheral, a.signal)
                if pin.name in used or key in signals or re.sub(r"\d+$", "", a.peripheral) != kind or pin.name == "PA0" and board.clock_hz > 8e6:
                    continue
                if kind == "adc" and sum(1 for p, _ in signals if p == a.peripheral) >= 2:
                    continue
                if a.function_id != location.setdefault(a.peripheral, max(
                        (x.function_id for p in board.pins for x in p.alt_functions if x.peripheral == a.peripheral), default=0) if variant else 0):
                    continue
                used.add(pin.name)
                signals.add(key)
                result.append(_assign(board, pin.name, *key, alt=a.function_id))
    for pin in board.pins:
        if pin.name not in used and pin.alt_functions and pin.gpio_num >= 0:
            result.append(_assign(board, pin.name, f"gpio{pin.port.lower()}", str(pin.gpio_num), f"io_{pin.name}", direction="out"))
            break
    return result


def _compiler(part):
    gcc, packs = os.environ.get("AVR_GCC_PATH"), os.environ.get("AVR_PACKS")
    if not gcc or not packs:
        pytest.skip("set AVR_GCC_PATH and AVR_PACKS to compile")
    pack = next((p for p in packs.split(":") if (Path(p) / "gcc" / "dev" / part.lower()).is_dir()), None)
    if pack is None:
        pytest.skip(f"no device pack for {part}")
    return gcc, pack


@pytest.mark.parametrize("variant", [0, 1])
@pytest.mark.parametrize("part", sorted(devices()))
def test_generated_code_compiles(part, variant, tmp_path):
    gcc, pack = _compiler(part)
    board = BOARDS[part.lower()]()
    files, _ = _generate(board, everything(board, variant))
    for name in ("pin_config.h", "pin_config.c", "main.c"):
        (tmp_path / name).write_text(files[name], encoding="utf-8")
    result = subprocess.run([f"{gcc}/avr-gcc", f"-mmcu={part.lower()}", "-B", f"{pack}/gcc/dev/{part.lower()}", "-isystem",
                             f"{pack}/include", "-O1", "-std=c11", "-Wall", "-Wextra", "-Werror", "-o", "fw.elf", "main.c", "pin_config.c"],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-3000:] + files["pin_config.c"]


@pytest.mark.parametrize("part", ["ATmega328P", "ATtiny1614"])
def test_cmake_project_builds(part, tmp_path):
    gcc, pack = _compiler(part)
    if not shutil.which("cmake"):
        pytest.skip("cmake not found")
    board = BOARDS[part.lower()]()
    files, _ = _generate(board, everything(board))
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    env = dict(os.environ, AVR_GCC_PATH=gcc, AVR_DFP=pack)
    for command in (["cmake", "-S", ".", "-B", "build"], ["cmake", "--build", "build"]):
        result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert (tmp_path / "build" / f"{part.lower()}.hex").is_file()


@pytest.mark.parametrize("part", ["ATmega328P", "ATmega2560", "ATmega32U4"])
def test_arduino_sketch_compiles(part, tmp_path):
    cli = os.environ.get("ARDUINO_CLI")
    if not cli:
        pytest.skip("set ARDUINO_CLI to compile")
    board = BOARDS[part.lower()]()
    files, _ = _generate(board, [_assign(board, "PB5" if part != "ATmega2560" else "PB7", "gpiob", "5" if part != "ATmega2560" else "7",
                                         "led", direction="out")], target="arduino")
    sketch = tmp_path / part.lower()
    sketch.mkdir()
    for name, text in files.items():
        (sketch / name).write_text(text, encoding="utf-8")
    result = subprocess.run([cli, "compile", "."], cwd=sketch, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-3000:]


def test_zephyr_target_says_avr_is_not_supported():
    result = generate([], [], "atmega328p", targets=["zephyr"])
    assert result.targets["zephyr"] == {}
    assert result.target_meta["zephyr"]["buildable"] is False and "AVR" in result.target_meta["zephyr"]["reason"]
    assert "MSPM0" not in result.overlay
