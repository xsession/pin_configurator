# SPDX-License-Identifier: Apache-2.0
"""Microchip boards (dsPIC30F / dsPIC33 / PIC24 and 8-bit PIC12F / PIC16F / PIC18F)
and the MPLAB-style bare-metal output.

The build tests run only with the compilers and the MPLAB X device packs:

    XC16_DIR=/opt/microchip/xc16/v2.10 MPLAB_PACKS_DIR=<MPLAB X>/packs/Microchip \
    XC8_DIR=/opt/microchip/xc8/v3.10 [XC8_PACKS_DIR=<8-bit packs>/Microchip] pytest tests/test_mplab_codegen.py
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from boards import BOARDS
from src.dts_generator import PinAssignment, generate
from src.microchip_pic import PPS_INPUT, build_board, devices
from src.ti_sysconfig import with_board_options


def _assign(board, pin_name, peripheral, signal, name="", direction=None, pps=None, **extra):
    pin = next(p for p in board.pins if p.name == pin_name)
    alt = next(a for a in pin.alt_functions if a.peripheral == peripheral and a.signal == signal
               and (pps is None or (a.function_id > 0) == pps))
    return PinAssignment(pin_name=pin_name, pincm=alt.pincm, function_id=alt.function_id, af_name=alt.name,
                         peripheral=peripheral, signal=signal, direction=direction or alt.direction,
                         custom_name=name, **extra)


def _generate(part, assignments, scope="project"):
    board = BOARDS[part.lower()]()
    options = with_board_options({"baremetal": {"scope": scope}}, board)
    out = generate(assignments, [], board_name=board.board, targets=["baremetal"], target_options=options)
    return out.targets["baremetal"], out.target_meta["baremetal"]


def test_device_data_covers_the_16_bit_families():
    families = {data["family"] for data in devices().values()}
    assert {"dsPIC30F", "dsPIC33F", "dsPIC33E", "dsPIC33C"} <= families
    assert len(devices()) > 500
    assert "dspic33ep512gm710" in BOARDS and "dspic30f4013" in BOARDS
    assert BOARDS["dspic33ep512gm710"].summary["pin_count"] == 100


def test_board_has_fixed_and_remappable_functions():
    board = build_board("DSPIC33EP512GM710")
    assert (board.soc, board.vendor, board.pin_count) == ("dsPIC33EP512GM710", "microchip", 100)
    rg15 = next(p for p in board.pins if p.name == "RG15")
    alts = {(a.name, a.function_id) for a in rg15.alt_functions}
    assert ("AN23", 0) in alts                      # fixed analog input
    assert ("U1TX (RP127)", 1) in alts              # PPS output, RPOR value 1
    assert ("U1RX (RP127)", PPS_INPUT) in alts      # PPS input
    assert ("GPIOG15", -1) in alts
    # RPI pins take inputs only.
    rb14 = next(p for p in board.pins if p.name == "RB14")
    assert all(a.function_id in (0, -1, PPS_INPUT) for a in rb14.alt_functions)


def test_dspic33e_pins_pps_and_uart():
    board = BOARDS["dspic33ep512gm710"]()
    files, meta = _generate("DSPIC33EP512GM710", [
        _assign(board, "RG15", "uart1", "tx", "console_tx", pps=True),
        _assign(board, "RB14", "uart1", "rx"),
        _assign(board, "RA7", "gpioa", "7", "led", direction="out"),
        _assign(board, "RB15", "gpiob", "15", "button", direction="in", bias_pull_up=True),
        _assign(board, "RG10", "adc", "an22"),
    ])
    assert meta["family"] == "pic" and meta["buildable"] is True
    pins = files["mcc_generated_files/system/pins.c"]
    assert "__builtin_write_OSCCONL(OSCCON & ~0x40);" in pins
    assert "RPOR12bits.RP127R = 1;" in pins and "RPINR18bits.U1RXR = 46;" in pins
    assert "ANSELG |= (1u << 10); /* analog */" in pins
    assert "CNPUB |= (1u << 15); /* pull-up */" in pins
    assert "#define IO_LED_Toggle()" in files["mcc_generated_files/system/pins.h"]
    uart = files["mcc_generated_files/uart/uart1.c"]
    assert "U1BRG = 1;" in uart and "U1STAbits.UTXEN = 1;" in uart
    config = files["mcc_generated_files/system/config_bits.c"]
    assert "#pragma config FNOSC = FRC" in config and "#pragma config FWDTEN = OFF" in config
    assert "UART1_Initialize();" in files["mcc_generated_files/system/system.c"]
    assert "<targetDevice>dsPIC33EP512GM710</targetDevice>" in files["nbproject/configurations.xml"]
    assert "-mcpu=$(CPU)" in files["xc16.mk"] and "CPU := 33EP512GM710" in files["xc16.mk"]
    assert {"main.c", "Makefile", "nbproject/project.xml", "README.md"} <= set(files)


def test_init_scope_is_only_the_mcc_files():
    files, meta = _generate("DSPIC33EP512GM710", [], scope="init")
    assert meta["buildable"] is False
    assert all(path.startswith("mcc_generated_files/") or path == "README.md" for path in files)


def test_family_differences():
    c = BOARDS["dspic33ck256mp508"]()
    tx = next(p.name for p in c.pins for a in p.alt_functions if a.name.startswith("U1TX ("))
    files, _ = _generate("DSPIC33CK256MP508", [_assign(c, tx, "uart1", "tx", pps=True)])
    assert "__builtin_write_RPCON(0x0000);" in files["mcc_generated_files/system/pins.c"]
    assert "U1MODEbits.URXEN = 1;" in files["mcc_generated_files/uart/uart1.c"]
    assert "#pragma config FWDTEN = ON_SW" in files["mcc_generated_files/system/config_bits.c"]

    f30 = BOARDS["dspic30f4013"]()
    files, _ = _generate("DSPIC30F4013", [_assign(f30, "RF3", "uart1", "tx"), _assign(f30, "RB3", "gpiob", "3", direction="out")])
    assert "#pragma config FOSFPR = FRC" in files["mcc_generated_files/system/config_bits.c"]
    assert "ADPCFG |= (1u << 3); /* digital (PCFG = 1) */" in files["mcc_generated_files/system/pins.c"]
    assert "RPOR" not in files["mcc_generated_files/system/pins.c"]


@pytest.mark.parametrize("part", ["DSPIC30F4013", "DSPIC33FJ128GP804", "DSPIC33EP512GM710", "DSPIC33CK256MP508"])
def test_generated_project_builds_with_xc16(part, tmp_path):
    xc16, packs = os.environ.get("XC16_DIR"), os.environ.get("MPLAB_PACKS_DIR")
    if not xc16 or not packs:
        pytest.skip("set XC16_DIR and MPLAB_PACKS_DIR to build")
    board = BOARDS[part.lower()]()
    gpio = next(p.name for p in board.pins if p.alt_functions)
    files, _ = _generate(part, [_assign(board, gpio, f"gpio{gpio[1].lower()}", gpio[2:], "led", direction="out")])
    for path, text in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    pack = re.search(r"Microchip/(\S+)", files["xc16.mk"])[1]
    result = subprocess.run(["make", "-f", "xc16.mk", f"XC16={xc16}", f"DFP={Path(packs) / pack}"],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert list((tmp_path / "build").glob("*.hex"))


# ── 8-bit PIC12F / PIC16F / PIC18F (XC8) ─────────────────────────────

def test_device_data_covers_the_8_bit_families():
    families = {data["family"] for data in devices().values()}
    assert {"PIC12F", "PIC16F", "PIC18F"} <= families
    assert {"pic16f18446", "pic18f47q43", "pic18f27j53", "pic12f675", "pic16f877a"} <= set(BOARDS)
    assert BOARDS["pic16f18446"].summary["pin_count"] == 20


def test_8_bit_board_has_port_based_pps():
    board = build_board("PIC16F18446")
    rb5 = next(p for p in board.pins if p.name == "RB5")
    alts = {(a.name, a.function_id, a.peripheral, a.signal) for a in rb5.alt_functions}
    assert ("TX1 (RB5)", 0x0F, "uart1", "tx") in alts
    assert ("RX1 (RB5)", PPS_INPUT, "uart1", "rx") in alts
    assert ("ANB5", 0, "adc", "anb5") in alts
    # RX1 at its reset pin is offered through PPS only, not as a fixed function
    assert not any(a.name == "RX1" for a in rb5.alt_functions)
    gp = build_board("PIC12F675")
    assert any(p.name == "GP2" and any(a.name == "GPIO2" for a in p.alt_functions) for p in gp.pins)


def test_pic16_pps_eusart_and_pins():
    board = BOARDS["pic16f18446"]()
    files, meta = _generate("PIC16F18446", [
        _assign(board, "RB7", "uart1", "tx", "console_tx"),
        _assign(board, "RB5", "uart1", "rx"),
        _assign(board, "RA2", "gpioa", "2", "led", direction="out", bias_pull_up=True),
        _assign(board, "RC0", "adc", "anc0"),
    ])
    assert meta["family"] == "pic" and meta["sdk"].startswith("MPLAB XC8")
    pins = files["mcc_generated_files/system/pins.c"]
    assert "PPSLOCKbits.PPSLOCKED = 0;" in pins
    assert "RB7PPS = 0x0F;" in pins and "RX1PPS = 0x0D;" in pins      # RB5 = port 1, bit 5
    assert "TRISA = 0xFB;" in pins and "WPUA = 0x04;" in pins and "ANSELC = 0x01;" in pins
    assert "#define IO_LED_Toggle()         (LATAbits.LATA2 ^= 1)" in files["mcc_generated_files/system/pins.h"]
    uart = files["mcc_generated_files/uart/uart1.c"]
    assert "BAUD1CONbits.BRG16 = 1;" in uart and "SP1BRGL = 0x22;" in uart and "RC1STA = 0x90;" in uart
    assert "OSCFRQ = 0x05;" in files["mcc_generated_files/system/clock.c"]
    assert "#define _XTAL_FREQ 16000000UL" in files["mcc_generated_files/system/clock.h"]
    config = files["mcc_generated_files/system/config_bits.c"]
    assert "#pragma config RSTOSC = HFINT1" in config and "#pragma config WDTE = OFF" in config
    assert "<languageToolchain>XC8</languageToolchain>" in files["nbproject/configurations.xml"]
    assert "CPU := 16F18446" in files["xc8.mk"] and "xc16.mk" not in files
    assert "make -f xc8.mk" in files["README.md"]


def test_pic18_new_uart_spi_and_rp_pps():
    q43 = BOARDS["pic18f47q43"]()
    files, _ = _generate("PIC18F47Q43", [
        _assign(q43, "RC6", "uart1", "tx"), _assign(q43, "RC7", "uart1", "rx"),
        _assign(q43, "RC3", "spi1", "sck", pps=True), _assign(q43, "RC5", "spi1", "sdo"),
    ])
    uart = files["mcc_generated_files/uart/uart1.c"]
    assert "U1CON0 = 0xB0;" in uart and "U1FIFObits.TXBF" in uart
    assert "U1RXPPS = 0x17;" in files["mcc_generated_files/system/pins.c"]
    assert "SPI1CON0 = 0x83;" in files["mcc_generated_files/spi/spi1.c"]

    j53 = BOARDS["pic18f27j53"]()
    tx = next(p for p in j53.pins for a in p.alt_functions if a.name.startswith("TX2 (RP"))
    rx = next(p for p in j53.pins if p.name != tx.name for a in p.alt_functions if a.name.startswith("RX2 (RP"))
    files, _ = _generate("PIC18F27J53", [_assign(j53, tx.name, "uart2", "tx"), _assign(j53, rx.name, "uart2", "rx")])
    pins = files["mcc_generated_files/system/pins.c"]
    assert re.search(r"RPOR\d+ = 6; /\* RP\d+ \(R..\) <- TX2 \*/", pins)
    assert re.search(r"RPINR16 = \d+; /\* RX2 <- RP", pins)
    assert "RCSTA2 = 0x90;" in files["mcc_generated_files/uart/uart2.c"]
    assert "OSCCONbits.IRCF = 0x7; /* 8 MHz */" in files["mcc_generated_files/system/clock.c"]


def test_older_8_bit_parts():
    p675 = BOARDS["pic12f675"]()
    files, _ = _generate("PIC12F675", [_assign(p675, "GP2", "gpio", "2", "led", direction="out"),
                                       _assign(p675, "GP0", "adc", "an0")])
    pins = files["mcc_generated_files/system/pins.c"]
    assert "TRISIO = 0xFB;" in pins and "ANSELbits.ANS0 = 1;" in pins and "ANSELbits.ANS1 = 0;" in pins
    assert "CMCON = 0x07;" in pins
    assert "#pragma config FOSC = INTRCIO" in files["mcc_generated_files/system/config_bits.c"]

    p877 = BOARDS["pic16f877a"]()
    files, meta = _generate("PIC16F877A", [_assign(p877, "RC6", "uart1", "tx"), _assign(p877, "RC7", "uart1", "rx"),
                                           _assign(p877, "RC3", "i2c1", "scl"), _assign(p877, "RC4", "i2c1", "sda")])
    assert "ADCON1 = 0x06;" in files["mcc_generated_files/system/pins.c"]
    assert "#pragma config FOSC = HS" in files["mcc_generated_files/system/config_bits.c"]
    assert "SSPADD = 49;" in files["mcc_generated_files/i2c/i2c1.c"]            # 20 MHz / (4 * 100 kHz) - 1
    assert "SPBRG = 0x0A;" in files["mcc_generated_files/uart/uart1.c"]         # 115200 at 20 MHz, BRGH = 1
    assert any("20 MHz crystal" in w for w in meta["warnings"])


@pytest.mark.parametrize("part", ["PIC12F675", "PIC16F877A", "PIC16F18446", "PIC18F4550", "PIC18F27J53",
                                  "PIC18F45K22", "PIC18F47Q43"])
def test_generated_project_builds_with_xc8(part, tmp_path):
    xc8 = os.environ.get("XC8_DIR")
    packs = os.environ.get("XC8_PACKS_DIR") or os.environ.get("MPLAB_PACKS_DIR")
    if not xc8 or not packs:
        pytest.skip("set XC8_DIR and XC8_PACKS_DIR (or MPLAB_PACKS_DIR) to build")
    board = BOARDS[part.lower()]()
    gpio = next(p for p in board.pins if any(a.function_id == -1 for a in p.alt_functions))
    alt = next(a for a in gpio.alt_functions if a.function_id == -1)
    assigns = [_assign(board, gpio.name, alt.peripheral, alt.signal, "led", direction="out")]
    for signal in ("tx", "rx"):
        pin = next((p for p in board.pins if p.name != gpio.name and
                    any(a.peripheral == "uart1" and a.signal == signal for a in p.alt_functions)), None)
        if pin and pin.name not in {a.pin_name for a in assigns}:
            assigns.append(_assign(board, pin.name, "uart1", signal))
    files, _ = _generate(part, assigns)
    for path, text in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    pack = re.search(r"Microchip/(\S+)", files["xc8.mk"])[1]
    result = subprocess.run(["make", "-f", "xc8.mk", f"XC8={xc8}", f"DFP={Path(packs) / pack}"],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert list((tmp_path / "build").glob("*.hex"))
