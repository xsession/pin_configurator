"""
MSPM0G3507 – 48-pin LQFP (package code PT) board definition for the Zephyr Pin Configurator.

Pin positions, PINCM indices and pin functions come from TI data:

- package pinout and analog functions: TI SysConfig device data (``MSPM0G350X``,
  package ``LQFP-48(PT)``), also in ``src/data/mspm0_pinmux.json``;
- digital function numbers: ``IOMUX_PINCMx_PF_*`` in the MSPM0 SDK header
  ``ti/devices/msp/m0p/mspm0g350x.h``. Zephyr's ``MSP_PINMUX(pincm, function)``
  uses the same numbers.

PINCM register index is 1-based. Function 0 is analog, 1 is GPIO.
``tests/test_board_pin_data.py`` checks this table against the TI data.
"""

from src.board_schema import (
    BoardDef, Pin, AltFunction, Peripheral,
    PinKind, PinSide,
)


def _io(number, name, port, gpio, side, pincm, alts, default="Reset"):
    """Shorthand for an I/O pin with alt-functions."""
    return Pin(
        number=number,
        name=name,
        port=port,
        gpio_num=gpio,
        kind=PinKind.IO,
        side=side,
        default_function=default,
        alt_functions=[
            AltFunction(
                function_id=fid,
                pincm=pincm,
                name=n,
                peripheral=per,
                signal=sig,
                direction=d,
            )
            for fid, n, per, sig, d in alts
        ],
    )


def _pwr(number, name, side):
    return Pin(number=number, name=name, kind=PinKind.PWR, side=side)


def _gnd(number, name, side):
    return Pin(number=number, name=name, kind=PinKind.GND, side=side)


def _spec(number, name, side, default=""):
    return Pin(number=number, name=name, kind=PinKind.SPEC, side=side,
               default_function=default or name)


# ── Alt-function tuples: (function_id, label, peripheral, signal, dir) ─

# Convenience aliases for function codes
_AF = lambda fid, label, periph, sig, d="io": (fid, label, periph, sig, d)
_GPIO = lambda port, bit: _AF(1, f"GPIO{port}{bit}", f"gpio{port.lower()}", f"{bit}", "io")
_ANA  = lambda label, periph, sig: _AF(0, label, periph, sig, "analog")


