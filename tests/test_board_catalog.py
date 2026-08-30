# SPDX-License-Identifier: Apache-2.0
"""Integrity checks for checked-in board/package definitions."""

from __future__ import annotations

from src.board_schema import board_to_frontend
from boards import BOARDS


def test_every_registered_board_builds_and_serializes():
    for board_id, builder in BOARDS.items():
        board = builder()
        payload = board_to_frontend(board)
        assert payload["soc"] == board.soc, board_id
        assert payload["pins"], board_id
        assert board.pin_count > 0, board_id
        numbers = [pin.number for pin in board.pins]
        assert len(numbers) == len(set(numbers)), f"duplicate pin/ball ids: {board_id}"


def test_non_ti_catalog_does_not_claim_mspm0_bindings():
    for board_id, builder in BOARDS.items():
        board = builder()
        if board.vendor.lower() in {"ti", "texas instruments"}:
            continue
        assert "ti/mspm0" not in (board.dts_soc_include or ""), board_id
        assert "mspm0-pinctrl" not in (board.pinctrl_header or ""), board_id
        for peripheral in board.peripherals:
            assert not peripheral.compatible.startswith("ti,mspm0"), (board_id, peripheral.name)


def test_stm32f427_metadata_uses_main_sram_and_correct_ufbga176_label():
    f427_boards = []
    for board_id, builder in BOARDS.items():
        board = builder()
        if board.soc == "STM32F427":
            f427_boards.append((board_id, board))
            assert board.sram_size_kb == 256, board_id

    assert f427_boards
    ufbga176 = BOARDS["stm32f427_ufbga176"]()
    assert ufbga176.package == "UFBGA176"
    assert ufbga176.pin_count == 176
    # Preserve compatibility for state files produced before the package-label fix.
    assert BOARDS["stm32f427_ufbga2"]().package == "UFBGA176"


def test_rpi_pico_uses_zephyr44_pinctrl_header_and_compatibles():
    board = BOARDS["rpi_pico"]()
    assert board.pinctrl_header == "rpi-pico-rp2040-pinctrl.h"
    assert board.dts_pinctrl_include.endswith("rpi-pico-rp2040-pinctrl.h>")
    by_name = {peripheral.name: peripheral for peripheral in board.peripherals}
    assert by_name["uart0"].compatible == "raspberrypi,pico-uart"
    assert by_name["i2c0"].compatible == "raspberrypi,pico-i2c"
    assert by_name["spi0"].compatible == "raspberrypi,pico-spi"
    assert by_name["pwm0"].compatible == "raspberrypi,pico-pwm"
    assert by_name["pwm0"].dts_node == "&pwm"
    assert by_name["pwm7"].dts_node == "&pwm"
    assert by_name["adc0"].compatible == "raspberrypi,pico-adc"
