# SPDX-License-Identifier: Apache-2.0
"""TI SysConfig export (``ti-sysconfig`` target) for MSPM0.

The last test checks the output against TI's own tools when they are
installed: SysConfig must accept the generated ``.syscfg``, and regenerate
the same DriverLib calls and defines as our ``ti_msp_dl_config.c/h``. Point it
at them with

    PIN_CONFIGURATOR_SYSCONFIG=<sysconfig dir>  PIN_CONFIGURATOR_MSPM0_SDK=<mspm0 sdk dir>
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from src.dts_generator import PinAssignment, generate
from src.ti_sysconfig import (
    device_family,
    generate_ti_sysconfig,
    sysconfig_package,
    ti_signal,
    with_board_options,
)


def _pin(pin, peripheral, signal, direction="io", **props):
    return PinAssignment(pin_name=pin, pincm=0, function_id=0, af_name="", peripheral=peripheral,
                         signal=signal, direction=direction, **props)


FULL = [
    _pin("PA0", "gpioa", "0", "out", custom_name="led"),
    _pin("PA14", "gpioa", "14", "in", custom_name="btn", bias_pull_up=True),
    _pin("PB2", "gpiob", "2", "out", drive_open_drain=True),
    _pin("PA10", "uart0", "tx"), _pin("PA11", "uart0", "rx"),
    _pin("PA17", "spi1", "sclk"), _pin("PA18", "spi1", "pico"), _pin("PA16", "spi1", "poci"), _pin("PA2", "spi1", "cs0"),
    _pin("PA31", "i2c0", "scl"), _pin("PA28", "i2c0", "sda"),
    _pin("PA12", "can0", "tx"), _pin("PA13", "can0", "rx"),
    _pin("PA8", "tima0", "ccp0"), _pin("PB20", "timg12", "ccp0"),
    _pin("PA27", "adc0", "ch0"), _pin("PA26", "adc0", "ch1"),
    _pin("PA15", "dac0", "out"),
]


def test_device_and_package_names():
    assert device_family("MSPM0G3507") == "MSPM0G350X"
    assert device_family("mspm0l1306") == "MSPM0L130X"
    assert device_family("STM32F401") is None
    assert sysconfig_package("MSPM0G350X", "QFP-48") == "LQFP-48(PT)"
    assert sysconfig_package("MSPM0G350X", "VQFN-48") == "VQFN-48(RGZ)"
    assert sysconfig_package("MSPM0G350X", "LQFP-64(PM)") == "LQFP-64(PM)"
    assert sysconfig_package("MSPM0G350X", "QFP-100") is None


def test_signal_names_follow_sysconfig():
    assert ti_signal("uart0", "tx") == "UART0.TX"
    assert ti_signal("spi1", "cs3") == "SPI1.CS3_CD_POCI3"
    assert ti_signal("can0", "rx") == "CANFD0.CANRX"
    assert ti_signal("timg12", "ccp1") == "TIMG12.CCP1"
    assert ti_signal("adc0", "ch7") == "ADC0.7"
    assert ti_signal("dac0", "out") == "DAC0.OUT"
    assert ti_signal("comp0", "out") is None


def test_full_project_uses_ti_pin_facts():
    files, meta = generate_ti_sysconfig(FULL, "demo", "MSPM0G3507", "QFP-48")
    assert set(files) == {"demo.syscfg", "ti_msp_dl_config.c", "ti_msp_dl_config.h", "README.md"}
    assert meta["buildable"] is True and meta["device"] == "MSPM0G350X" and meta["package"] == "LQFP-48(PT)"
    syscfg, header, source = files["demo.syscfg"], files["ti_msp_dl_config.h"], files["ti_msp_dl_config.c"]

    assert '@cliArgs --device "MSPM0G350X" --package "LQFP-48(PT)"' in syscfg
    assert 'UART_0.peripheral.txPin.$assign = "ball.' in syscfg
    assert 'PWM_TIMA0.ccIndex = [0];' in syscfg
    assert 'ADC12_0.samplingOperationMode = "sequence";' in syscfg
    assert 'GPIO_B.associatedPins[0].hiZ = "ENABLE";' in syscfg
    assert "hfxt.enable = true;" in syscfg and "SYSCTL.MFPCLKEn = true;" in syscfg

    # PINCM comes from TI's device data, not from the board file's numbering.
    assert re.search(r"GPIO_UART_0_IOMUX_TX\s+\(IOMUX_PINCM21\)", header)
    assert re.search(r"GPIO_UART_0_IOMUX_TX_FUNC\s+IOMUX_PINCM21_PF_UART0_TX", header)
    assert re.search(r"GPIO_A_LED_PIN\s+\(DL_GPIO_PIN_0\)", header)
    assert re.search(r"UART_0_IBRD_32_MHZ_115200_BAUD\s+\(17\)", header)
    assert re.search(r"UART_0_FBRD_32_MHZ_115200_BAUD\s+\(23\)", header)
    assert re.search(r"MCAN0_INST\s+CANFD0", header)

    for call in ("SYSCFG_DL_UART_0_init();", "SYSCFG_DL_SPI_1_init();", "SYSCFG_DL_I2C_0_init();",
                 "SYSCFG_DL_MCAN0_init();", "SYSCFG_DL_PWM_TIMA0_init();", "SYSCFG_DL_PWM_TIMG12_init();",
                 "SYSCFG_DL_ADC12_0_init();", "SYSCFG_DL_DAC12_init();"):
        assert call in source
    assert "DL_GPIO_initDigitalInputFeatures(GPIO_A_BTN_IOMUX" in source
    assert "DL_TimerA_saveConfiguration(PWM_TIMA0_INST" in source
    assert "PWM_TIMG12Backup" not in source  # TIMG12 keeps its registers
    assert any("40 MHz" in warning for warning in meta["warnings"])


def test_impossible_and_unsupported_assignments_are_reported():
    files, meta = generate_ti_sysconfig([
        _pin("PA20", "dac0", "out"),      # PA20 is SWCLK, DAC0_OUT is on PA15
        _pin("PB0", "gpiob", "0", "out"),  # not bonded out on 48-pin packages
        _pin("PA9", "comp0", "out"),
        _pin("PA10", "uart0", "tx"), _pin("PA10", "uart0", "tx"),
        _pin("PA31", "i2c0", "scl"),
    ], "demo", "MSPM0G3507", "QFP-48")
    warnings = "\n".join(meta["warnings"])
    assert "PA20 cannot carry DAC0.OUT" in warnings
    assert "not bonded out" in warnings
    assert "comp0 out has no SysConfig export" in warnings
    assert "already used" in warnings
    assert "I2C0: needs both SCL and SDA" in warnings
    assert '"/ti/driverlib/DAC12"' not in files["demo.syscfg"] and '"/ti/driverlib/I2C"' not in files["demo.syscfg"]
    assert "## Not exported" in files["README.md"]


def test_swd_pins_turn_debug_off():
    files, meta = generate_ti_sysconfig([_pin("PA19", "gpioa", "19", "out")], "demo", "MSPM0G3507", "QFP-48")
    assert "Board.debugOn = false;" in files["demo.syscfg"]
    assert "SYSCFG_DL_DEBUG_init();" in files["ti_msp_dl_config.c"]
    assert any("SWD" in w for w in meta["warnings"])


def test_can_is_dropped_when_crystal_pins_are_taken():
    files, meta = generate_ti_sysconfig(
        [_pin("PA12", "can0", "tx"), _pin("PA13", "can0", "rx"), _pin("PA5", "gpioa", "5", "out")],
        "demo", "MSPM0G3507", "QFP-48")
    assert '"/ti/driverlib/MCAN"' not in files["demo.syscfg"]
    assert any("CAN-FD left out" in w for w in meta["warnings"])


def test_mspm0c_runs_at_24_mhz():
    files, _ = generate_ti_sysconfig([_pin("PA27", "adc0", "ch0")], "demo", "MSPM0C1104", "VSSOP-20")
    assert re.search(r"CPUCLK_FREQ\s+24000000", files["ti_msp_dl_config.h"])
    assert "DL_ADC12_SAMP_CONV_RES_10_BIT" in files["ti_msp_dl_config.c"]


def test_non_mspm0_board_is_not_buildable():
    files, meta = generate_ti_sysconfig(FULL, "pico", "RP2040", "QFN-56")
    assert files == {} and meta["buildable"] is False and "MSPM0" in meta["reason"]


def test_generate_target_and_board_options():
    class Board:
        soc, package, pins = "MSPM0G3507", "QFP-48", [None] * 48

    options = with_board_options({"ti-sysconfig": {"package": "VQFN-48"}}, Board())
    assert options["ti-sysconfig"] == {"soc": "MSPM0G3507", "package": "VQFN-48", "pin_count": "48"}
    result = generate(FULL[:2], [], board_name="demo", targets=["ti-sysconfig"], target_options=options)
    assert set(result.targets) == {"ti-sysconfig"}
    assert result.target_meta["ti-sysconfig"]["package"] == "VQFN-48(RGZ)"


def test_api_generate_includes_ti_sysconfig(client, sample_uart_assignments):
    body = dict(sample_uart_assignments, board_id="mspm0g3507")
    response = client.post("/api/generate", data=json.dumps(body), content_type="application/json")
    assert response.status_code == 200
    data = response.get_json()
    assert data["target_meta"]["ti-sysconfig"]["buildable"] is True
    files = data["targets"]["ti-sysconfig"]
    assert "UART_0.peripheral.rxPin.$assign" in next(v for k, v in files.items() if k.endswith(".syscfg"))
    assert "SYSCFG_DL_UART_0_init" in files["ti_msp_dl_config.c"]


# ── Against TI's own tools (optional) ─────────────────────────────────

def _ti_tools():
    sysconfig = os.environ.get("PIN_CONFIGURATOR_SYSCONFIG")
    sdk = os.environ.get("PIN_CONFIGURATOR_MSPM0_SDK")
    node = shutil.which("node")
    if not (sysconfig and sdk and node):
        pytest.skip("set PIN_CONFIGURATOR_SYSCONFIG and PIN_CONFIGURATOR_MSPM0_SDK (and have node) to compare with TI SysConfig")
    return node, Path(sysconfig) / "dist" / "cli.js", Path(sdk)


def _defines(text: str) -> dict[str, str]:
    return {m[1]: re.sub(r"\s+", "", m[2]) for m in re.finditer(r"^#define\s+(\S+)\s+(.*)$", text, re.M)}


def _statements(text: str) -> set[str]:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"\s+", "", re.sub(r"//.*", "", text))
    return set(re.findall(r"[A-Za-z_]\w*\([^;{]*\);", text)) | set(re.findall(r"\.\w+(?:\.\w+)?=[^,;}]+", text))


@pytest.mark.parametrize("soc, package, assignments", [
    ("MSPM0G3507", "QFP-48", FULL),
    ("MSPM0G3507", "QFP-48", [_pin("PB6", "uart1", "tx"), _pin("PB7", "uart1", "rx"), _pin("PB9", "uart1", "rts"),
                              _pin("PB8", "uart1", "cts"), _pin("PB18", "spi0", "sclk"), _pin("PB17", "spi0", "pico"),
                              _pin("PA23", "timg0", "ccp0"), _pin("PA24", "timg0", "ccp1"), _pin("PA25", "adc0", "ch2"),
                              _pin("PA19", "gpioa", "19", "in", bias_pull_down=True)]),
    ("MSPM0L1306", "VQFN-32", [_pin("PA27", "adc0", "ch0"), _pin("PA26", "adc0", "ch1"), _pin("PA0", "gpioa", "0", "out")]),
    ("MSPM0C1104", "VSSOP-20", [_pin("PA27", "adc0", "ch0"), _pin("PA26", "adc0", "ch1")]),
])
def test_matches_ti_sysconfig(tmp_path, soc, package, assignments):
    node, cli, sdk = _ti_tools()
    files, meta = generate_ti_sysconfig(assignments, "check", soc, package)
    assert meta["buildable"]
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    out = tmp_path / "ti"
    run = subprocess.run([node, str(cli), "--product", str(sdk / ".metadata" / "product.json"), "--output", str(out),
                          "--compiler", "gcc", str(tmp_path / "check.syscfg")], capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-2000:]

    ours_h, ti_h = _defines(files["ti_msp_dl_config.h"]), _defines((out / "ti_msp_dl_config.h").read_text())
    assert {k: v for k, v in ours_h.items() if ti_h.get(k) != v} == {}
    assert {k: v for k, v in ti_h.items() if ours_h.get(k) != v} == {}
    ours_c, ti_c = _statements(files["ti_msp_dl_config.c"]), _statements((out / "ti_msp_dl_config.c").read_text())
    assert sorted(ti_c - ours_c) == [] and sorted(ours_c - ti_c) == []
