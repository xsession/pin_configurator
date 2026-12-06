# SPDX-License-Identifier: Apache-2.0
"""MSPM0 board definitions must match TI's pin data (src/data/mspm0_pinmux.json).

The pin positions, PINCM indices and pin functions feed MSP_PINMUX() in the
Zephyr overlay, so a wrong entry produces firmware that muxes the wrong pin.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from boards.lp_mspm0c1104 import build_lp_mspm0c1104
from boards.lp_mspm0g3507 import build_lp_mspm0g3507
from boards.mspm0g3507_48qfp import build_mspm0g3507_48qfp
from src.board_schema import PinKind
from src.ti_sysconfig import device_family, sysconfig_package

DATA = json.loads((Path(__file__).resolve().parents[1] / "src" / "data" / "mspm0_pinmux.json").read_text())

BOARDS = [build_mspm0g3507_48qfp, build_lp_mspm0g3507, build_lp_mspm0c1104]


def _ti_function(alt) -> str:
    """The TI name of a board alt function: UART0_TX -> UART0.TX, ADC0_CH3 -> ADC0.3."""
    if m := re.fullmatch(r"ADC(\d)_CH(\d+)", alt.name):
        return f"ADC{m[1]}.{m[2]}"
    return alt.name.replace("_", ".", 1)


@pytest.fixture(params=BOARDS, ids=lambda build: build.__name__)
def board(request):
    return request.param()


def test_package_pinout_matches_ti(board):
    family = device_family(board.soc)
    package = sysconfig_package(family, board.package, board.pin_count)
    assert family and package
    ti_balls = DATA["families"][family]["packages"][package]
    io_pins = {str(pin.number): pin.name for pin in board.pins if pin.kind == PinKind.IO}
    assert io_pins == ti_balls
    assert sorted(pin.number for pin in board.pins) == list(range(1, board.pin_count + 1))


def test_pin_functions_and_pincm_match_ti(board):
    facts = DATA["families"][device_family(board.soc)]["pins"]
    problems = []
    for pin in board.pins:
        if pin.kind != PinKind.IO:
            continue
        ti = facts[pin.name]
        ids = [alt.function_id for alt in pin.alt_functions if alt.function_id > 1]
        if len(ids) != len(set(ids)):
            problems.append(f"{pin.name}: duplicate function numbers {ids}")
        for alt in pin.alt_functions:
            if alt.pincm != ti["pincm"]:
                problems.append(f"{pin.name} {alt.name}: PINCM {alt.pincm}, TI says {ti['pincm']}")
            if alt.function_id == 1:
                assert alt.peripheral == f"gpio{pin.port.lower()}" and alt.signal == str(pin.gpio_num)
            elif _ti_function(alt) not in ti["functions"]:
                problems.append(f"{pin.name}: {alt.name} is not a function of this pin")
            if alt.function_id == 0 and not alt.name.startswith(("ADC", "DAC")):
                problems.append(f"{pin.name}: {alt.name} has the analog function number")
    assert problems == []


def test_every_alt_function_peripheral_is_declared(board):
    declared = {peripheral.name for peripheral in board.peripherals}
    used = {alt.peripheral for pin in board.pins for alt in pin.alt_functions}
    assert used <= declared


def test_launchpad_labels_its_onboard_parts():
    labels = {pin.name: pin.default_function for pin in build_lp_mspm0g3507().pins}
    assert labels["PA0"] == "LED1 red"
    assert (labels["PB26"], labels["PB27"], labels["PB22"]) == ("LED2 red", "LED2 green", "LED2 blue")
    assert labels["PA10"] == "XDS110 UART TX" and labels["PA11"] == "XDS110 UART RX"