def build_mspm0g3507_48qfp() -> BoardDef:
    """
    Return the full MSPM0G3507 48-QFP board definition.

    Pin numbering follows the 48-QFP package:
    PA5/PA6 double as the HFXT crystal pins (HFXIN/HFXOUT).

      Left   (top→bottom): pins 1-12
      Bottom (left→right): pins 13-24
      Right  (bottom→top): pins 25-36
      Top    (right→left): pins 37-48
    """
    L, B, R, T = PinSide.LEFT, PinSide.BOTTOM, PinSide.RIGHT, PinSide.TOP

    pins: list[Pin] = [
        # ═══ LEFT SIDE (pins 1–12, top to bottom) ═══
        _io(1, "PA0", "A", 0, L, 1, [
            _GPIO("A", 0),
            _AF(2, "UART0_TX", "uart0", "tx", "out"),
            _AF(3, "I2C0_SDA", "i2c0", "sda", "io"),
            _AF(4, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(6, "TIMG8_CCP1", "timg8", "ccp1", "out"),
        ]),
        _io(2, "PA1", "A", 1, L, 2, [
            _GPIO("A", 1),
            _AF(2, "UART0_RX", "uart0", "rx", "in"),
            _AF(3, "I2C0_SCL", "i2c0", "scl", "io"),
            _AF(4, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(6, "TIMG8_IDX", "timg8", "idx", "in"),
            _AF(7, "TIMG8_CCP0", "timg8", "ccp0", "out"),
        ]),
        _io(3, "PA28", "A", 28, L, 3, [
            _GPIO("A", 28),
            _AF(2, "UART0_TX", "uart0", "tx", "out"),
            _AF(3, "I2C0_SDA", "i2c0", "sda", "io"),
            _AF(4, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(6, "TIMG7_CCP0", "timg7", "ccp0", "out"),
            _AF(7, "TIMA1_CCP0", "tima1", "ccp0", "out"),
        ]),
        _spec(4, "NRST", L, "NRST"),
        _io(5, "PA31", "A", 31, L, 6, [
            _GPIO("A", 31),
            _AF(2, "UART0_RX", "uart0", "rx", "in"),
            _AF(3, "I2C0_SCL", "i2c0", "scl", "io"),
            _AF(4, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
            _AF(5, "TIMG12_CCP1", "timg12", "ccp1", "out"),
            _AF(7, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(8, "TIMA1_CCP1", "tima1", "ccp1", "out"),
        ]),
        _pwr(6, "VDD", L),
        _gnd(7, "VSS", L),
        _io(8, "PA2", "A", 2, L, 7, [
            _GPIO("A", 2),
            _AF(2, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(3, "SPI0_CS0", "spi0", "cs0", "out"),
            _AF(4, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(5, "SPI1_CS0", "spi1", "cs0", "out"),
        ]),
        _io(9, "PA3", "A", 3, L, 8, [
            _GPIO("A", 3),
            _AF(2, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(3, "SPI0_CS1_POCI1", "spi0", "cs1", "out"),
            _AF(4, "UART2_CTS", "uart2", "cts", "in"),
            _AF(5, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(6, "COMP1_OUT", "comp1", "out", "out"),
            _AF(7, "TIMG7_CCP0", "timg7", "ccp0", "out"),
            _AF(8, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(9, "I2C1_SDA", "i2c1", "sda", "io"),
        ]),
        _io(10, "PA4", "A", 4, L, 9, [
            _GPIO("A", 4),
            _AF(2, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(4, "UART2_RTS", "uart2", "rts", "out"),
            _AF(5, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(7, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(8, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
            _AF(9, "I2C1_SCL", "i2c1", "scl", "io"),
        ]),
        _io(11, "PA5", "A", 5, L, 10, [
            _GPIO("A", 5),
            _AF(2, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(3, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(5, "TIMG0_CCP0", "timg0", "ccp0", "out"),
            _AF(6, "TIMG6_CCP0", "timg6", "ccp0", "out"),
        ]),
        _io(12, "PA6", "A", 6, L, 11, [
            _GPIO("A", 6),
            _AF(2, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(5, "TIMG0_CCP1", "timg0", "ccp1", "out"),
            _AF(7, "TIMG6_CCP1", "timg6", "ccp1", "out"),
            _AF(8, "TIMA0_CCP2_CMPL", "tima0", "ccp2_cmpl", "out"),
        ]),
        # ═══ BOTTOM SIDE (pins 13–24, left to right) ═══
        _io(13, "PA7", "A", 7, B, 14, [
            _GPIO("A", 7),
            _AF(2, "COMP0_OUT", "comp0", "out", "out"),
            _AF(4, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(5, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(6, "TIMG8_IDX", "timg8", "idx", "in"),
            _AF(7, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(8, "TIMA0_CCP1", "tima0", "ccp1", "out"),
        ]),
        _io(14, "PB2", "B", 2, B, 15, [
            _GPIO("B", 2),
            _AF(2, "UART3_TX", "uart3", "tx", "out"),
            _AF(3, "UART2_CTS", "uart2", "cts", "in"),
            _AF(4, "I2C1_SCL", "i2c1", "scl", "io"),
            _AF(5, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(6, "UART1_CTS", "uart1", "cts", "in"),
            _AF(7, "TIMG6_CCP0", "timg6", "ccp0", "out"),
            _AF(8, "TIMA1_CCP0", "tima1", "ccp0", "out"),
        ]),
        _io(15, "PB3", "B", 3, B, 16, [
            _GPIO("B", 3),
            _AF(2, "UART3_RX", "uart3", "rx", "in"),
            _AF(3, "UART2_RTS", "uart2", "rts", "out"),
            _AF(4, "I2C1_SDA", "i2c1", "sda", "io"),
            _AF(5, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
            _AF(6, "UART1_RTS", "uart1", "rts", "out"),
            _AF(7, "TIMG6_CCP1", "timg6", "ccp1", "out"),
            _AF(8, "TIMA1_CCP1", "tima1", "ccp1", "out"),
        ]),
        _io(16, "PA8", "A", 8, B, 19, [
            _GPIO("A", 8),
            _AF(2, "UART1_TX", "uart1", "tx", "out"),
            _AF(3, "SPI0_CS0", "spi0", "cs0", "out"),
            _AF(4, "UART0_RTS", "uart0", "rts", "out"),
            _AF(5, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(6, "TIMA1_CCP0_CMPL", "tima1", "ccp0_cmpl", "out"),
        ]),
        _io(17, "PA9", "A", 9, B, 20, [
            _GPIO("A", 9),
            _AF(2, "UART1_RX", "uart1", "rx", "in"),
            _AF(3, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(4, "UART0_CTS", "uart0", "cts", "in"),
            _AF(5, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(7, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
            _AF(8, "TIMA1_CCP1_CMPL", "tima1", "ccp1_cmpl", "out"),
        ]),
        _io(18, "PA10", "A", 10, B, 21, [
            _GPIO("A", 10),
            _AF(2, "UART0_TX", "uart0", "tx", "out"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(4, "I2C0_SDA", "i2c0", "sda", "io"),
            _AF(5, "TIMA1_CCP0", "tima1", "ccp0", "out"),
            _AF(6, "TIMG12_CCP0", "timg12", "ccp0", "out"),
            _AF(7, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(8, "I2C1_SDA", "i2c1", "sda", "io"),
        ]),
        _io(19, "PA11", "A", 11, B, 22, [
            _GPIO("A", 11),
            _AF(2, "UART0_RX", "uart0", "rx", "in"),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "I2C0_SCL", "i2c0", "scl", "io"),
            _AF(5, "TIMA1_CCP1", "tima1", "ccp1", "out"),
            _AF(6, "COMP0_OUT", "comp0", "out", "out"),
            _AF(7, "TIMA0_CCP2_CMPL", "tima0", "ccp2_cmpl", "out"),
            _AF(8, "I2C1_SCL", "i2c1", "scl", "io"),
        ]),
        _io(20, "PB6", "B", 6, B, 23, [
            _GPIO("B", 6),
            _AF(2, "UART1_TX", "uart1", "tx", "out"),
            _AF(3, "SPI1_CS0", "spi1", "cs0", "out"),
            _AF(4, "SPI0_CS1_POCI1", "spi0", "cs1", "out"),
            _AF(5, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(6, "UART2_CTS", "uart2", "cts", "in"),
            _AF(7, "TIMG6_CCP0", "timg6", "ccp0", "out"),
            _AF(8, "TIMA1_CCP0_CMPL", "tima1", "ccp0_cmpl", "out"),
        ]),
        _io(21, "PB7", "B", 7, B, 24, [
            _GPIO("B", 7),
            _AF(2, "UART1_RX", "uart1", "rx", "in"),
            _AF(3, "SPI1_POCI", "spi1", "poci", "in"),
            _AF(4, "SPI0_CS2_POCI2", "spi0", "cs2", "out"),
            _AF(5, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(6, "UART2_RTS", "uart2", "rts", "out"),
            _AF(7, "TIMG6_CCP1", "timg6", "ccp1", "out"),
            _AF(8, "TIMA1_CCP1_CMPL", "tima1", "ccp1_cmpl", "out"),
        ]),
        _io(22, "PB8", "B", 8, B, 25, [
            _GPIO("B", 8),
            _AF(2, "UART1_CTS", "uart1", "cts", "in"),
            _AF(3, "SPI1_PICO", "spi1", "pico", "out"),
            _AF(4, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(5, "COMP1_OUT", "comp1", "out", "out"),
        ]),
        _io(23, "PB9", "B", 9, B, 26, [
            _GPIO("B", 9),
            _AF(2, "UART1_RTS", "uart1", "rts", "out"),
            _AF(3, "SPI1_SCLK", "spi1", "sclk", "out"),
            _AF(4, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(5, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
        ]),
        _io(24, "PB14", "B", 14, B, 31, [
            _GPIO("B", 14),
            _AF(2, "SPI1_CS3_CD_POCI3", "spi1", "cs3", "out"),
            _AF(3, "SPI1_POCI", "spi1", "poci", "in"),
            _AF(4, "SPI0_CS3_CD_POCI3", "spi0", "cs3", "out"),
            _AF(5, "TIMG12_CCP1", "timg12", "ccp1", "out"),
            _AF(6, "TIMG8_IDX", "timg8", "idx", "in"),
            _AF(7, "TIMA0_CCP0", "tima0", "ccp0", "out"),
        ]),
        # ═══ RIGHT SIDE (pins 25–36, bottom to top) ═══
        _io(25, "PB15", "B", 15, R, 32, [
            _GPIO("B", 15),
            _AF(2, "UART2_TX", "uart2", "tx", "out"),
            _AF(3, "SPI1_PICO", "spi1", "pico", "out"),
            _AF(4, "UART3_CTS", "uart3", "cts", "in"),
            _AF(5, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(6, "TIMG7_CCP0", "timg7", "ccp0", "out"),
        ]),
        _io(26, "PB16", "B", 16, R, 33, [
            _GPIO("B", 16),
            _AF(2, "UART2_RX", "uart2", "rx", "in"),
            _AF(3, "SPI1_SCLK", "spi1", "sclk", "out"),
            _AF(4, "UART3_RTS", "uart3", "rts", "out"),
            _AF(5, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(6, "TIMG7_CCP1", "timg7", "ccp1", "out"),
        ]),
        _io(27, "PA12", "A", 12, R, 34, [
            _GPIO("A", 12),
            _AF(2, "UART3_CTS", "uart3", "cts", "in"),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "TIMG0_CCP0", "timg0", "ccp0", "out"),
            _AF(5, "CANFD0_CANTX", "can0", "tx", "out"),
            _AF(6, "TIMA0_CCP3", "tima0", "ccp3", "out"),
        ]),
        _io(28, "PA13", "A", 13, R, 35, [
            _GPIO("A", 13),
            _AF(2, "UART3_RTS", "uart3", "rts", "out"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(4, "UART3_RX", "uart3", "rx", "in"),
            _AF(5, "TIMG0_CCP1", "timg0", "ccp1", "out"),
            _AF(6, "CANFD0_CANRX", "can0", "rx", "in"),
            _AF(7, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
        ]),
        _io(29, "PA14", "A", 14, R, 36, [
            _GPIO("A", 14),
            _ANA("ADC0_CH12", "adc0", "ch12"),
            _AF(2, "UART0_CTS", "uart0", "cts", "in"),
            _AF(3, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(4, "UART3_TX", "uart3", "tx", "out"),
            _AF(5, "TIMG12_CCP0", "timg12", "ccp0", "out"),
        ]),
        _io(30, "PA15", "A", 15, R, 37, [
            _GPIO("A", 15),
            _ANA("ADC1_CH0", "adc1", "ch0"),
            _ANA("DAC0_OUT", "dac0", "out"),
            _AF(2, "UART0_RTS", "uart0", "rts", "out"),
            _AF(3, "SPI1_CS2_POCI2", "spi1", "cs2", "out"),
            _AF(4, "I2C1_SCL", "i2c1", "scl", "io"),
            _AF(5, "TIMA1_CCP0", "tima1", "ccp0", "out"),
            _AF(6, "TIMG8_IDX", "timg8", "idx", "in"),
            _AF(7, "TIMA1_CCP0_CMPL", "tima1", "ccp0_cmpl", "out"),
            _AF(8, "TIMA0_CCP2", "tima0", "ccp2", "out"),
        ]),
        _io(31, "PA16", "A", 16, R, 38, [
            _GPIO("A", 16),
            _ANA("ADC1_CH1", "adc1", "ch1"),
            _AF(2, "COMP2_OUT", "comp2", "out", "out"),
            _AF(3, "SPI1_POCI", "spi1", "poci", "in"),
            _AF(4, "I2C1_SDA", "i2c1", "sda", "io"),
            _AF(5, "TIMA1_CCP1", "tima1", "ccp1", "out"),
            _AF(6, "TIMA1_CCP1_CMPL", "tima1", "ccp1_cmpl", "out"),
            _AF(7, "TIMA0_CCP2_CMPL", "tima0", "ccp2_cmpl", "out"),
        ]),
        _io(32, "PA17", "A", 17, R, 39, [
            _GPIO("A", 17),
            _ANA("ADC1_CH2", "adc1", "ch2"),
            _AF(2, "UART1_TX", "uart1", "tx", "out"),
            _AF(3, "SPI1_SCLK", "spi1", "sclk", "out"),
            _AF(4, "I2C1_SCL", "i2c1", "scl", "io"),
            _AF(5, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(6, "TIMG7_CCP0", "timg7", "ccp0", "out"),
            _AF(7, "TIMA1_CCP0", "tima1", "ccp0", "out"),
        ]),
        _io(33, "PA18", "A", 18, R, 40, [
            _GPIO("A", 18),
            _ANA("ADC1_CH3", "adc1", "ch3"),
            _AF(2, "UART1_RX", "uart1", "rx", "in"),
            _AF(3, "SPI1_PICO", "spi1", "pico", "out"),
            _AF(4, "I2C1_SDA", "i2c1", "sda", "io"),
            _AF(5, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
            _AF(6, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(7, "TIMA1_CCP1", "tima1", "ccp1", "out"),
        ]),
        _io(34, "PA19", "A", 19, R, 41, [
            _GPIO("A", 19),
        ]),
        _io(35, "PA20", "A", 20, R, 42, [
            _GPIO("A", 20),
        ]),
        _io(36, "PB17", "B", 17, R, 43, [
            _GPIO("B", 17),
            _ANA("ADC1_CH4", "adc1", "ch4"),
            _AF(2, "UART2_TX", "uart2", "tx", "out"),
            _AF(3, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(4, "SPI1_CS1_POCI1", "spi1", "cs1", "out"),
            _AF(5, "TIMA1_CCP0", "tima1", "ccp0", "out"),
            _AF(6, "TIMA0_CCP2", "tima0", "ccp2", "out"),
        ]),
        # ═══ TOP SIDE (pins 37–48, right to left) ═══
        _io(37, "PB18", "B", 18, T, 44, [
            _GPIO("B", 18),
            _ANA("ADC1_CH5", "adc1", "ch5"),
            _AF(2, "UART2_RX", "uart2", "rx", "in"),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "SPI1_CS2_POCI2", "spi1", "cs2", "out"),
            _AF(5, "TIMA1_CCP1", "tima1", "ccp1", "out"),
            _AF(6, "TIMA0_CCP2_CMPL", "tima0", "ccp2_cmpl", "out"),
        ]),
        _io(38, "PB19", "B", 19, T, 45, [
            _GPIO("B", 19),
            _ANA("ADC1_CH6", "adc1", "ch6"),
            _AF(2, "COMP2_OUT", "comp2", "out", "out"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(4, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(5, "UART0_CTS", "uart0", "cts", "in"),
            _AF(6, "TIMG7_CCP1", "timg7", "ccp1", "out"),
        ]),
        _io(39, "PA21", "A", 21, T, 46, [
            _GPIO("A", 21),
            _ANA("ADC0_CH8", "adc0", "ch8"),
            _ANA("ADC1_CH7", "adc1", "ch7"),
            _AF(2, "UART2_TX", "uart2", "tx", "out"),
            _AF(3, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(4, "UART1_CTS", "uart1", "cts", "in"),
            _AF(5, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(6, "TIMG6_CCP0", "timg6", "ccp0", "out"),
        ]),
        _io(40, "PA22", "A", 22, T, 47, [
            _GPIO("A", 22),
            _ANA("ADC0_CH7", "adc0", "ch7"),
            _ANA("ADC1_CH8", "adc1", "ch8"),
            _AF(2, "UART2_RX", "uart2", "rx", "in"),
            _AF(3, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(4, "UART1_RTS", "uart1", "rts", "out"),
            _AF(5, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(7, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
            _AF(8, "TIMG6_CCP1", "timg6", "ccp1", "out"),
        ]),
        _io(41, "PB20", "B", 20, T, 48, [
            _GPIO("B", 20),
            _ANA("ADC0_CH6", "adc0", "ch6"),
            _AF(2, "SPI0_CS2_POCI2", "spi0", "cs2", "out"),
            _AF(3, "SPI1_CS0", "spi1", "cs0", "out"),
            _AF(4, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(5, "TIMG12_CCP0", "timg12", "ccp0", "out"),
            _AF(7, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(8, "TIMA1_CCP1_CMPL", "tima1", "ccp1_cmpl", "out"),
        ]),
        _io(42, "PB24", "B", 24, T, 52, [
            _GPIO("B", 24),
            _ANA("ADC0_CH5", "adc0", "ch5"),
            _AF(2, "SPI0_CS3_CD_POCI3", "spi0", "cs3", "out"),
            _AF(3, "SPI0_CS1_POCI1", "spi0", "cs1", "out"),
            _AF(4, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(5, "TIMG12_CCP1", "timg12", "ccp1", "out"),
            _AF(6, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
            _AF(7, "TIMA1_CCP0_CMPL", "tima1", "ccp0_cmpl", "out"),
        ]),
        _io(43, "PA23", "A", 23, T, 53, [
            _GPIO("A", 23),
            _AF(2, "UART2_TX", "uart2", "tx", "out"),
            _AF(3, "SPI0_CS3_CD_POCI3", "spi0", "cs3", "out"),
            _AF(4, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(5, "TIMG0_CCP0", "timg0", "ccp0", "out"),
            _AF(6, "UART3_CTS", "uart3", "cts", "in"),
            _AF(7, "TIMG7_CCP0", "timg7", "ccp0", "out"),
            _AF(8, "TIMG8_CCP0", "timg8", "ccp0", "out"),
        ]),
        _io(44, "PA24", "A", 24, T, 54, [
            _GPIO("A", 24),
            _ANA("ADC0_CH3", "adc0", "ch3"),
            _AF(2, "UART2_RX", "uart2", "rx", "in"),
            _AF(3, "SPI0_CS2_POCI2", "spi0", "cs2", "out"),
            _AF(4, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
            _AF(5, "TIMG0_CCP1", "timg0", "ccp1", "out"),
            _AF(6, "UART3_RTS", "uart3", "rts", "out"),
            _AF(7, "TIMG7_CCP1", "timg7", "ccp1", "out"),
            _AF(8, "TIMA1_CCP1", "tima1", "ccp1", "out"),
        ]),
        _io(45, "PA25", "A", 25, T, 55, [
            _GPIO("A", 25),
            _ANA("ADC0_CH2", "adc0", "ch2"),
            _AF(2, "UART3_RX", "uart3", "rx", "in"),
            _AF(3, "SPI1_CS3_CD_POCI3", "spi1", "cs3", "out"),
            _AF(4, "TIMG12_CCP1", "timg12", "ccp1", "out"),
            _AF(5, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(6, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
        ]),
        _io(46, "PA26", "A", 26, T, 59, [
            _GPIO("A", 26),
            _ANA("ADC0_CH1", "adc0", "ch1"),
            _AF(2, "UART3_TX", "uart3", "tx", "out"),
            _AF(3, "SPI1_CS0", "spi1", "cs0", "out"),
            _AF(4, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(6, "CANFD0_CANTX", "can0", "tx", "out"),
            _AF(7, "TIMG7_CCP0", "timg7", "ccp0", "out"),
        ]),
        _io(47, "PA27", "A", 27, T, 60, [
            _GPIO("A", 27),
            _ANA("ADC0_CH0", "adc0", "ch0"),
            _AF(3, "SPI1_CS1_POCI1", "spi1", "cs1", "out"),
            _AF(4, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(6, "CANFD0_CANRX", "can0", "rx", "in"),
            _AF(7, "TIMG7_CCP1", "timg7", "ccp1", "out"),
        ]),
        _spec(48, "VCORE", T, "VCORE"),
    ]

    peripherals = [
        Peripheral("gpioa", "GPIO A", "ti,mspm0-gpio", [], "0x400a0000", "&gpioa"),
        Peripheral("gpiob", "GPIO B", "ti,mspm0-gpio", [], "0x400a2000", "&gpiob"),
        Peripheral("uart0", "UART 0", "ti,mspm0-uart", ["tx", "rx"], "0x40108000", "&uart0"),
        Peripheral("uart1", "UART 1", "ti,mspm0-uart", ["tx", "rx"], "0x40100000", "&uart1"),
        Peripheral("uart2", "UART 2", "ti,mspm0-uart", ["tx", "rx"], "0x40102000", "&uart2"),
        Peripheral("uart3", "UART 3", "ti,mspm0-uart", ["tx", "rx"], "0x40500000", "&uart3"),
        Peripheral("spi0",  "SPI 0",  "ti,mspm0-spi",  ["sclk", "pico", "poci", "cs0"], "", "&spi0"),
        Peripheral("spi1",  "SPI 1",  "ti,mspm0-spi",  ["sclk", "pico", "poci", "cs0"], "", "&spi1"),
        Peripheral("i2c0",  "I2C 0",  "ti,mspm0-i2c",  ["scl", "sda"], "", "&i2c0"),
        Peripheral("i2c1",  "I2C 1",  "ti,mspm0-i2c",  ["scl", "sda"], "", "&i2c1"),
        Peripheral("can0",  "CAN 0",  "ti,mspm0-can",  ["tx", "rx"], "", "&can0"),
        Peripheral("tima0", "Timer A0 (PWM)", "ti,mspm0-timer-pwm", ["ccp0", "ccp1", "ccp2", "ccp3"], "0x40860000", "&tima0"),
        Peripheral("tima1", "Timer A1 (PWM)", "ti,mspm0-timer-pwm", ["ccp0", "ccp1"], "0x40862000", "&tima1"),
        Peripheral("timg0", "Timer G0", "ti,mspm0-timer", ["ccp0", "ccp1"], "0x40084000", "&timg0"),
        Peripheral("timg6", "Timer G6", "ti,mspm0-timer", ["ccp0", "ccp1"], "0x40868000", "&timg6"),
        Peripheral("timg7", "Timer G7", "ti,mspm0-timer", ["ccp0", "ccp1"], "0x4086a000", "&timg7"),
        Peripheral("timg8", "Timer G8", "ti,mspm0-timer", ["ccp0", "ccp1"], "0x40090000", "&timg8"),
        Peripheral("timg12","Timer G12","ti,mspm0-timer", ["ccp0", "ccp1"], "0x40870000", "&timg12"),
        Peripheral("adc0",  "ADC 0",   "ti,mspm0-adc",  ["ch0","ch1","ch2","ch3","ch5","ch6","ch7","ch8","ch12"], "", "&adc0"),
        Peripheral("adc1",  "ADC 1",   "ti,mspm0-adc",  ["ch0","ch1","ch2","ch3","ch4","ch5","ch6","ch7","ch8"], "", "&adc1"),
        Peripheral("dac0",  "DAC 0",   "ti,mspm0-dac",  ["out"], "", "&dac0"),
        Peripheral("comp0", "Comp 0",  "ti,mspm0-comp", ["out"], "", "&comp0"),
        Peripheral("comp1", "Comp 1",  "ti,mspm0-comp", ["out"], "", "&comp1"),
        Peripheral("comp2", "Comp 2",  "ti,mspm0-comp", ["out"], "", "&comp2"),
    ]

    return BoardDef(
        soc="MSPM0G3507",
        board="lp_mspm0g3507",
        vendor="ti",
        package="QFP-48",
        pin_count=48,
        pins=pins,
        peripherals=peripherals,
        dts_soc_include="<ti/mspm0/g/mspm0g3507.dtsi>",
        dts_pinctrl_include="<ti/mspm0g1x0x_g3x0x/mspm0g350x-pinctrl.dtsi>",
        pinctrl_header="mspm0-pinctrl.h",
        flash_size_kb=128,
        sram_size_kb=32,
        clock_hz=80_000_000,
    )
