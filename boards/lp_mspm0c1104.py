"""
MSPM0C1104 - 20-pin VSSOP (package code DGS20): the LP-MSPM0C1104 LaunchPad's chip.

Pin positions, PINCM indices and pin functions come from TI data (generated with
``scripts/maintenance/generate_mspm0_board_pins.py <sdk> <sysconfig> MSPM0C110X "VSSOP-20(DGS20)"``):

- package pinout and analog functions: TI SysConfig device data (``MSPM0C110X``,
  package ``VSSOP-20(DGS20)``), also in ``src/data/mspm0_pinmux.json``;
- digital function numbers: ``IOMUX_PINCMx_PF_*`` in the MSPM0 SDK header
  ``ti/devices/msp/m0p/mspm0c110x.h``.

LaunchPad wiring shown on unassigned pins: LED1 on PA22, S1 on PA16 (to GND, needs a pull-up), UART0 on PA17/PA18
(the XDS110 back channel). PINCM register index is 1-based. Function 0 is analog, 1 is GPIO.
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


_AF = lambda fid, label, periph, sig, d="io": (fid, label, periph, sig, d)
_GPIO = lambda port, bit: _AF(1, f"GPIO{port}{bit}", f"gpio{port.lower()}", f"{bit}", "io")
_ANA  = lambda label, periph, sig: _AF(0, label, periph, sig, "analog")


def build_lp_mspm0c1104() -> BoardDef:
    """The MSPM0C1104 in the 20-pin VSSOP of the LP-MSPM0C1104 LaunchPad (pins 1-10 left, 11-20 right)."""
    L, R = PinSide.LEFT, PinSide.RIGHT

    pins: list[Pin] = [
        # ═══ LEFT SIDE (pins 1–10, top to bottom) ═══
        _io(1, "PA26", "A", 26, L, 27, [
            _GPIO("A", 26),
            _ANA("ADC0_CH1", "adc0", "ch1"),
            _AF(2, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(3, "UART0_RX", "uart0", "rx", "in"),
            _AF(4, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(6, "TIMG14_CCP0", "timg14", "ccp0", "out"),
        ]),
        _io(2, "PA27", "A", 27, L, 28, [
            _GPIO("A", 27),
            _ANA("ADC0_CH0", "adc0", "ch0"),
            _AF(2, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(3, "SPI0_CS3_CD_POCI3", "spi0", "cs3", "out"),
            _AF(4, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
            _AF(5, "UART0_TX", "uart0", "tx", "out"),
            _AF(6, "SPI0_POCI", "spi0", "poci", "in"),
        ]),
        _io(3, "PA28", "A", 28, L, 29, [
            _GPIO("A", 28),
            _ANA("ADC0_CH5", "adc0", "ch5"),
            _AF(2, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(5, "UART0_RX", "uart0", "rx", "in"),
            _AF(7, "TIMG8_IDX", "timg8", "idx", "in"),
        ]),
        _io(4, "PA0", "A", 0, L, 1, [
            _GPIO("A", 0),
            _AF(3, "I2C0_SDA", "i2c0", "sda", "io"),
            _AF(4, "TIMG8_CCP0", "timg8", "ccp0", "out"),
            _AF(5, "SPI0_CS1_POCI1", "spi0", "cs1", "out"),
        ]),
        # PA1 shares the pin with NRST (reset) until NONMAIN configures it as I/O: keep it as NRST to debug and reset
        _io(5, "PA1", "A", 1, L, 2, [
            _GPIO("A", 1),
            _AF(3, "I2C0_SCL", "i2c0", "scl", "io"),
            _AF(4, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(7, "TIMA0_CCP1", "tima0", "ccp1", "out"),
        ], default="NRST"),
        _pwr(6, "VDD", L),
        _gnd(7, "VSS", L),
        _io(8, "PA2", "A", 2, L, 3, [
            _GPIO("A", 2),
            _AF(2, "TIMG8_CCP1", "timg8", "ccp1", "out"),
            _AF(3, "SPI0_CS0", "spi0", "cs0", "out"),
            _AF(4, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(7, "TIMG8_IDX", "timg8", "idx", "in"),
        ]),
        _io(9, "PA4", "A", 4, L, 5, [
            _GPIO("A", 4),
            _AF(2, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(7, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
        ]),
        _io(10, "PA6", "A", 6, L, 7, [
            _GPIO("A", 6),
            _AF(2, "TIMG14_CCP1", "timg14", "ccp1", "out"),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "TIMA0_CCP1", "tima0", "ccp1", "out"),
            _AF(5, "TIMG14_CCP2", "timg14", "ccp2", "out"),
            _AF(6, "SPI0_CS0", "spi0", "cs0", "out"),
        ]),
        # ═══ RIGHT SIDE (pins 11–20, bottom to top) ═══
        _io(11, "PA11", "A", 11, R, 12, [
            _GPIO("A", 11),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "I2C0_SCL", "i2c0", "scl", "io"),
        ]),
        _io(12, "PA16", "A", 16, R, 17, [
            _GPIO("A", 16),
            _ANA("ADC0_CH8", "adc0", "ch8"),
            _AF(2, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
            _AF(4, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(5, "TIMG14_CCP0", "timg14", "ccp0", "out"),
        ], default="S1 button"),
        _io(13, "PA17", "A", 17, R, 18, [
            _GPIO("A", 17),
            _ANA("ADC0_CH9", "adc0", "ch9"),
            _AF(2, "UART0_TX", "uart0", "tx", "out"),
            _AF(3, "TIMA0_CCP0_CMPL", "tima0", "ccp0_cmpl", "out"),
            _AF(4, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(5, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(6, "SPI0_CS1_POCI1", "spi0", "cs1", "out"),
            _AF(7, "TIMA0_CCP3", "tima0", "ccp3", "out"),
        ], default="UART0 TX (XDS110)"),
        _io(14, "PA18", "A", 18, R, 19, [
            _GPIO("A", 18),
            _ANA("ADC0_CH7", "adc0", "ch7"),
            _AF(2, "UART0_RX", "uart0", "rx", "in"),
            _AF(3, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(4, "TIMA0_CCP1_CMPL", "tima0", "ccp1_cmpl", "out"),
            _AF(6, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(7, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
        ], default="UART0 RX (XDS110)"),
        _io(15, "PA19", "A", 19, R, 20, [
            _GPIO("A", 19),
            _AF(3, "SPI0_SCLK", "spi0", "sclk", "out"),
            _AF(4, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(5, "TIMA0_CCP2", "tima0", "ccp2", "out"),
            _AF(6, "TIMG14_CCP0", "timg14", "ccp0", "out"),
            _AF(7, "UART0_CTS", "uart0", "cts", "in"),
        ]),
        _io(16, "PA20", "A", 20, R, 21, [
            _GPIO("A", 20),
            _ANA("ADC0_CH6", "adc0", "ch6"),
            _AF(4, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(5, "TIMA0_CCP2_CMPL", "tima0", "ccp2_cmpl", "out"),
            _AF(6, "TIMA0_CCP0", "tima0", "ccp0", "out"),
            _AF(7, "UART0_RTS", "uart0", "rts", "out"),
        ]),
        _io(17, "PA22", "A", 22, R, 23, [
            _GPIO("A", 22),
            _ANA("ADC0_CH4", "adc0", "ch4"),
            _AF(2, "UART0_RX", "uart0", "rx", "in"),
            _AF(3, "SPI0_POCI", "spi0", "poci", "in"),
            _AF(4, "UART0_RTS", "uart0", "rts", "out"),
            _AF(6, "TIMA0_CCP1", "tima0", "ccp1", "out"),
        ], default="LED1"),
        _io(18, "PA23", "A", 23, R, 24, [
            _GPIO("A", 23),
            _AF(2, "UART0_TX", "uart0", "tx", "out"),
            _AF(3, "SPI0_CS3_CD_POCI3", "spi0", "cs3", "out"),
            _AF(4, "TIMG14_CCP0", "timg14", "ccp0", "out"),
            _AF(5, "UART0_CTS", "uart0", "cts", "in"),
            _AF(6, "TIMA0_CCP3", "tima0", "ccp3", "out"),
            _AF(7, "TIMG14_CCP1", "timg14", "ccp1", "out"),
        ]),
        _io(19, "PA24", "A", 24, R, 25, [
            _GPIO("A", 24),
            _ANA("ADC0_CH3", "adc0", "ch3"),
            _AF(2, "SPI0_CS2_POCI2", "spi0", "cs2", "out"),
            _AF(3, "TIMG14_CCP1", "timg14", "ccp1", "out"),
            _AF(4, "UART0_RTS", "uart0", "rts", "out"),
            _AF(5, "TIMG14_CCP2", "timg14", "ccp2", "out"),
            _AF(6, "TIMA0_CCP3_CMPL", "tima0", "ccp3_cmpl", "out"),
            _AF(7, "UART0_RX", "uart0", "rx", "in"),
        ]),
        _io(20, "PA25", "A", 25, R, 26, [
            _GPIO("A", 25),
            _ANA("ADC0_CH2", "adc0", "ch2"),
            _AF(2, "TIMG14_CCP3", "timg14", "ccp3", "out"),
            _AF(3, "UART0_TX", "uart0", "tx", "out"),
            _AF(4, "SPI0_PICO", "spi0", "pico", "out"),
            _AF(5, "TIMG14_CCP1", "timg14", "ccp1", "out"),
        ]),
    ]

    peripherals = [
        Peripheral("gpioa", "GPIO A", "ti,mspm0-gpio", [], "0x400a0000", "&gpioa"),
        Peripheral("uart0", "UART 0", "ti,mspm0-uart", ["tx", "rx", "rts", "cts"], "0x40108000", "&uart0"),
        Peripheral("spi0",  "SPI 0",  "ti,mspm0-spi",  ["sclk", "pico", "poci", "cs0", "cs1", "cs2", "cs3"],
                   "0x40468000", "&spi0"),
        Peripheral("i2c0",  "I2C 0",  "ti,mspm0-i2c",  ["scl", "sda"], "0x400f0000", "&i2c0"),
        Peripheral("tima0", "Timer A0 (PWM)", "ti,mspm0-timer-pwm",
                   ["ccp0", "ccp1", "ccp2", "ccp3", "ccp0_cmpl", "ccp1_cmpl", "ccp2_cmpl", "ccp3_cmpl"],
                   "0x40860000", "&tima0"),
        Peripheral("timg8", "Timer G8", "ti,mspm0-timer", ["ccp0", "ccp1", "idx"], "0x40090000", "&timg8"),
        Peripheral("timg14", "Timer G14", "ti,mspm0-timer", ["ccp0", "ccp1", "ccp2", "ccp3"], "0x40084000", "&timg14"),
        Peripheral("adc0",  "ADC 0",   "ti,mspm0-adc",  [f"ch{n}" for n in range(10)], "0x40004000", "&adc0"),
    ]

    return BoardDef(
        soc="MSPM0C1104",
        board="lp_mspm0c1104",
        vendor="ti",
        package="VSSOP-20",
        pin_count=20,
        pins=pins,
        peripherals=peripherals,
        dts_soc_include="<ti/mspm0/c/mspm0c1104.dtsi>",
        dts_pinctrl_include="<ti/mspm0c110x/mspm0c110x-pinctrl.dtsi>",
        pinctrl_header="mspm0-pinctrl.h",
        flash_size_kb=16,
        sram_size_kb=1,
        clock_hz=24_000_000,
    )
