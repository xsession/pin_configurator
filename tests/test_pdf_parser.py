# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the PDF parser module (offline, no PDF file required)."""

import sys
import pathlib
import pytest

_PKG_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(_PKG_DIR) not in sys.path:
    sys.path.insert(0, str(_PKG_DIR))

from src.pdf_parser import (
    DatasheetInfo,
    DeviceSummary,
    PackageInfo,
    PackagePin,
    PinMuxEntry,
    _decode_stm32_package_label,
    _extract_summary,
    _finalize_packages,
    _generic_parse_package_table,
    _generic_parse_pinmux_table,
    _norm_periph,
    _stm32_parse_af,
    _stm32_parse_pindef,
)


class TestDataModels:
    """Verify the data model classes can be constructed correctly."""

    def test_pin_mux_entry(self):
        entry = PinMuxEntry(
            pin_name="PA0",
            pincm=1,
            function_id=2,
            function_name="UART0_TX",
            peripheral="uart0",
            signal="tx",
        )
        assert entry.pin_name == "PA0"
        assert entry.function_id == 2
        assert entry.function_name == "UART0_TX"

    def test_package_pin(self):
        pin = PackagePin(
            number=1,
            name="PA0",
            port="A",
            kind="io",
        )
        assert pin.number == 1
        assert pin.name == "PA0"

    def test_package_info(self):
        pkg = PackageInfo(
            name="LQFP48",
            pin_count=48,
            pins=[
                PackagePin(number=i, name=f"P{i}", kind="io")
                for i in range(1, 49)
            ],
        )
        assert pkg.pin_count == 48
        assert len(pkg.pins) == 48

    def test_device_summary(self):
        summary = DeviceSummary(
            soc="MSPM0G3507",
            vendor="TI",
            flash_size_kb=128,
            sram_size_kb=32,
            clock_hz=80_000_000,
        )
        assert summary.soc == "MSPM0G3507"
        assert summary.flash_size_kb == 128

    def test_datasheet_info_construction(self):
        info = DatasheetInfo(
            device=DeviceSummary(
                soc="TEST_MCU",
                vendor="TEST",
                flash_size_kb=256,
                sram_size_kb=64,
                clock_hz=120_000_000,
            ),
            packages=[],
            pin_mux={},
        )
        assert info.device.soc == "TEST_MCU"
        assert len(info.packages) == 0


class TestVendorDetection:
    """Test vendor auto-detection logic from part numbers."""

    @pytest.fixture(autouse=True)
    def _import_module(self):
        """Import the module for vendor detection tests."""
        try:
            from src.datasheet_fetcher import identify_vendor
            self.identify_vendor = identify_vendor
        except ImportError:
            pytest.skip("datasheet_fetcher not available")

    @pytest.mark.parametrize("part_number,expected_vendor", [
        ("STM32F401RE", "stm"),
        ("STM32L476RG", "stm"),
        ("MSPM0G3507", "ti"),
        ("NRF52840", "nordic"),
        ("ESP32", "esp"),
        ("ATSAMD21G18", "microchip"),
    ])
    def test_vendor_identification(self, part_number, expected_vendor):
        """Verify known part numbers map to correct vendors."""
        result = self.identify_vendor(part_number)
        assert result is not None
        vendor_name = result.get("vendor", "") if isinstance(result, dict) else str(result)
        assert expected_vendor.lower() in vendor_name.lower()


