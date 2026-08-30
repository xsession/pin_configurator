"""Zephyr 4.4 MCU/sensor database builder and packaged snapshot loader.

This module deliberately separates three data classes:

* Zephyr-derived metadata: boards, SoCs, devicetree bindings, buses,
  compatible strings, properties, and source paths.
* Datasheet-derived enrichment: optional metadata extracted from local PDF
  datasheets that a user has explicitly supplied or cached.
* Curated seed data: a redistributable starter snapshot used when a full
  Zephyr 4.4 checkout is not mounted.

Manufacturer PDF datasheets are not vendored here. They are often copyrighted
and they change. The reproducible path is to keep source links/queries and
extract from a local cache during database refresh.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import resources
from typing import Iterable

try:  # keep this module usable in minimal environments
    import yaml
except Exception:  # pragma: no cover - exercised only in missing dependency envs
    yaml = None  # type: ignore[assignment]

DATABASE_SCHEMA_VERSION = 1
ZEPHYR_TARGET_VERSION = "4.4.0"
PACKAGED_DATABASE = "zephyr44_mcu_sensor_database.json"


@dataclass(frozen=True)
class DatabaseStats:
    mcus: int
    sensors: int
    displays: int
    socs: int
    datasheet_enrichments: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _slug(value: str, fallback: str = "device") -> str:
    value = (value or "").strip().lower() or fallback
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    return value or fallback


def _vendor_from_compatible(compatible: str) -> str:
    return compatible.split(",", 1)[0] if "," in compatible else "generic"


def _name_from_compatible(compatible: str) -> str:
    tail = compatible.split(",", 1)[-1]
    return tail.upper().replace("-", "_")


def _datasheet_query(vendor: str, part: str) -> str:
    clean_part = part.replace("_", "-")
    if vendor and vendor != "generic":
        return f"{vendor} {clean_part} datasheet PDF"
    return f"{clean_part} datasheet PDF"


def _sensor_type_from_name(name: str, description: str = "") -> str:
    text = f"{name} {description}".lower()
    rules = [
        ("imu", r"imu|6[ -]?axis|9[ -]?axis|ism|lsm|icm|mpu|bmi|iis2iclx|iis3dwb"),
        ("accelerometer", r"accel|lis2|lis3|adxl|fxos|mma|kxtj|sc7a|mc34x9"),
        ("gyroscope", r"gyro|fxas|l3gd|i3g|bmg"),
        ("magnetometer", r"magnet|compass|bmm|lis2mdl|rm3100|akm|tlv493d|mlx90393"),
        ("pressure", r"press|baro|bmp|bme|lps|ms56|dps|2smpb"),
        ("temperature", r"temp|tmp|sts|si70|mcp98|nct75|adt|pico-temp"),
        ("humidity", r"humid|sht|hts|hs300|hs400|hdc|si700"),
        ("gas", r"gas|voc|co2|ens160|sgp|scd4|zmod|ccs811|stcc"),
        ("light", r"light|lux|als|tcs|tmd|bh17|veml|opt300|apds|ltr|tsl|as7341"),
        ("proximity", r"proximity|tof|ranging|vl53|tmf880|sx950|paj7620"),
        ("current_power", r"current|power|ina|pac19|max170|sbs-gauge|pzem"),
        ("adc", r"adc|ads|mcp3|max318"),
        ("flow", r"flow|d6f|fs3000"),
        ("particle", r"particle|pms|hm330|sps30"),
        ("touch", r"touch|mpr121|sx9500"),
    ]
    for sensor_type, pattern in rules:
        if re.search(pattern, text):
            return sensor_type
    return "sensor"


def _make_sensor(compatible: str, buses: Iterable[str], description: str = "", title: str = "") -> dict:
    vendor = _vendor_from_compatible(compatible)
    part = _name_from_compatible(compatible)
    bus_list = sorted({bus for bus in buses if bus})
    label = title or compatible
    sensor_type = _sensor_type_from_name(part, description or label)
    return {
        "key": f"sensor:{compatible}",
        "kind": "sensor",
        "name": part,
        "label": label,
        "vendor": vendor,
        "compatible": compatible,
        "buses": bus_list,
        "sensor_type": sensor_type,
        "properties": [],
        "binding_paths": [f"dts/bindings/sensor/{compatible}.yaml"],
        "description": description or f"Zephyr 4.4 sensor binding seed for {compatible}.",
        "datasheet": {
            "redistribution": "not-vendored",
            "query": _datasheet_query(vendor, part),
            "enrichment_status": "metadata-only until local datasheet cache is provided",
        },
        "parameters": {
            "compatible": compatible,
            "buses": bus_list,
            "sensor_type": sensor_type,
        },
        "source": {
            "type": "packaged-zephyr44-seed",
            "note": "Regenerate from a mounted Zephyr 4.4 tree for exact upstream coverage.",
        },
    }


def _make_mcu(board: str, label: str, vendor: str, socs: Iterable[str], arch: str = "arm", board_path: str = "") -> dict:
    soc_list = [str(soc) for soc in socs if str(soc)]
    return {
        "key": f"mcu:{board}",
        "kind": "mcu",
        "name": board,
        "label": label,
        "vendor": vendor,
        "socs": soc_list,
        "arch": arch,
        "board_path": board_path or f"boards/{vendor}/{board}/board.yml",
        "directory": str(pathlib.PurePosixPath(board_path or f"boards/{vendor}/{board}/board.yml").parent),
        "datasheet": {
            "redistribution": "not-vendored",
            "query": _datasheet_query(vendor, soc_list[0] if soc_list else board),
            "enrichment_status": "metadata-only until local datasheet cache is provided",
        },
        "parameters": {
            "vendor": vendor,
            "full_name": label,
            "socs": soc_list,
            "arch": arch,
        },
        "source": {
            "type": "packaged-zephyr44-seed",
            "note": "Regenerate from a mounted Zephyr 4.4 tree for exact upstream coverage.",
        },
    }


def _seed_mcus() -> list[dict]:
    # Broad, redistributable starter set biased toward common Zephyr board families.
    # Full coverage comes from build_database_from_zephyr_tree().
    rows = [
        ("lp_mspm0g3507", "TI LP-MSPM0G3507 LaunchPad", "ti", ["MSPM0G3507"], "arm"),
        ("lp_mspm0l1306", "TI LP-MSPM0L1306 LaunchPad", "ti", ["MSPM0L1306"], "arm"),
        ("beaglebone_ai64", "BeagleBone AI-64", "beagle", ["AM625"], "arm"),
        ("nrf52dk_nrf52832", "Nordic nRF52 DK", "nordic", ["nRF52832"], "arm"),
        ("nrf52833dk_nrf52833", "Nordic nRF52833 DK", "nordic", ["nRF52833"], "arm"),
        ("nrf52840dk_nrf52840", "Nordic nRF52840 DK", "nordic", ["nRF52840"], "arm"),
        ("nrf5340dk_nrf5340", "Nordic nRF5340 DK", "nordic", ["nRF5340"], "arm"),
        ("nrf54l15dk_nrf54l15", "Nordic nRF54L15 DK", "nordic", ["nRF54L15"], "arm"),
        ("rpi_pico", "Raspberry Pi Pico", "raspberrypi", ["RP2040"], "arm"),
        ("rpi_pico2", "Raspberry Pi Pico 2", "raspberrypi", ["RP2350"], "arm"),
        ("esp32_devkitc_wroom", "Espressif ESP32 DevKitC WROOM", "espressif", ["ESP32"], "xtensa"),
        ("esp32c3_devkitm", "Espressif ESP32-C3-DevKitM", "espressif", ["ESP32C3"], "riscv"),
        ("esp32s3_devkitc", "Espressif ESP32-S3-DevKitC", "espressif", ["ESP32S3"], "xtensa"),
        ("esp32c6_devkitc", "Espressif ESP32-C6-DevKitC", "espressif", ["ESP32C6"], "riscv"),
        ("frdm_k64f", "NXP FRDM-K64F", "nxp", ["MK64F12"], "arm"),
        ("frdm_kw41z", "NXP FRDM-KW41Z", "nxp", ["MKW41Z4"], "arm"),
        ("mimxrt1060_evk", "NXP MIMXRT1060-EVK", "nxp", ["MIMXRT1062"], "arm"),
        ("mimxrt1170_evk", "NXP MIMXRT1170-EVK", "nxp", ["MIMXRT1176"], "arm"),
        ("sam_e70_xplained", "Microchip SAM E70 Xplained", "microchip", ["ATSAME70Q21"], "arm"),
        ("samd21_xpro", "Microchip SAM D21 Xplained Pro", "microchip", ["ATSAMD21J18"], "arm"),
        ("same54_xpro", "Microchip SAM E54 Xplained Pro", "microchip", ["ATSAME54P20"], "arm"),
        ("silabs_xg24_dk2601b", "Silicon Labs xG24 Dev Kit", "silabs", ["EFR32MG24"], "arm"),
        ("efr32_radio_brd4184a", "Silicon Labs EFR32 Radio Board BRD4184A", "silabs", ["EFR32MG21"], "arm"),
        ("apollo4p_evb", "Ambiq Apollo4 Plus EVB", "ambiq", ["APOLLO4P"], "arm"),
        ("max32690evkit", "Analog Devices MAX32690 EV Kit", "adi", ["MAX32690"], "arm"),
        ("weact_stm32f405_core", "WeAct Studio STM32F405 Core Board", "weact", ["STM32F405RG"], "arm"),
        ("weact_stm32f411_core", "WeAct Studio STM32F411 Core Board", "weact", ["STM32F411CE"], "arm"),
        ("weact_stm32h562_core", "WeAct Studio STM32H562 Core Board", "weact", ["STM32H562ZI"], "arm"),
        ("stm32c0116_dk", "ST STM32C0116-DK", "st", ["STM32C011F6"], "arm"),
        ("stm32f0_disco", "ST STM32F0 Discovery", "st", ["STM32F051R8"], "arm"),
        ("stm32f3_disco", "ST STM32F3 Discovery", "st", ["STM32F303VC"], "arm"),
        ("stm32f4_disco", "ST STM32F4 Discovery", "st", ["STM32F407VG"], "arm"),
        ("stm32f411e_disco", "ST STM32F411E Discovery", "st", ["STM32F411VE"], "arm"),
        ("stm32f429i_disc1", "ST STM32F429I Discovery", "st", ["STM32F429ZI"], "arm"),
        ("stm32f746g_disco", "ST STM32F746G Discovery", "st", ["STM32F746NG"], "arm"),
        ("stm32f769i_disco", "ST STM32F769I Discovery", "st", ["STM32F769NI"], "arm"),
        ("stm32g0316_disco", "ST STM32G0316 Discovery", "st", ["STM32G031J6"], "arm"),
        ("stm32g071b_disco", "ST STM32G071B Discovery", "st", ["STM32G071RB"], "arm"),
        ("stm32g431rb_disco", "ST STM32G431 Discovery", "st", ["STM32G431RB"], "arm"),
        ("stm32h573i_dk", "ST STM32H573I-DK", "st", ["STM32H573II"], "arm"),
        ("stm32h735g_disco", "ST STM32H735G Discovery", "st", ["STM32H735IG"], "arm"),
        ("stm32h745i_disco", "ST STM32H745I Discovery", "st", ["STM32H745XI"], "arm"),
        ("stm32h747i_disco", "ST STM32H747I Discovery", "st", ["STM32H747XI"], "arm"),
        ("stm32h750b_dk", "ST STM32H750B-DK", "st", ["STM32H750XB"], "arm"),
        ("stm32h7s78_dk", "ST STM32H7S78-DK", "st", ["STM32H7S7"], "arm"),
        ("stm32l152c_disco", "ST STM32L152C Discovery", "st", ["STM32L152RC"], "arm"),
        ("stm32l476g_disco", "ST STM32L476G Discovery", "st", ["STM32L476VG"], "arm"),
        ("stm32l496g_disco", "ST STM32L496G Discovery", "st", ["STM32L496AG"], "arm"),
        ("stm32l562e_dk", "ST STM32L562E-DK", "st", ["STM32L562QE"], "arm"),
        ("stm32mp135f_dk", "ST STM32MP135F-DK", "st", ["STM32MP135F"], "arm"),
        ("stm32mp157c_dk2", "ST STM32MP157C-DK2", "st", ["STM32MP157C"], "arm"),
        ("stm32mp257f_dk", "ST STM32MP257F-DK", "st", ["STM32MP257F"], "arm"),
        ("stm32n6570_dk", "ST STM32N6570-DK", "st", ["STM32N6570"], "arm"),
        ("stm32u083c_dk", "ST STM32U083C-DK", "st", ["STM32U083MC"], "arm"),
        ("stm32u5a9j_dk", "ST STM32U5A9J-DK", "st", ["STM32U5A9J"], "arm"),
        ("stm32u5g9j_dk", "ST STM32U5G9J-DK", "st", ["STM32U5G9J"], "arm"),
        ("stm32wb55rg_disco", "ST STM32WB55RG Discovery", "st", ["STM32WB55RG"], "arm"),
        ("stm32wba65i_dk", "ST STM32WBA65I-DK", "st", ["STM32WBA65I"], "arm"),
        ("arduino_nano_33_ble", "Arduino Nano 33 BLE", "arduino", ["nRF52840"], "arm"),
        ("arduino_nano_rp2040_connect", "Arduino Nano RP2040 Connect", "arduino", ["RP2040"], "arm"),
        ("m5stack_core2", "M5Stack Core2", "m5stack", ["ESP32"], "xtensa"),
        ("seeeduino_xiao", "Seeed Studio XIAO SAMD21", "seeed", ["ATSAMD21G18"], "arm"),
        ("xiao_ble", "Seeed Studio XIAO BLE", "seeed", ["nRF52840"], "arm"),
    ]
    return sorted((_make_mcu(*row) for row in rows), key=lambda item: (item["vendor"], item["label"]))


def _seed_sensors() -> list[dict]:
    # Compatible strings are a redistributable metadata layer; actual datasheets are resolved by query/cache.
    raw: list[tuple[str, list[str], str]] = [
        ("adi,adxl345", ["i2c", "spi"], "ADXL345 3-axis accelerometer"),
        ("adi,adxl362", ["spi"], "ADXL362 low-power accelerometer"),
        ("adi,adt7420", ["i2c"], "ADT7420 temperature sensor"),
        ("adi,max17048", ["i2c"], "MAX17048 fuel gauge"),
        ("adi,max31855", ["spi"], "MAX31855 thermocouple converter"),
        ("adi,max31865", ["spi"], "MAX31865 RTD-to-digital converter"),
        ("adi,max44009", ["i2c"], "MAX44009 ambient light sensor"),
        ("adi,max6675", ["spi"], "MAX6675 thermocouple converter"),
        ("akm,ak8975", ["i2c"], "AK8975 magnetometer"),
        ("akm,ak09916", ["i2c"], "AK09916 magnetometer"),
        ("ams,as5600", ["i2c"], "AS5600 magnetic position sensor"),
        ("ams,as7341", ["i2c"], "AS7341 spectral light sensor"),
        ("ams,tcs3472", ["i2c"], "TCS3472 color sensor"),
        ("ams,tmd2725", ["i2c"], "TMD2725 proximity/light sensor"),
        ("ams,tmf8801", ["i2c"], "TMF8801 time-of-flight sensor"),
        ("bosch,bma280", ["i2c", "spi"], "BMA280 accelerometer"),
        ("bosch,bma4xx", ["i2c", "spi"], "BMA4xx accelerometer"),
        ("bosch,bmc150_magn", ["i2c", "spi"], "BMC150 magnetometer"),
        ("bosch,bme280", ["i2c", "spi"], "BME280 pressure/humidity/temperature sensor"),
        ("bosch,bme680", ["i2c", "spi"], "BME680 environmental gas sensor"),
        ("bosch,bmi160", ["i2c", "spi"], "BMI160 IMU"),
        ("bosch,bmi270", ["i2c", "spi"], "BMI270 IMU"),
        ("bosch,bmg160", ["i2c", "spi"], "BMG160 gyroscope"),
        ("bosch,bmm150", ["i2c", "spi"], "BMM150 magnetometer"),
        ("bosch,bmp180", ["i2c"], "BMP180 pressure sensor"),
        ("bosch,bmp280", ["i2c", "spi"], "BMP280 pressure sensor"),
        ("bosch,bmp388", ["i2c", "spi"], "BMP388 pressure sensor"),
        ("bosch,bmp581", ["i2c", "spi"], "BMP581 pressure sensor"),
        ("broadcom,apds9253", ["i2c"], "APDS9253 light sensor"),
        ("broadcom,apds9960", ["i2c"], "APDS9960 RGB/proximity/gesture sensor"),
        ("dallas,ds18b20", ["1-wire"], "DS18B20 1-Wire temperature sensor"),
        ("dfrobot,sht3x", ["i2c"], "SHT3x temperature/humidity module"),
        ("domintech,dm9051", ["spi"], "DM9051 network interface diagnostics"),
        ("everlight,alspt19", ["adc"], "ALS-PT19 analog light sensor"),
        ("hoperf,th02", ["i2c"], "TH02 humidity/temperature sensor"),
        ("honeywell,hmc5883l", ["i2c"], "HMC5883L magnetometer"),
        ("honeywell,hpma115s0", ["uart"], "HPMA115S0 particle sensor"),
        ("infineon,dps310", ["i2c", "spi"], "DPS310 pressure sensor"),
        ("infineon,dps368", ["i2c", "spi"], "DPS368 pressure sensor"),
        ("infineon,tlv493d", ["i2c"], "TLV493D magnetic sensor"),
        ("invensense,icm42605", ["i2c", "spi"], "ICM-42605 IMU"),
        ("invensense,icm42670", ["i2c", "spi"], "ICM-42670 IMU"),
        ("invensense,icm42688", ["i2c", "spi"], "ICM-42688 IMU"),
        ("invensense,icp10125", ["i2c"], "ICP-10125 pressure sensor"),
        ("invensense,mpu6050", ["i2c"], "MPU6050 IMU"),
        ("isil,isl29035", ["i2c"], "ISL29035 light sensor"),
        ("ite,it8xxx2-tach", ["ec"], "ITE tachometer sensor"),
        ("kionix,kxcjk1013", ["i2c"], "KXCJK-1013 accelerometer"),
        ("kionix,kxtj3", ["i2c"], "KXTJ3 accelerometer"),
        ("liteon,ltr303", ["i2c"], "LTR-303 ambient light sensor"),
        ("liteon,ltr329", ["i2c"], "LTR-329 ambient light sensor"),
        ("liteon,ltr390", ["i2c"], "LTR-390 UV/light sensor"),
        ("maxim,ds2484", ["i2c"], "DS2484 I2C to 1-Wire bridge"),
        ("meas,ms5607", ["i2c", "spi"], "MS5607 pressure sensor"),
        ("meas,ms5611", ["i2c", "spi"], "MS5611 pressure sensor"),
        ("meas,ms5637", ["i2c"], "MS5637 pressure sensor"),
        ("meas,ms5837", ["i2c"], "MS5837 pressure sensor"),
        ("meas,ms8607", ["i2c"], "MS8607 pressure/humidity sensor"),
        ("melexis,mlx90393", ["i2c", "spi"], "MLX90393 magnetometer"),
        ("melexis,mlx90614", ["i2c"], "MLX90614 infrared thermometer"),
        ("microchip,mcp9808", ["i2c"], "MCP9808 temperature sensor"),
        ("microchip,mcp9600", ["i2c"], "MCP9600 thermocouple EMF converter"),
        ("microchip,mcp9700", ["adc"], "MCP9700 analog temperature sensor"),
        ("murata,sch16t", ["spi"], "SCH16T inertial sensor"),
        ("nordic,nrf-temp", ["on-chip"], "Nordic on-chip temperature sensor"),
        ("nuvoton,npcx-tach", ["ec"], "Nuvoton tachometer sensor"),
        ("nxp,fxas21002", ["i2c", "spi"], "FXAS21002 gyroscope"),
        ("nxp,fxos8700", ["i2c", "spi"], "FXOS8700 accel/mag sensor"),
        ("nxp,mma8451q", ["i2c"], "MMA8451Q accelerometer"),
        ("nxp,mma8652fc", ["i2c"], "MMA8652FC accelerometer"),
        ("nxp,mpl3115a2", ["i2c"], "MPL3115A2 pressure sensor"),
        ("nxp,mag3110", ["i2c"], "MAG3110 magnetometer"),
        ("nxp,temperature", ["on-chip"], "NXP on-chip temperature sensor"),
        ("omron,2smpb-02e", ["i2c"], "Omron 2SMPB-02E pressure sensor"),
        ("omron,d6f-p0001", ["i2c"], "Omron D6F-P0001 flow sensor"),
        ("omron,d6f-p0010", ["i2c"], "Omron D6F-P0010 flow sensor"),
        ("onnn,nct75", ["i2c"], "NCT75 temperature sensor"),
        ("panasonic,amg88xx", ["i2c"], "AMG88xx thermal camera"),
        ("peacefair,pzem004t", ["uart"], "PZEM-004T energy monitor"),
        ("pixart,paa3905", ["spi"], "PAA3905 optical flow sensor"),
        ("pixart,paj7620", ["i2c"], "PAJ7620 gesture sensor"),
        ("pixart,pat9136", ["spi"], "PAT9136 optical sensor"),
        ("plantower,pms7003", ["uart"], "PMS7003 particulate sensor"),
        ("pni,rm3100", ["i2c", "spi"], "RM3100 magnetometer"),
        ("qst,qmi8658a", ["i2c"], "QMI8658A IMU"),
        ("raspberrypi,pico-temp", ["on-chip"], "RP2040/RP2350 internal temperature sensor"),
        ("renesas,fs3000", ["i2c"], "FS3000 flow sensor"),
        ("renesas,hs300x", ["i2c"], "HS300x humidity/temperature sensor"),
        ("renesas,hs400x", ["i2c"], "HS400x humidity/temperature sensor"),
        ("renesas,zmod4410", ["i2c"], "ZMOD4410 gas sensor"),
        ("rohm,bh1730", ["i2c"], "BH1730 ambient light sensor"),
        ("rohm,bh1750", ["i2c"], "BH1750 ambient light sensor"),
        ("rohm,bh1790", ["i2c"], "BH1790 optical pulse sensor"),
        ("sbs,sbs-gauge", ["i2c"], "Smart Battery System fuel gauge"),
        ("sciosense,ens160", ["i2c", "spi"], "ENS160 air quality sensor"),
        ("seeed,grove-light", ["adc"], "Grove light sensor"),
        ("seeed,grove-temperature", ["adc"], "Grove temperature sensor"),
        ("seeed,hm330x", ["i2c"], "HM330x particle sensor"),
        ("semtech,sx9500", ["i2c"], "SX9500 proximity/touch sensor"),
        ("sensirion,scd30", ["i2c"], "SCD30 CO2 sensor"),
        ("sensirion,scd40", ["i2c"], "SCD40 CO2 sensor"),
        ("sensirion,scd41", ["i2c"], "SCD41 CO2 sensor"),
        ("sensirion,sgp40", ["i2c"], "SGP40 VOC sensor"),
        ("sensirion,sht21", ["i2c"], "SHT21 humidity/temperature sensor"),
        ("sensirion,sht3xd", ["i2c"], "SHT3x-D humidity/temperature sensor"),
        ("sensirion,sht4x", ["i2c"], "SHT4x humidity/temperature sensor"),
        ("sensirion,shtcx", ["i2c"], "SHTC humidity/temperature sensor"),
        ("sensirion,sps30", ["i2c", "uart"], "SPS30 particulate sensor"),
        ("sensirion,sts4x", ["i2c"], "STS4x temperature sensor"),
        ("sensylink,cht8315", ["i2c"], "CHT8315 temperature/humidity sensor"),
        ("silabs,si7006", ["i2c"], "Si7006 humidity/temperature sensor"),
        ("silabs,si7055", ["i2c"], "Si7055 temperature sensor"),
        ("silabs,si7060", ["i2c"], "Si7060 temperature sensor"),
        ("silabs,si7210", ["i2c"], "Si7210 magnetic sensor"),
        ("st,hts221", ["i2c", "spi"], "HTS221 humidity/temperature sensor"),
        ("st,i3g4250d", ["spi"], "I3G4250D gyroscope"),
        ("st,iis2dh", ["i2c", "spi"], "IIS2DH accelerometer"),
        ("st,iis2dlpc", ["i2c", "spi"], "IIS2DLPC accelerometer"),
        ("st,iis2iclx", ["i2c", "spi"], "IIS2ICLX inclinometer"),
        ("st,iis2mdc", ["i2c", "spi"], "IIS2MDC magnetometer"),
        ("st,iis328dq", ["i2c", "spi"], "IIS328DQ accelerometer"),
        ("st,iis3dhhc", ["spi"], "IIS3DHHC accelerometer"),
        ("st,iis3dwb", ["spi"], "IIS3DWB vibration sensor"),
        ("st,ilps22qs", ["i2c", "i3c", "spi"], "ILPS22QS pressure sensor"),
        ("st,ism330dhcx", ["i2c", "spi"], "ISM330DHCX IMU"),
        ("st,ism6hg256x", ["i2c", "i3c", "spi"], "ISM6HG256X IMU"),
        ("st,lis2de12", ["i2c", "spi"], "LIS2DE12 accelerometer"),
        ("st,lis2dh", ["i2c", "spi"], "LIS2DH accelerometer"),
        ("st,lis2dh12", ["i2c"], "LIS2DH12 accelerometer"),
        ("st,lis2ds12", ["i2c", "spi"], "LIS2DS12 accelerometer"),
        ("st,lis2du12", ["i2c", "spi"], "LIS2DU12 accelerometer"),
        ("st,lis2dux12", ["i2c", "spi"], "LIS2DUX12 accelerometer"),
        ("st,lis2duxs12", ["i2c", "spi"], "LIS2DUXS12 accelerometer"),
        ("st,lis2dw12", ["i2c", "spi"], "LIS2DW12 accelerometer"),
        ("st,lis2mdl", ["i2c", "spi"], "LIS2MDL magnetometer"),
        ("st,lis3dh", ["i2c"], "LIS3DH accelerometer"),
        ("st,lis3mdl-magn", ["i2c"], "LIS3MDL magnetometer"),
        ("st,lps22df", ["i2c", "i3c", "spi"], "LPS22DF pressure sensor"),
        ("st,lps22hb-press", ["i2c"], "LPS22HB pressure sensor"),
        ("st,lps22hh", ["i2c", "i3c", "spi"], "LPS22HH pressure sensor"),
        ("st,lps25hb-press", ["i2c"], "LPS25HB pressure sensor"),
        ("st,lps28dfw", ["i2c", "i3c"], "LPS28DFW pressure sensor"),
        ("st,lsm303agr-accel", ["i2c", "spi"], "LSM303AGR accelerometer"),
        ("st,lsm303dlhc-accel", ["i2c"], "LSM303DLHC accelerometer"),
        ("st,lsm6dso", ["i2c", "spi"], "LSM6DSO IMU"),
        ("st,lsm6dso16is", ["i2c", "spi"], "LSM6DSO16IS IMU"),
        ("st,lsm6dsl", ["i2c", "spi"], "LSM6DSL IMU"),
        ("st,lsm6dsv16x", ["i2c", "spi"], "LSM6DSV16X IMU"),
        ("st,stts22h", ["i2c"], "STTS22H temperature sensor"),
        ("tdk,iam20380", ["spi"], "IAM-20380 gyroscope"),
        ("te,ms8607", ["i2c"], "TE MS8607 environmental sensor"),
        ("ti,ads1015", ["i2c"], "ADS1015 ADC"),
        ("ti,ads1115", ["i2c"], "ADS1115 ADC"),
        ("ti,hdc2010", ["i2c"], "HDC2010 humidity/temperature sensor"),
        ("ti,hdc2080", ["i2c"], "HDC2080 humidity/temperature sensor"),
        ("ti,ina219", ["i2c"], "INA219 current/power monitor"),
        ("ti,ina230", ["i2c"], "INA230 current/power monitor"),
        ("ti,ina237", ["i2c"], "INA237 current/power monitor"),
        ("ti,ina260", ["i2c"], "INA260 current/power monitor"),
        ("ti,opt3001", ["i2c"], "OPT3001 light sensor"),
        ("ti,tmp007", ["i2c"], "TMP007 IR temperature sensor"),
        ("ti,tmp112", ["i2c"], "TMP112 temperature sensor"),
        ("ti,tmp116", ["i2c"], "TMP116 temperature sensor"),
        ("ti,tmp117", ["i2c"], "TMP117 temperature sensor"),
        ("ti,tmp119", ["i2c"], "TMP119 temperature sensor"),
        ("vishay,vcnl4040", ["i2c"], "VCNL4040 proximity/light sensor"),
        ("vishay,veml6030", ["i2c"], "VEML6030 ambient light sensor"),
        ("vishay,veml7700", ["i2c"], "VEML7700 ambient light sensor"),
        ("x-powers,axp192", ["i2c"], "AXP192 power management telemetry"),
    ]
    merged: dict[str, dict] = {}
    for compatible, buses, description in raw:
        item = _make_sensor(compatible, buses, description)
        merged[item["compatible"]] = item
    return sorted(merged.values(), key=lambda item: (item["vendor"], item["compatible"]))


def _seed_displays() -> list[dict]:
    raw = [
        ("solomon,ssd1306", ["i2c", "spi"], 128, 64, "SSD1306 OLED display controller"),
        ("solomon,ssd1309", ["i2c", "spi"], 128, 64, "SSD1309 OLED display controller"),
        ("solomon,ssd1327", ["i2c", "spi"], 128, 128, "SSD1327 grayscale OLED controller"),
        ("sitronix,st7735r", ["spi"], 160, 128, "ST7735R TFT display controller"),
        ("sitronix,st7789v", ["spi"], 240, 240, "ST7789V TFT display controller"),
        ("ilitek,ili9340", ["spi", "parallel"], 320, 240, "ILI9340 TFT display controller"),
        ("ilitek,ili9341", ["spi", "parallel"], 320, 240, "ILI9341 TFT display controller"),
        ("waveshare,dsi2dpi", ["mipi-dsi"], 800, 480, "Waveshare DSI-to-DPI display bridge"),
    ]
    displays = []
    for compatible, buses, width, height, desc in raw:
        vendor = _vendor_from_compatible(compatible)
        item = {
            "key": f"display:{compatible}",
            "kind": "display",
            "name": _name_from_compatible(compatible),
            "label": compatible,
            "vendor": vendor,
            "compatible": compatible,
            "buses": sorted(buses),
            "properties": [],
            "binding_paths": [f"dts/bindings/display/{compatible}.yaml"],
            "description": desc,
            "display": {"label": compatible, "width": width, "height": height},
            "datasheet": {
                "redistribution": "not-vendored",
                "query": _datasheet_query(vendor, _name_from_compatible(compatible)),
                "enrichment_status": "metadata-only until local datasheet cache is provided",
            },
            "parameters": {
                "compatible": compatible,
                "buses": sorted(buses),
                "display": {"label": compatible, "width": width, "height": height},
            },
            "source": {"type": "packaged-zephyr44-seed"},
        }
        displays.append(item)
    return sorted(displays, key=lambda item: (item["vendor"], item["compatible"]))


def _seed_socs_from_mcus(mcus: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    for mcu in mcus:
        for soc in mcu.get("socs", []):
            key = f"soc:{_slug(soc)}"
            entry = merged.setdefault(key, {
                "key": key,
                "kind": "soc",
                "name": soc,
                "vendor": mcu.get("vendor", ""),
                "arch": mcu.get("arch", ""),
                "boards": [],
                "datasheet": {
                    "redistribution": "not-vendored",
                    "query": _datasheet_query(str(mcu.get("vendor") or ""), soc),
                    "enrichment_status": "metadata-only until local datasheet cache is provided",
                },
                "source": {"type": "packaged-zephyr44-seed"},
            })
            if mcu["name"] not in entry["boards"]:
                entry["boards"].append(mcu["name"])
    return sorted(merged.values(), key=lambda item: (item["vendor"], item["name"]))


def build_packaged_seed_database(generated_at: str | None = None) -> dict:
    mcus = _seed_mcus()
    sensors = _seed_sensors()
    displays = _seed_displays()
    socs = _seed_socs_from_mcus(mcus)
    return normalize_database({
        "schema_version": DATABASE_SCHEMA_VERSION,
        "zephyr_version": ZEPHYR_TARGET_VERSION,
        "root": "packaged:zephyr-4.4-seed",
        "generated_at_utc": generated_at or _utc_now_iso(),
        "provenance": {
            "mode": "packaged-seed",
            "redistribution_note": "Manufacturer datasheet PDFs are not redistributed; records carry compatible strings, source paths/queries, and optional local-cache enrichment hooks.",
            "intended_refresh_command": "python3 scripts/build_zephyr44_database.py --zephyr-root /path/to/zephyr-4.4 --datasheet-dir /path/to/pdf-cache --output src/data/zephyr44_mcu_sensor_database.json",
            "sources": [
                "Zephyr 4.4 boards/board.yml metadata",
                "Zephyr 4.4 dts/bindings/sensor/*.yaml",
                "Zephyr 4.4 dts/bindings/display/*.yaml",
                "Optional user-provided datasheet PDF cache",
            ],
        },
        "summary": {},
        "mcus": mcus,
        "socs": socs,
        "sensors": sensors,
        "displays": displays,
        "datasheet_enrichments": [],
    })


def _load_yaml(path: pathlib.Path) -> dict:
    if yaml is None:
        raise RuntimeError("PyYAML is required to parse Zephyr metadata")
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _flatten_soc_variants(entries: list[dict], prefix: str = "") -> list[str]:
    flattened: list[str] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        full_name = f"{prefix}/{name}" if prefix and name else (name or prefix)
        if full_name:
            flattened.append(full_name)
        flattened.extend(_flatten_soc_variants(entry.get("variants") or [], full_name))
    return flattened


def build_soc_catalog(zephyr_root: pathlib.Path) -> list[dict]:
    """Parse Zephyr SoC metadata where present.

    Zephyr hardware model metadata has evolved. This parser is intentionally
    permissive: it reads soc.yml files, accepts ``family`` / ``series`` /
    ``socs`` sections when present, and associates board users later.
    """
    soc_root = zephyr_root / "soc"
    if not soc_root.is_dir():
        return []

    merged: dict[str, dict] = {}
    for soc_file in soc_root.rglob("soc.yml"):
        try:
            data = _load_yaml(soc_file)
        except Exception:
            continue
        rel = soc_file.relative_to(zephyr_root).as_posix()
        vendor = str(data.get("vendor") or soc_file.parent.name).strip()
        family = data.get("family") if isinstance(data.get("family"), dict) else {}
        series = data.get("series") if isinstance(data.get("series"), list) else []
        soc_entries = data.get("socs") if isinstance(data.get("socs"), list) else []
        names: list[str] = []
        if isinstance(family, dict) and family.get("name"):
            names.append(str(family.get("name")))
        for series_entry in series:
            if isinstance(series_entry, dict) and series_entry.get("name"):
                names.append(str(series_entry.get("name")))
                names.extend(_flatten_soc_variants(series_entry.get("socs") or []))
        names.extend(_flatten_soc_variants(soc_entries))
        if not names:
            names = [soc_file.parent.name]
        for name in names:
            key = f"soc:{_slug(name)}"
            entry = merged.setdefault(key, {
                "key": key,
                "kind": "soc",
                "name": name,
                "vendor": vendor,
                "arch": "",
                "boards": [],
                "source_paths": [],
                "datasheet": {
                    "redistribution": "not-vendored",
                    "query": _datasheet_query(vendor, name),
                    "enrichment_status": "metadata-only until local datasheet cache is provided",
                },
            })
            if rel not in entry["source_paths"]:
                entry["source_paths"].append(rel)
    return sorted(merged.values(), key=lambda item: (item.get("vendor", ""), item.get("name", "")))


def attach_board_usage_to_socs(socs: list[dict], mcus: list[dict]) -> list[dict]:
    by_name = {str(soc.get("name", "")).lower(): soc for soc in socs}
    for mcu in mcus:
        for soc_name in mcu.get("socs", []):
            normalized = str(soc_name).split("/", 1)[0].lower()
            entry = by_name.get(str(soc_name).lower()) or by_name.get(normalized)
            if entry is None:
                key = f"soc:{_slug(str(soc_name))}"
                entry = {
                    "key": key,
                    "kind": "soc",
                    "name": str(soc_name),
                    "vendor": mcu.get("vendor", ""),
                    "arch": mcu.get("arch", ""),
                    "boards": [],
                    "source_paths": [],
                    "datasheet": {
                        "redistribution": "not-vendored",
                        "query": _datasheet_query(str(mcu.get("vendor") or ""), str(soc_name)),
                        "enrichment_status": "metadata-only until local datasheet cache is provided",
                    },
                }
                by_name[str(soc_name).lower()] = entry
                socs.append(entry)
            if mcu.get("name") not in entry.setdefault("boards", []):
                entry["boards"].append(mcu.get("name"))
    return sorted(socs, key=lambda item: (item.get("vendor", ""), item.get("name", "")))


def _file_sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_datasheet_enrichment_index(datasheet_dir: str | pathlib.Path | None) -> list[dict]:
    """Index local datasheet PDFs without redistributing their contents.

    This is intentionally light by default. Existing per-vendor PDF parsers can
    be run as a later enrichment step, but this index already gives provenance,
    hashes, and candidate device tokens for manual review.
    """
    if not datasheet_dir:
        return []
    root = pathlib.Path(datasheet_dir).expanduser().resolve(strict=False)
    if not root.is_dir():
        raise FileNotFoundError(f"Datasheet cache directory not found: {root}")
    records = []
    for pdf in sorted(root.rglob("*.pdf")):
        rel = pdf.relative_to(root).as_posix()
        stem = pdf.stem
        tokens = sorted(set(re.findall(r"[A-Za-z]{2,}\d[A-Za-z0-9_-]*|\d+[A-Za-z][A-Za-z0-9_-]*", stem)))
        records.append({
            "path": rel,
            "size_bytes": pdf.stat().st_size,
            "sha256": _file_sha256(pdf),
            "candidate_tokens": tokens[:12],
            "status": "indexed-only",
            "note": "Use existing PDF parsers for register-map enrichment when needed.",
        })
    return records


def normalize_database(database: dict) -> dict:
    mcus = sorted(database.get("mcus", []), key=lambda item: (item.get("vendor", ""), item.get("label", ""), item.get("name", "")))
    sensors = sorted(database.get("sensors", []), key=lambda item: (item.get("vendor", ""), item.get("label", ""), item.get("compatible", "")))
    displays = sorted(database.get("displays", []), key=lambda item: (item.get("vendor", ""), item.get("label", ""), item.get("compatible", "")))
    socs = sorted(database.get("socs", []), key=lambda item: (item.get("vendor", ""), item.get("name", "")))
    enrichments = sorted(database.get("datasheet_enrichments", []), key=lambda item: item.get("path", ""))
    summary = {
        "mcu_count": len(mcus),
        "sensor_count": len(sensors),
        "display_count": len(displays),
        "soc_count": len(socs),
        "datasheet_enrichment_count": len(enrichments),
        "total_device_count": len(mcus) + len(sensors) + len(displays) + len(socs),
    }
    normalized = dict(database)
    normalized.setdefault("schema_version", DATABASE_SCHEMA_VERSION)
    normalized.setdefault("zephyr_version", ZEPHYR_TARGET_VERSION)
    normalized.setdefault("generated_at_utc", _utc_now_iso())
    normalized["summary"] = summary
    normalized["mcus"] = mcus
    normalized["sensors"] = sensors
    normalized["displays"] = displays
    normalized["socs"] = socs
    normalized["datasheet_enrichments"] = enrichments
    return normalized


def build_database_from_zephyr_tree(
    zephyr_root: str | pathlib.Path,
    datasheet_dir: str | pathlib.Path | None = None,
    generated_at: str | None = None,
) -> dict:
    """Build a database from a local Zephyr 4.4 checkout and optional PDF cache."""
    root = pathlib.Path(zephyr_root).expanduser().resolve(strict=False)
    if not (root / "boards").is_dir() or not (root / "dts" / "bindings").is_dir():
        raise FileNotFoundError(f"Not a Zephyr checkout: {root}")

    # Import lazily to avoid a circular import with src.zephyr_catalog fallback loading.
    from .zephyr_catalog import build_display_catalog, build_mcu_catalog, build_sensor_catalog

    mcus = build_mcu_catalog(root)
    sensors = build_sensor_catalog(root)
    displays = build_display_catalog(root)
    socs = attach_board_usage_to_socs(build_soc_catalog(root), mcus)
    enrichments = build_datasheet_enrichment_index(datasheet_dir)
    database = {
        "schema_version": DATABASE_SCHEMA_VERSION,
        "zephyr_version": ZEPHYR_TARGET_VERSION,
        "root": str(root),
        "generated_at_utc": generated_at or _utc_now_iso(),
        "provenance": {
            "mode": "local-zephyr-tree",
            "zephyr_root": str(root),
            "datasheet_dir": str(datasheet_dir) if datasheet_dir else "",
            "redistribution_note": "Manufacturer PDF contents were not copied into this database.",
        },
        "mcus": mcus,
        "sensors": sensors,
        "displays": displays,
        "socs": socs,
        "datasheet_enrichments": enrichments,
    }
    return normalize_database(database)


def load_packaged_database() -> dict:
    try:
        data = resources.files("src").joinpath("data", PACKAGED_DATABASE).read_text(encoding="utf-8")
        return normalize_database(json.loads(data))
    except Exception:
        # Source-tree fallback when package data is not installed.
        path = pathlib.Path(__file__).resolve().parent / "data" / PACKAGED_DATABASE
        if path.is_file():
            return normalize_database(json.loads(path.read_text(encoding="utf-8")))
    return build_packaged_seed_database(generated_at="1970-01-01T00:00:00Z")


def write_database(database: dict, output: str | pathlib.Path) -> pathlib.Path:
    target = pathlib.Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_database(database)
    target.write_text(json.dumps(normalized, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


__all__ = [
    "DATABASE_SCHEMA_VERSION",
    "ZEPHYR_TARGET_VERSION",
    "PACKAGED_DATABASE",
    "build_database_from_zephyr_tree",
    "build_packaged_seed_database",
    "build_datasheet_enrichment_index",
    "build_soc_catalog",
    "load_packaged_database",
    "normalize_database",
    "write_database",
]
