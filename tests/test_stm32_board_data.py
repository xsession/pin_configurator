# SPDX-License-Identifier: Apache-2.0
"""STM32F427/F429 boards come from the STM32CubeMX database
(scripts/maintenance/generate_stm32_board_from_cubemx.py); guard against the
earlier datasheet import that split every alternate function in two."""

from __future__ import annotations

import pytest

from boards import BOARDS
from src.board_schema import PinKind

F427 = ["stm32f427_lqfp100", "stm32f427_lqfp144", "stm32f427_lqfp176", "stm32f427_ufbga169", "stm32f427_ufbga176"]
F429 = ["stm32f429_lqfp208", "stm32f429_tfbga216", "stm32f429_wlcsp143"]


@pytest.fixture(params=F427 + F429)
def board(request):
    return BOARDS[request.param]()


def test_alternate_functions_are_whole(board):
    declared = {peripheral.name for peripheral in board.peripherals}
    for pin in board.pins:
        for alt in pin.alt_functions:
            assert alt.signal and alt.peripheral in declared, (pin.name, alt.name)
            assert not alt.name.endswith("_"), (pin.name, alt.name)
            if alt.function_id >= 0:
                assert alt.name.lower() == f"{alt.peripheral}_{alt.signal}", (pin.name, alt.name)
                assert alt.function_id <= 15


def test_pin_numbers_are_unique_and_named(board):
    numbers = [pin.number for pin in board.pins]
    assert len(numbers) == len(set(numbers))
    assert all(len(pin.name) > 1 for pin in board.pins)
    assert sum(pin.kind == PinKind.IO for pin in board.pins) >= 82


def test_known_alternate_functions(board):
    """AF numbers from the STM32F427 datasheet alternate-function table."""
    afs = {(pin.name, alt.name): alt.function_id for pin in board.pins for alt in pin.alt_functions}
    assert afs[("PA2", "USART2_TX")] == 7
    assert afs[("PA5", "SPI1_SCK")] == 5
    assert afs[("PB8", "I2C1_SCL")] == 4
    assert afs[("PA11", "CAN1_RX")] == 9
    assert afs[("PA12", "CAN1_TX")] == 9
    assert afs[("PB13", "TIM1_CH1N")] == 1


def test_lqfp100_pin_positions():
    pins = {pin.name: pin.number for pin in BOARDS["stm32f427_lqfp100"]().pins}
    assert (pins["PA2"], pins["PB8"], pins["PA11"], pins["PA13"]) == (25, 95, 70, 72)


def test_f429_packages_and_legacy_ids():
    """LQFP208, TFBGA216 and WLCSP143 exist for the F429, not the F427; the old
    stm32f427_* ids of those packages open the F429 part."""
    for new, old, package, pins in [
        ("stm32f429_lqfp208", "stm32f427_lqfp208", "LQFP208", 208),
        ("stm32f429_tfbga216", "stm32f427_bga216", "TFBGA216", 216),
        ("stm32f429_wlcsp143", "stm32f427_wlcsp143", "WLCSP143", 143),
    ]:
        board = BOARDS[new]()
        assert (board.soc, board.package, board.pin_count, len(board.pins)) == ("STM32F429", package, pins, pins)
        assert BOARDS[old]().package == package
    names = {alt.name for pin in BOARDS["stm32f429_lqfp208"]().pins for alt in pin.alt_functions}
    assert "LTDC_R0" in names  # the F429 has the LCD-TFT controller, the F427 does not
    assert not any(alt.name.startswith("LTDC") for pin in BOARDS["stm32f427_lqfp176"]().pins for alt in pin.alt_functions)