class TestGenericFamilyTables:
    @pytest.mark.parametrize(("func_name", "expected"), [
        ("I2S4_CK", ("i2s4", "ck")),
        ("I2S3EXT_SD", ("i2s3ext", "sd")),
        ("USART2_CTS", ("usart2", "cts")),
        ("USB_FS_SOF", ("usb", "fs_sof")),
    ])
    def test_norm_periph_handles_mixed_alnum_prefixes(self, func_name, expected):
        assert _norm_periph(func_name) == expected

    def test_decode_stm32_package_label_uses_longest_reversed_digit_group(self):
        assert _decode_stm32_package_label(")2(671AGBFU") == "UFBGA176"
        assert _decode_stm32_package_label("612AGBFT") == "TFBGA216"

    def test_decode_stm32_package_label_keeps_normal_digit_order(self):
        assert _decode_stm32_package_label("UFBGA176(2)") == "UFBGA176"
        assert _decode_stm32_package_label("TFBGA216") == "TFBGA216"

    def test_summary_prefers_main_sram_over_backup_sram(self):
        texts = [
            "STM32F427xx high performance MCU. Up to 4 Kbytes of backup SRAM.",
            "The devices incorporate up to 256 Kbytes of SRAM and up to 2 Mbytes Flash memory.",
        ]
        summary = _extract_summary(texts, "st")
        assert summary.sram_size_kb == 256

    def test_stm32_pindef_rejoins_wrapped_alt_function_tokens(self):
        tables = [[
            ["Pin number", "Pin name", "", ""],
            ["UFBGA176", "", "Alternate function", ""],
            ["A1", "PA0", "TIM1_\nCH3N,RTC_\nREFIN", ""],
        ]]

        packages, pinmux = _stm32_parse_pindef(tables)

        assert packages and packages[0].name == "UFBGA176"
        names = {entry.function_name for entry in pinmux["PA0"]}
        assert "TIM1_CH3N" in names
        assert "RTC_REFIN" in names
        assert "TIM1_" not in names
        assert "CH3N" not in names

    def test_stm32_parse_af_keeps_slash_delimited_functions_whole(self):
        tables = [[
            ["Port", "Pin", "AF1", "AF2", "AF7"],
            ["", "", "", "", ""],
            ["GPIOA", "PA0", "TIM2_CH1/TIM2_ETR", "TIM5_CH1", "USART2_CTS/RTS"],
        ]]

        pinmux = _stm32_parse_af(tables)

        assert "PA0" in pinmux
        names = {entry.function_name for entry in pinmux["PA0"]}
        assert "TIM2_CH1" in names
        assert "TIM2_ETR" in names
        assert "USART2_CTS" in names
        assert "USART2_RTS" in names
        assert "TIM2_" not in names
        assert "CH1" not in names

    def test_stm32_parse_af_reads_g0_style_tables_and_usart_compound_names(self):
        # G0/G4/U5 data sheets: the pin is in column 0, no sub-header row, names wrap and USART1_RTS_DE_CK is one cell
        tables = [[
            ["Port", "AF0", "AF1", "AF2"],
            ["PA1", "SPI1_SCK/\nI2S1_CK", "USART2_RTS\n_DE_CK", "TIM2_CH2"],
            ["PA12", "SPI1_MOSI/\nI2S1_SD", "USART1_RTS\n_DE_CK", "LPUART1_RTS\n_DE"],
        ]]

        pinmux = _stm32_parse_af(tables)

        pa1 = {(entry.function_id, entry.function_name) for entry in pinmux["PA1"]}
        assert {(0, "SPI1_SCK"), (0, "I2S1_CK"), (1, "USART2_RTS"), (1, "USART2_DE"), (1, "USART2_CK"), (2, "TIM2_CH2")} <= pa1
        pa12 = {(entry.function_id, entry.function_name) for entry in pinmux["PA12"]}
        assert {(1, "USART1_CK"), (2, "LPUART1_RTS"), (2, "LPUART1_DE")} <= pa12

    def test_generic_parse_pinmux_table_handles_stacked_headers(self):
        table = [
            ["Pin", "I/O Pin", "Supply", "A", "", "B", "", "", "B(1,2)", "", "", "C", "D", "E"],
            ["", "", "", "EIC", "REF", "ADC0", "ADC1", "SDADC", "AC", "PTC", "DAC", "SERCOM", "SERCOM-ALT", "TC TCC"],
            ["1", "PA00", "VDDANA", "EXTINT[0]", "", "", "", "", "", "", "", "", "SERCOM1/PAD[0]", "TC2/WO[0]"],
            ["2", "PA01", "VDDANA", "EXTINT[1]", "", "", "", "", "", "", "", "", "SERCOM1/PAD[1]", "TC2/WO[1]"],
        ]

        pinmux = _generic_parse_pinmux_table(table)

        assert "PA00" in pinmux
        names = {entry.function_name for entry in pinmux["PA00"]}
        assert "EXTINT[0]" in names
        assert "SERCOM1_PAD[0]" in names
        assert "TC2_WO[0]" in names

    def test_generic_parse_package_table_handles_multi_package_columns(self):
        table = [
            ["", "Pin(1)", "", "I/O Pin", "Supply", "A", "C", "D"],
            ["SAM C21E", "SAM C21G", "SAM C21J", "", "", "EIC", "SERCOM", "SERCOM-ALT"],
            ["1", "1", "1", "PA00", "VDDANA", "EXTINT[0]", "", "SERCOM1/PAD[0]"],
            ["2", "2", "2", "PA01", "VDDANA", "EXTINT[1]", "", "SERCOM1/PAD[1]"],
        ]

        packages = _generic_parse_package_table(table, "SAM C20/C21 Family Data Sheet", "PKG_p29")

        assert sorted(packages) == ["SAMC21E", "SAMC21G", "SAMC21J"]
        assert [pin.number for pin in packages["SAMC21E"]] == [1, 2]
        assert packages["SAMC21G"][0].name == "PA00"

    def test_finalize_packages_drops_subset_fallback_and_uses_real_pin_counts(self):
        raw = {
            "SAMC21G": [
                PackagePin(number=1, name="PA00", port="A", gpio_num=0, kind="io"),
                PackagePin(number=2, name="PA01", port="A", gpio_num=1, kind="io"),
                PackagePin(number=3, name="VDDANA", port="", gpio_num=-1, kind="power"),
                PackagePin(number=4, name="RESET", port="", gpio_num=-1, kind="special"),
            ],
            "PKG_p28_0": [
                PackagePin(number=1, name="PA00", port="A", gpio_num=0, kind="io"),
                PackagePin(number=2, name="PA01", port="A", gpio_num=1, kind="io"),
            ],
            "CLUSTER": [
                PackagePin(number=1, name="PB31 PB30 PA31", port="", gpio_num=-1, kind="special"),
                PackagePin(number=2, name="PC28 PC27 PC26", port="", gpio_num=-1, kind="special"),
                PackagePin(number=3, name="PA25 PA24", port="", gpio_num=-1, kind="special"),
                PackagePin(number=4, name="PB08 PB07", port="", gpio_num=-1, kind="special"),
            ],
        }

        packages = _finalize_packages(raw)

        assert [pkg.name for pkg in packages] == ["SAMC21G"]
        assert packages[0].pin_count == 4

    def test_finalize_packages_drops_high_overlap_fallback_and_renames_residual(self):
        raw = {
            "SAMC21J": [
                PackagePin(number=1, name="PA00", port="A", gpio_num=0, kind="io"),
                PackagePin(number=2, name="PA01", port="A", gpio_num=1, kind="io"),
                PackagePin(number=3, name="PA02", port="A", gpio_num=2, kind="io"),
                PackagePin(number=4, name="PA03", port="A", gpio_num=3, kind="io"),
                PackagePin(number=5, name="VDD", port="", gpio_num=-1, kind="power"),
                PackagePin(number=6, name="GND", port="", gpio_num=-1, kind="ground"),
            ],
            "PKG_p28_0": [
                PackagePin(number=1, name="PA00", port="A", gpio_num=0, kind="io"),
                PackagePin(number=2, name="PA01", port="A", gpio_num=1, kind="io"),
                PackagePin(number=3, name="PA02", port="A", gpio_num=2, kind="io"),
                PackagePin(number=4, name="PA03", port="A", gpio_num=3, kind="io"),
                PackagePin(number=5, name="VDD", port="", gpio_num=-1, kind="power"),
            ],
            "PKG_p29_0": [
                PackagePin(number=1, name="PB00", port="B", gpio_num=0, kind="io"),
                PackagePin(number=2, name="PB01", port="B", gpio_num=1, kind="io"),
                PackagePin(number=3, name="PB02", port="B", gpio_num=2, kind="io"),
                PackagePin(number=4, name="RESET", port="", gpio_num=-1, kind="special"),
            ],
        }

        packages = _finalize_packages(raw)

        assert [pkg.name for pkg in packages] == ["PACKAGE4", "SAMC21J"]
        assert packages[0].pin_count == 4
        assert packages[1].pin_count == 6


