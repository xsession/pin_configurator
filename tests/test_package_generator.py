from src.board_schema import BoardDef, ExternalDevice, board_to_frontend
from src.package_generator import generate_board_file
from src.pdf_parser import DatasheetInfo, DeviceSummary, PackageInfo, PackagePin, PinMuxEntry


def test_generate_board_file_with_external_devices():
    info = DatasheetInfo(
        device=DeviceSummary(
            soc="MSPM0G3507",
            vendor="ti",
            flash_size_kb=128,
            sram_size_kb=32,
            clock_hz=80_000_000,
        ),
        packages=[
            PackageInfo(
                name="QFP-4",
                pin_count=4,
                pins=[
                    PackagePin(number=1, name="PA0", port="A", gpio_num=0),
                    PackagePin(number=2, name="PA1", port="A", gpio_num=1),
                    PackagePin(number=3, name="VDD", kind="power"),
                    PackagePin(number=4, name="GND", kind="ground"),
                ],
            )
        ],
        pin_mux={
            "PA0": [PinMuxEntry("PA0", 1, 2, "I2C0_SCL", "i2c0", "scl", "io")],
            "PA1": [PinMuxEntry("PA1", 2, 2, "I2C0_SDA", "i2c0", "sda", "io")],
        },
    )

    source = generate_board_file(
        device=info.device,
        package=info.packages[0],
        pin_mux=info.pin_mux,
        external_devices=[
            {
                "id": "bme280_i2c",
                "display": "BME280 Sensor",
                "category": "sensor",
                "bus": "i2c0",
                "compatible": "bosch,bme280",
                "address": "0x76",
                "required_signals": ["scl", "sda"],
                "frameworks": ["zephyr", "arduino"],
                "notes": "Shared environmental sensor",
            }
        ],
    )

    assert "ExternalDevice" in source
    assert "id='bme280_i2c'" in source
    assert "frameworks=['zephyr', 'arduino']" in source
    assert "external_devices=external_devices" in source
    compile(source, "<generated_mspm0_board>", "exec")


def test_generate_non_ti_board_does_not_invent_mspm0_metadata():
    source = generate_board_file(
        device=DeviceSummary(
            soc="STM32F427",
            vendor="st",
            flash_size_kb=2048,
            sram_size_kb=256,
            clock_hz=180_000_000,
        ),
        package=PackageInfo(
            name="LQFP100",
            pin_count=4,
            pins=[
                PackagePin(number=1, name="PA0", port="A", gpio_num=0),
                PackagePin(number=2, name="PA1", port="A", gpio_num=1),
                PackagePin(number=3, name="VDD", kind="power"),
                PackagePin(number=4, name="VSS", kind="ground"),
            ],
        ),
        pin_mux={
            "PA0": [PinMuxEntry("PA0", 0, 7, "USART2_CTS", "usart2", "cts", "in")],
        },
    )

    assert "ti,mspm0" not in source
    assert 'dts_soc_include=""' in source
    assert 'pinctrl_header=""' in source
    assert 'Peripheral("usart2", "USART2", ""' in source
    compile(source, "<generated_stm32_board>", "exec")


def test_board_to_frontend_includes_external_devices():
    board = BoardDef(
        soc="RP2040",
        board="rpi_pico",
        external_devices=[
            ExternalDevice(
                id="ssd1306_i2c",
                display="SSD1306 OLED",
                category="display",
                bus="i2c1",
                compatible="solomon,ssd1306fb",
                address="0x3c",
                required_signals=["scl", "sda"],
                frameworks=["zephyr", "arduino"],
                notes="128x64 OLED",
            )
        ],
    )

    frontend = board_to_frontend(board)
    assert frontend["external_devices"][0]["id"] == "ssd1306_i2c"
    assert frontend["external_devices"][0]["category"] == "display"
    assert frontend["external_devices"][0]["frameworks"] == ["zephyr", "arduino"]

def test_only_mspm0_parts_get_mspm0_peripheral_bindings():
    """A TI C2000 part used to get MSPM0 GPIO addresses and ti,mspm0-* drivers."""
    from src.package_generator import _is_mspm0_device
    from src.pdf_parser import DeviceSummary

    assert _is_mspm0_device(DeviceSummary(soc="MSPM0G3507", vendor="TI"))
    assert not _is_mspm0_device(DeviceSummary(soc="TMS320F28069", vendor="TI"))
    assert not _is_mspm0_device(DeviceSummary(soc="MSP430FR5994", vendor="Texas Instruments"))
