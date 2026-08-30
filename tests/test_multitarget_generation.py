# SPDX-License-Identifier: Apache-2.0
"""Pure unit/integration coverage for Zephyr + Arduino + PlatformIO generation."""

from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

from src.dts_generator import ExternalDeviceConfig, PinAssignment, PeripheralConfig, generate
from src.project_bridge import export_generated_target


def _rpi_pico_payload():
    assignments = [
        PinAssignment(
            pin_name="GP0", pincm=1, function_id=2, af_name="UART0_TX",
            peripheral="uart0", signal="tx", direction="out", zephyr_pinmux="UART0_TX_GP0",
            custom_name="debug_tx",
        ),
        PinAssignment(
            pin_name="GP1", pincm=2, function_id=2, af_name="UART0_RX",
            peripheral="uart0", signal="rx", direction="in", zephyr_pinmux="UART0_RX_GP1",
            input_enable=True,
        ),
        PinAssignment(
            pin_name="GP4", pincm=5, function_id=3, af_name="I2C0_SDA",
            peripheral="i2c0", signal="sda", direction="io", zephyr_pinmux="I2C0_SDA_GP4",
            drive_open_drain=True,
        ),
        PinAssignment(
            pin_name="GP5", pincm=6, function_id=3, af_name="I2C0_SCL",
            peripheral="i2c0", signal="scl", direction="io", zephyr_pinmux="I2C0_SCL_GP5",
            drive_open_drain=True,
        ),
    ]
    peripherals = [
        PeripheralConfig("uart0", "&uart0", "raspberrypi,pico-uart", True),
        PeripheralConfig("i2c0", "&i2c0", "raspberrypi,pico-i2c", True),
    ]
    devices = [
        ExternalDeviceConfig(
            id="bme280", display="BME280", category="sensor", bus="i2c0",
            compatible="bosch,bme280", address="0x76", required_signals=["scl", "sda"],
            frameworks=["zephyr", "arduino"],
        )
    ]
    return assignments, peripherals, devices


def test_rpi_pico_generates_zephyr44_arduino_and_platformio():
    assignments, peripherals, devices = _rpi_pico_payload()
    result = generate(assignments, peripherals, board_name="rpi_pico", external_devices=devices)

    assert "rpi-pico-rp2040-pinctrl.h" in result.overlay
    assert "zephyr/dt-bindings/i2c/i2c.h" in result.overlay
    assert "pcfg_uart0_default: pcfg_uart0_default" in result.overlay
    assert "group1" in result.overlay
    assert "UART0_TX_P0" in result.overlay
    assert "UART0_RX_P1" in result.overlay
    assert "I2C0_SDA_P4" in result.overlay
    assert "I2C0_SCL_P5" in result.overlay
    assert "drive-open-drain;" not in result.overlay
    assert "pinctrl-0 = <&pcfg_uart0_default>;" in result.overlay
    assert "CONFIG_BME280=y" in result.prj_conf

    arduino = result.targets["arduino"]
    assert "rpi_pico.ino" in arduino
    assert "pin_config.h" in arduino
    assert "sketch.yaml" in arduino
    assert "arduino:mbed_rp2040:pico" in arduino["sketch.yaml"]
    assert result.target_meta["arduino"]["buildable"] is True

    platformio = result.targets["platformio"]
    assert "platformio.ini" in platformio
    assert "src/main.cpp" in platformio
    assert "include/pin_config.h" in platformio
    assert "platform = raspberrypi" in platformio["platformio.ini"]
    assert "board = pico" in platformio["platformio.ini"]
    assert result.target_meta["platformio"]["buildable"] is True



