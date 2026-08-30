# SPDX-License-Identifier: Apache-2.0
"""Dependency-light regression tests for Zephyr/Arduino/PlatformIO generation.

These tests intentionally import the generator directly so they can run without
Flask, a browser, Arduino CLI, PlatformIO, or a Zephyr checkout.
"""

from __future__ import annotations

import configparser
import io

import pytest

from src.dts_generator import PeripheralConfig, PinAssignment, generate


def _pico_uart() -> tuple[list[PinAssignment], list[PeripheralConfig]]:
    assignments = [
        PinAssignment(
            pin_name="GP0",
            pincm=1,
            function_id=2,
            af_name="UART0_TX",
            peripheral="uart0",
            signal="tx",
            direction="out",
            zephyr_pinmux="UART0_TX_GP0",
        ),
        PinAssignment(
            pin_name="GP1",
            pincm=2,
            function_id=2,
            af_name="UART0_RX",
            peripheral="uart0",
            signal="rx",
            direction="in",
            zephyr_pinmux="UART0_RX_GP1",
            input_enable=True,
        ),
    ]
    peripherals = [
        PeripheralConfig(
            name="uart0",
            dts_node="&uart0",
            compatible="raspberrypi,rp2040-uart",
            enabled=True,
            core_id="core0",
        )
    ]
    return assignments, peripherals


def test_pico_zephyr_44_pinctrl_shape_and_macros() -> None:
    assignments, peripherals = _pico_uart()
    result = generate(assignments, peripherals, board_name="rpi_pico", targets=["zephyr"])

    assert set(result.targets) == {"zephyr"}
    assert "rpi-pico-rp2040-pinctrl.h" in result.overlay
    assert "UART0_TX_P0" in result.overlay
    assert "UART0_RX_P1" in result.overlay
    assert "UART0_TX_GP0" not in result.overlay
    assert "pcfg_uart0_default: pcfg_uart0_default" in result.overlay
    assert "group1" in result.overlay and "group2" in result.overlay
    assert "pinctrl-0 = <&pcfg_uart0_default>;" in result.overlay
    assert "CONFIG_SERIAL=y" in result.prj_conf


def test_pico_arduino_cli_project_is_build_mapped() -> None:
    assignments, peripherals = _pico_uart()
    result = generate(assignments, peripherals, board_name="rpi_pico", targets=["arduino"])

    assert set(result.targets) == {"arduino"}
    files = result.targets["arduino"]
    assert set(files) >= {"rpi_pico.ino", "pin_config.h", "sketch.yaml", "README.generated.md"}
    assert 'default_fqbn: "arduino:mbed_rp2040:pico"' in files["sketch.yaml"]
    assert "arduino-cli compile ." in files["README.generated.md"]
    assert "constexpr uint8_t PIN_UART0_TX = 0;" in files["pin_config.h"]
    assert "pinMode(PIN_UART0_TX, OUTPUT);" in files["rpi_pico.ino"]
    assert result.target_meta["arduino"]["buildable"] is True


def test_pico_platformio_project_has_valid_ini_and_layout() -> None:
    assignments, peripherals = _pico_uart()
    result = generate(assignments, peripherals, board_name="rpi_pico", targets=["platformio"])

    assert set(result.targets) == {"platformio"}
    files = result.targets["platformio"]
    assert set(files) >= {"platformio.ini", "src/main.cpp", "include/pin_config.h", "README.generated.md"}

    parser = configparser.ConfigParser()
    parser.read_file(io.StringIO(files["platformio.ini"]))
    assert parser.has_section("env:rpi_pico")
    assert parser["env:rpi_pico"]["platform"] == "raspberrypi"
    assert parser["env:rpi_pico"]["board"] == "pico"
    assert parser["env:rpi_pico"]["framework"] == "arduino"
    assert parser["env:rpi_pico"]["monitor_speed"] == "115200"
    assert "pio run" in files["README.generated.md"]
    assert result.target_meta["platformio"]["buildable"] is True


def test_explicit_target_subset_does_not_leak_zephyr_target() -> None:
    assignments, peripherals = _pico_uart()
    result = generate(
        assignments,
        peripherals,
        board_name="rpi_pico",
        targets=["arduino", "platformio", "arduino"],
    )
    assert set(result.targets) == {"arduino", "platformio"}
    # Top-level fields remain for backwards compatibility, but the target tree
    # must reflect the explicit request exactly.
    assert result.overlay
    assert result.prj_conf


def test_generic_mcu_requires_mapping_but_accepts_explicit_profiles() -> None:
    unmapped = generate([], [], board_name="custom_mcu", targets=["arduino", "platformio"])
    assert "TARGET_MAPPING_REQUIRED.md" in unmapped.targets["arduino"]
    assert "platformio.ini.example" in unmapped.targets["platformio"]
    assert unmapped.target_meta["arduino"]["buildable"] is False
    assert unmapped.target_meta["platformio"]["buildable"] is False

    mapped = generate(
        [],
        [],
        board_name="custom_mcu",
        targets=["arduino", "platformio"],
        target_options={
            "arduino": {"fqbn": "vendor:arch:board"},
            "platformio": {
                "platform": "vendor-platform",
                "board": "vendor-board",
                "framework": "arduino",
                "environment": "custom",
                "monitor_speed": "57600",
            },
        },
    )
    assert 'default_fqbn: "vendor:arch:board"' in mapped.targets["arduino"]["sketch.yaml"]
    assert "[env:custom]" in mapped.targets["platformio"]["platformio.ini"]
    assert "monitor_speed = 57600" in mapped.targets["platformio"]["platformio.ini"]


def test_invalid_or_empty_targets_are_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported output target"):
        generate([], [], board_name="rpi_pico", targets=["zephyr", "wat"])
    with pytest.raises(ValueError, match="At least one output target"):
        generate([], [], board_name="rpi_pico", targets=[])
    with pytest.raises(ValueError, match="At least one output target"):
        generate([], [], board_name="rpi_pico", targets=["", "  "])


def test_rp2040_zephyr_suppresses_unsupported_open_drain_property() -> None:
    assignments = [
        PinAssignment(
            pin_name="GP4",
            pincm=5,
            function_id=3,
            af_name="I2C0_SDA",
            peripheral="i2c0",
            signal="sda",
            direction="io",
            zephyr_pinmux="I2C0_SDA_GP4",
            input_enable=True,
            drive_open_drain=True,
        ),
        PinAssignment(
            pin_name="GP5",
            pincm=6,
            function_id=3,
            af_name="I2C0_SCL",
            peripheral="i2c0",
            signal="scl",
            direction="io",
            zephyr_pinmux="I2C0_SCL_GP5",
            input_enable=True,
            drive_open_drain=True,
        ),
    ]
    peripherals = [PeripheralConfig("i2c0", "&i2c0", "raspberrypi,pico-i2c", True)]
    result = generate(assignments, peripherals, board_name="rpi_pico", targets=["zephyr"])

    assert "I2C0_SDA_P4" in result.overlay
    assert "I2C0_SCL_P5" in result.overlay
    assert "input-enable;" in result.overlay
    assert "drive-open-drain;" not in result.overlay
