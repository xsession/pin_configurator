# SPDX-License-Identifier: Apache-2.0
"""Bare-metal (vendor SDK, no Zephyr) output: MSPM0 DriverLib, pico-sdk, STM32Cube HAL.

The build tests run only when the toolchain and SDKs are given:

    ARM_GCC_PATH=<gcc bin dir> MSPM0_SDK_PATH=... PICO_SDK_PATH=...
    STM32CUBE_L4_PATH=... STM32CUBE_F4_PATH=... pytest tests/test_baremetal_codegen.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from boards import BOARDS
from src.baremetal_codegen import detect_family
from src.dts_generator import PinAssignment, generate
from src.ti_sysconfig import with_board_options

ROOT = Path(__file__).resolve().parents[1]

# (board id, [(pin, peripheral, signal, custom name, direction override)])
CASES = {
    "rpi_pico": [
        ("GP0", "uart0", "tx", "console_tx", None), ("GP1", "uart0", "rx", "", None),
        ("GP4", "i2c0", "sda", "", None), ("GP5", "i2c0", "scl", "", None),
        ("GP18", "spi0", "sck", "", None), ("GP19", "spi0", "tx", "", None),
        ("GP15", "pwm7", "b", "motor", None), ("GP26", "adc0", "ch0", "", None),
        ("GP22", "gpio0", "gp22", "led", "out"),
    ],
    "lp_mspm0g3507": [
        ("PA10", "uart0", "tx", "console_tx", None), ("PA11", "uart0", "rx", "", None),
        ("PA0", "gpioa", "0", "led1", "out"),
    ],
    "stm32l476_lqfp64": [
        ("PA2", "usart2", "tx", "console_tx", None), ("PA3", "usart2", "rx", "", None),
        ("PB8", "i2c1", "scl", "", None), ("PB9", "i2c1", "sda", "", None),
        ("PA5", "spi1", "sck", "", None), ("PA7", "spi1", "mosi", "", None),
        ("PA0", "tim2", "ch1", "pwm", None), ("PA11", "can1", "rx", "", None), ("PA12", "can1", "tx", "", None),
        ("PA1", "gpioa", "1", "led", "out"), ("PC13", "gpioc", "13", "button", "in"),
    ],
    "stm32f411_lqfp64": [
        ("PA2", "usart2", "tx", "console_tx", None), ("PA3", "usart2", "rx", "", None),
        ("PB8", "i2c1", "scl", "", None), ("PB9", "i2c1", "sda", "", None),
        ("PA0", "tim2", "ch1", "pwm", None), ("PA1", "gpioa", "1", "led", "out"),
    ],
    "stm32f427_lqfp100": [
        ("PA2", "usart2", "tx", "console_tx", None), ("PA3", "usart2", "rx", "", None),
        ("PB8", "i2c1", "scl", "", None), ("PB9", "i2c1", "sda", "", None),
        ("PA11", "can1", "rx", "", None), ("PA12", "can1", "tx", "", None),
        ("PB13", "tim1", "ch1n", "", None), ("PA1", "gpioa", "1", "led", "out"),
    ],
    "stm32f429_lqfp208": [
        ("PA9", "usart1", "tx", "console_tx", None), ("PA10", "usart1", "rx", "", None),
        ("PF7", "spi5", "sck", "", None), ("PF9", "spi5", "mosi", "", None),
        ("PG13", "gpiog", "13", "led", "out"),
    ],
}

SDK_ENV = {
    "rp2040": ["PICO_SDK_PATH"],
    "mspm0": ["MSPM0_SDK_PATH"],
    "stm32l4": ["STM32CUBE_L4_PATH"],
    "stm32f4": ["STM32CUBE_F4_PATH"],
}


def _assignments(board, picks):
    pins = {pin.name: pin for pin in board.pins}
    result = []
    for pin_name, peripheral, signal, name, direction in picks:
        alt = next(a for a in pins[pin_name].alt_functions if a.peripheral == peripheral and a.signal == signal)
        result.append(PinAssignment(
            pin_name=pin_name, pincm=alt.pincm, function_id=alt.function_id, af_name=alt.name,
            peripheral=peripheral, signal=signal, direction=direction or alt.direction,
            zephyr_pinmux=alt.zephyr_pinmux, custom_name=name, bias_pull_up=name == "button",
        ))
    return result


def _generate(board_id, scope="project"):
    board = BOARDS[board_id]()
    options = with_board_options({"baremetal": {"scope": scope}}, board)
    out = generate(_assignments(board, CASES[board_id]), [], board_name=board.board,
                   targets=["baremetal"], target_options=options)
    return out.targets["baremetal"], out.target_meta["baremetal"]


@pytest.mark.parametrize("board_id,family", [
    ("rpi_pico", "rp2040"), ("lp_mspm0g3507", "mspm0"),
    ("stm32l476_lqfp64", "stm32l4"), ("stm32f411_lqfp64", "stm32f4"),
])
def test_family_and_scopes(board_id, family):
    files, meta = _generate(board_id, "project")
    assert meta["family"] == family and meta["buildable"] is True and meta["scope"] == "project"
    assert {"pin_config.h", "pin_config.c", "main.c", "CMakeLists.txt", "README.md"} <= set(files)
    assert "void pin_config_apply(void)" in files["pin_config.c"]

    init_files, init_meta = _generate(board_id, "init")
    assert init_meta["buildable"] is False and "Init code only" in init_meta["reason"]
    assert "main.c" not in init_files and "CMakeLists.txt" not in init_files
    assert init_files["pin_config.c"] == files["pin_config.c"]


def test_rp2040_uses_pico_sdk_calls():
    files, _ = _generate("rpi_pico")
    source = files["pin_config.c"]
    assert "/* uart0.tx -> console_tx (GP0) */" in source
    assert "uart_init(uart0, 115200);" in source
    assert "gpio_set_function(CONSOLE_TX, GPIO_FUNC_UART);" in source
    assert "i2c_init(i2c0, 100000u);" in source and "gpio_pull_up(I2C0_SDA);" in source
    assert "gpio_set_function(MOTOR, GPIO_FUNC_PWM);" in source
    assert "adc_gpio_init(ADC0_CH0);" in source
    assert "gpio_set_dir(LED, GPIO_OUT);" in source
    assert "#define CONSOLE_TX" in files["pin_config.h"]
    cmake = files["CMakeLists.txt"]
    for lib in ("hardware_uart", "hardware_i2c", "hardware_spi", "hardware_pwm", "hardware_adc", "pico_stdlib"):
        assert lib in cmake


def test_stm32_uses_board_alternate_functions():
    files, meta = _generate("stm32l476_lqfp64")
    source = files["pin_config.c"]
    assert "pin_init(CONSOLE_TX_PORT, CONSOLE_TX_PIN, GPIO_MODE_AF_PP, GPIO_NOPULL, 7u);" in source
    assert "pin_init(I2C1_SCL_PORT, I2C1_SCL_PIN, GPIO_MODE_AF_OD, GPIO_PULLUP, 4u);" in source
    assert "HAL_UART_Init(&husart2)" in source and "HAL_CAN_Init(&hcan1)" in source
    assert "HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1)" in source
    assert "Init.Timing = 0x00420F13u" in source            # L4 I2C timing register
    assert "pin_init(BUTTON_PORT, BUTTON_PIN, GPIO_MODE_INPUT, GPIO_PULLUP, 0u);" in source
    assert "#define CONSOLE_TX_PORT" in files["pin_config.h"] and "GPIOA" in files["pin_config.h"]
    assert "LENGTH = 1024K" in files["stm32l476_flash.ld"] and "LENGTH = 96K" in files["stm32l476_flash.ld"]
    assert "STM32L476xx" in files["CMakeLists.txt"] and "startup_stm32l476xx.s" in files["CMakeLists.txt"]
    assert meta["sdk"] == "STM32Cube HAL"

    f4, _ = _generate("stm32f411_lqfp64")
    assert "Init.ClockSpeed = 100000u" in f4["pin_config.c"]
    assert "STM32F411xE" in f4["CMakeLists.txt"]

    f427, _ = _generate("stm32f427_lqfp100")
    for call in ("HAL_UART_Init(&husart2)", "HAL_I2C_Init(&hi2c1)", "HAL_CAN_Init(&hcan1)",
                 "HAL_TIMEx_PWMN_Start(&htim1, TIM_CHANNEL_1)"):
        assert call in f427["pin_config.c"]
    assert "LENGTH = 192K" in f427["stm32f427_flash.ld"]


def test_mspm0_wraps_driverlib_config():
    files, meta = _generate("lp_mspm0g3507")
    assert "SYSCFG_DL_init();" in files["pin_config.c"]
    assert {"ti_msp_dl_config.c", "ti_msp_dl_config.h", "lp_mspm0g3507.syscfg"} <= set(files)
    cmake = files["CMakeLists.txt"]
    assert "startup_mspm0g350x_gcc.c" in cmake and "mspm0g3507.lds" in cmake
    assert "mspm0g1x0x_g3x0x/driverlib.a" in cmake and "__MSPM0G3507__" in cmake
    assert meta["sdk"] == "MSPM0 SDK DriverLib"


def test_other_families_keep_the_generic_pin_table():
    assert detect_family("NRF52840", "lp_nrf52840") is None
    out = generate([], [], board_name="lp_nrf52840", targets=["baremetal"],
                   target_options={"baremetal": {"soc": "NRF52840"}})
    assert "pin_config_apply" in out.targets["baremetal"]["pin_config.c"]
    assert out.target_meta["baremetal"]["buildable"] is False


def test_bad_scope_is_rejected_by_the_api(client):
    response = client.post("/api/generate", json={
        "board": "rpi_pico", "assignments": [], "peripherals": [], "targets": ["baremetal"],
        "target_options": {"baremetal": {"scope": "everything"}},
    })
    assert response.status_code == 400
    assert "scope" in response.get_json()["error"]


def test_api_fills_device_from_board(client):
    response = client.post("/api/generate", json={
        "board_id": "stm32f411_lqfp64", "board": "lp_stm32f411", "assignments": [], "peripherals": [],
        "targets": ["baremetal"], "target_options": {"baremetal": {"scope": "init"}},
    })
    meta = response.get_json()["target_meta"]["baremetal"]
    assert meta["family"] == "stm32f4" and meta["scope"] == "init"


def _build_env(family):
    gcc = os.environ.get("ARM_GCC_PATH", "")
    if not gcc or not shutil.which("cmake"):
        return None
    if not all(os.environ.get(name) for name in SDK_ENV[family]):
        return None
    env = dict(os.environ)
    if family == "rp2040":
        env["PICO_TOOLCHAIN_PATH"] = str(Path(gcc).parent)
    return env


@pytest.mark.parametrize("board_id", sorted(CASES))
def test_generated_project_builds(board_id, tmp_path):
    files, meta = _generate(board_id)
    env = _build_env(meta["family"])
    if env is None:
        pytest.skip(f"set ARM_GCC_PATH and {', '.join(SDK_ENV[meta['family']])} to build")
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    configure = ["cmake", "-S", str(tmp_path), "-B", str(tmp_path / "build")]
    if meta["family"] == "rp2040":
        configure.append("-Dpicotool_FOUND=0")
    subprocess.run(configure, check=True, env=env, capture_output=True, text=True)
    build = subprocess.run(["cmake", "--build", str(tmp_path / "build"), "-j8"], env=env,
                           capture_output=True, text=True)
    assert build.returncode == 0, build.stdout[-4000:] + build.stderr[-4000:]
    assert list((tmp_path / "build").glob("*.elf"))