def test_rpi_pico_pwm_adc_macros_and_shared_pwm_controller_are_zephyr44_compatible():
    assignments = [
        PinAssignment(
            pin_name="GP16", pincm=17, function_id=5, af_name="PWM0_A",
            peripheral="pwm0", signal="a", direction="out", zephyr_pinmux="PWM0_A_GP16",
        ),
        PinAssignment(
            pin_name="GP18", pincm=19, function_id=5, af_name="PWM1_A",
            peripheral="pwm1", signal="a", direction="out", zephyr_pinmux="PWM1_A_GP18",
        ),
        PinAssignment(
            pin_name="GP26", pincm=27, function_id=2, af_name="ADC0",
            peripheral="adc0", signal="ch0", direction="analog", zephyr_pinmux="ADC0_GP26",
        ),
    ]
    peripherals = [
        PeripheralConfig("pwm0", "&pwm", "raspberrypi,pico-pwm", True),
        PeripheralConfig("pwm1", "&pwm", "raspberrypi,pico-pwm", True),
        PeripheralConfig("adc0", "&adc", "raspberrypi,pico-adc", True),
    ]

    result = generate(assignments, peripherals, board_name="rpi_pico", targets=["zephyr"])

    assert "PWM_0A_P16" in result.overlay
    assert "PWM_1A_P18" in result.overlay
    assert "ADC_CH0_P26" in result.overlay
    assert "PWM0_A_P16" not in result.overlay
    assert "ADC0_P26" not in result.overlay
    assert "pcfg_pwm_default: pcfg_pwm_default" in result.overlay
    assert "pcfg_adc_default: pcfg_adc_default" in result.overlay
    assert result.overlay.count("&pwm {") == 1
    assert "pinctrl-0 = <&pcfg_pwm_default>;" in result.overlay
    assert "CONFIG_PWM=y" in result.prj_conf
    assert "CONFIG_ADC=y" in result.prj_conf

def test_unmapped_generic_board_requires_explicit_build_mapping():
    assignments = [
        PinAssignment("PA0", 1, 1, "GPIOA0", "gpioa", "0", "out"),
    ]
    result = generate(assignments, [], board_name="generic_mcu")

    assert "TARGET_MAPPING_REQUIRED.md" in result.targets["arduino"]
    assert "sketch.yaml" not in result.targets["arduino"]
    assert "platformio.ini.example" in result.targets["platformio"]
    assert "platformio.ini" not in result.targets["platformio"]
    assert result.target_meta["arduino"]["buildable"] is False
    assert result.target_meta["platformio"]["buildable"] is False


def test_explicit_target_options_make_generic_output_build_mapped():
    result = generate(
        [PinAssignment("GP0", 1, 1, "GPIO0", "gpio0", "0", "out")],
        [],
        board_name="custom_rp2040_carrier",
        target_options={
            "arduino": {"fqbn": "arduino:mbed_rp2040:pico"},
            "platformio": {"platform": "raspberrypi", "board": "pico", "framework": "arduino"},
        },
    )

    assert "sketch.yaml" in result.targets["arduino"]
    assert "platformio.ini" in result.targets["platformio"]
    assert result.target_meta["arduino"]["buildable"] is True
    assert result.target_meta["platformio"]["buildable"] is True


def test_export_generated_target_supports_nested_files_and_blocks_traversal(tmp_path: pathlib.Path):
    files = {
        "src/main.cpp": "int main() { return 0; }\n",
        "include/pin_config.h": "#pragma once\n",
    }
    written = export_generated_target(tmp_path / "pio", files)
    assert (tmp_path / "pio" / "src" / "main.cpp").is_file()
    assert set(written) == set(files)

    with pytest.raises(ValueError):
        export_generated_target(tmp_path / "pio", {"../escape.txt": "bad"})


def test_generated_arduino_cpp_is_host_syntax_valid(tmp_path: pathlib.Path):
    """Compile the generated C++ against tiny API stubs when a host compiler exists.

    This does not replace Arduino-core/PlatformIO builds, but it catches malformed
    generated C++ even in hermetic CI environments without those toolchains.
    """
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("No host C++ compiler available")

    assignments, peripherals, devices = _rpi_pico_payload()
    result = generate(assignments, peripherals, board_name="rpi_pico", external_devices=devices)
    pio_dir = tmp_path / "platformio"
    export_generated_target(pio_dir, result.targets["platformio"])

    stub_dir = tmp_path / "arduino-stubs"
    stub_dir.mkdir()
    (stub_dir / "Arduino.h").write_text(
        "#pragma once\n#include <cstdint>\nusing uint8_t = std::uint8_t;\n"
        "#define INPUT 0\n#define OUTPUT 1\n#define INPUT_PULLUP 2\n"
        "inline void pinMode(uint8_t, int) {}\n",
        encoding="utf-8",
    )
    (stub_dir / "Wire.h").write_text(
        "#pragma once\nstruct WireType { void begin() {} };\ninline WireType Wire;\n",
        encoding="utf-8",
    )
    (stub_dir / "SPI.h").write_text(
        "#pragma once\nstruct SPIType { void begin() {} };\ninline SPIType SPI;\n",
        encoding="utf-8",
    )

    subprocess.run(
        [compiler, "-std=c++17", "-fsyntax-only", f"-I{stub_dir}", f"-I{pio_dir / 'include'}", str(pio_dir / "src/main.cpp")],
        check=True,
        capture_output=True,
        text=True,
    )