def test_ti_iomux_table_layout_mspm0c110x():
    """Newer MSPM0 data sheets: one row per signal, package codes as columns, PINCM in the pin cell."""
    from pdf_parser import _ti_iomux_tables

    head = ['DGS20\nPIN', 'RUK\nPIN', 'YCJ\nPIN', 'PIN NAME/\nIOMUX REG/\nIOMUX ADDR', 'SIGNAL\nNAME', 'IOMUX\nPF', 'SIGNAL\nTYPE', 'BUFFER\nTYPE']
    rows = [head,
            ['5', '3', 'B2', 'NRST', 'NRST', '(Non-IOMUX 1) 0', 'RESET', 'RESET'],
            ['15', '13', 'D1', 'PA19\nPINCM20\n0x4042804C', 'PA19', '1', 'IO', 'SDIO'],
            [None, None, None, None, 'SWDIO', '2', 'IO', None],
            [None, None, None, None, 'TIMA0_C2N', '5', 'IO', None],
            ['1', '19', '', 'PA26\nPINCM27\n0x40428068', 'PA26', '1', 'IO', 'SDIO'],
            [None, None, None, None, 'UART0_RX', '3', 'IO', None],
            [None, None, None, None, 'ADC0_1', '(Non-IOMUX 1) 0', 'A', None]]

    class Page:
        def extract_tables(self):
            return [rows]

    class Pdf:
        pages = [Page()]

    texts = ['Table 6-2. Pin Attributes\nDGS20 (VSSOP, 20)\nRUK (WQFN, 20)\nYCJ (DSBGA, 8)']
    packages, mux = _ti_iomux_tables(Pdf(), texts)
    by = {p.name: p for p in packages}
    assert set(by) == {'VSSOP-20', 'WQFN-20', 'DSBGA-8'}
    assert [(p.number, p.name) for p in by['WQFN-20'].pins] == [(3, 'NRST'), (13, 'PA19'), (19, 'PA26')]
    assert (401, 'PA19') in [(p.number, p.name) for p in by['DSBGA-8'].pins]
    names = {(e.function_name, e.function_id, e.pincm) for e in mux['PA19']}
    assert ('DEBUGSS_SWDIO', 2, 20) in names and ('TIMA0_CCP2_CMPL', 5, 20) in names and ('GPIOA19', 1, 20) in names
    uart = next(e for e in mux['PA26'] if e.function_name == 'UART0_RX')
    assert (uart.peripheral, uart.signal, uart.direction) == ('uart0', 'rx', 'in')
    assert next(e for e in mux['PA26'] if e.function_name == 'ADC0_1').direction == 'analog'


def test_ti_mspm0_part_number_and_sizes_follow_the_file_name():
    """One data sheet covers several parts; the summary used to say 'MSPM0C1' with the larger part's flash."""
    from pdf_parser import DeviceSummary, _ti_mspm0_part

    texts = ['MSPM0C1104, MSPM0C1103 Mixed-Signal Microcontrollers',
             'MSPM0C1104SRUKR 16/ 1 20 WQFN\nMSPM0C1103SRUKR 8 / 1 [3mm × 3mm]\nMSPM0C1104SDYYR 16 /1 16 SOT']
    for path, soc, flash in (('/up/ab12_mspm0c1103.pdf', 'MSPM0C1103', 8), ('C:\\x\\slasf90.pdf', 'MSPM0C1104', 16),
                             ('/up/mspm0g3507.pdf', 'MSPM0C1104', 16)):
        device = DeviceSummary(soc='MSPM0C1', vendor='ti', flash_size_kb=16, sram_size_kb=1)
        _ti_mspm0_part(device, texts, path)
        assert (device.soc, device.flash_size_kb, device.sram_size_kb) == (soc, flash, 1)
