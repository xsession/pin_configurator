"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.parseSensorSnapshot = parseSensorSnapshot;
exports.tryParseSensorPdfNative = tryParseSensorPdfNative;
const node_crypto_1 = require("node:crypto");
const node_fs_1 = require("node:fs");
const path = __importStar(require("node:path"));
const job_registry_1 = require("./job_registry");
const runtime_paths_1 = require("./runtime_paths");
const SENSOR_VENDORS = [
    { vendor: 'bosch', vendorName: 'Bosch Sensortec', pattern: /BM[EAI]\d{3}|BMP\d{3}|BMG\d{3}|BMX\d{3}/i },
    { vendor: 'st', vendorName: 'STMicroelectronics', pattern: /LIS[23][A-Z]{1,3}\d{1,2}|LSM\d[A-Z]{2,3}\d?|LPS\d{2}[A-Z]{2}|HTS\d{3}|STTS\d{3}|IIS\d[A-Z]{2,3}|ISM\d{3}|ASM\d{3}/i },
    { vendor: 'tdk', vendorName: 'TDK InvenSense', pattern: /ICM[-]?\d{5}|MPU[-]?\d{4}|ICP[-]?\d{5}|IAM[-]?\d{5}/i },
    { vendor: 'adi', vendorName: 'Analog Devices', pattern: /ADXL\d{3,4}|ADT\d{4}|ADIS\d{4,5}|MAX\d{5}|LTC\d{4}/i },
    { vendor: 'ti', vendorName: 'Texas Instruments', pattern: /TMP\d{3}|HDC\d{4}|OPT\d{4}|ADS\d{4}|INA\d{3}|LM7[35]\d{0,2}/i },
    { vendor: 'nxp', vendorName: 'NXP Semiconductors', pattern: /FXOS\d{4}|FXAS\d{4,5}|MMA\d{3,4}|MPL\d{4}|LPC\d{4}|MPR\d{3}/i },
    { vendor: 'sensirion', vendorName: 'Sensirion', pattern: /SHT[34]\d|SCD[34]\d|SGP[34]\d|SPS\d{2}|SEN\d{2}/i },
    { vendor: 'honeywell', vendorName: 'Honeywell', pattern: /HMC\d{4}|HSC|SSC|HPM|HIH\d{4}|ABP\d?/i },
    { vendor: 'ams', vendorName: 'ams-OSRAM', pattern: /AS\d{4}|TMD\d{4}|TCS\d{4}|TMF\d{4}|TSL\d{4}/i },
    { vendor: 'infineon', vendorName: 'Infineon Technologies', pattern: /DPS\d{3}|TL[VE]\d{3}[A-Z]|TLE\d{4}/i },
    { vendor: 'renesas', vendorName: 'Renesas', pattern: /FS\d{4}|HS\d{3}|ZMOD\d{4}|ISL\d{5}/i },
    { vendor: 'te', vendorName: 'TE Connectivity / Measurement Specialties', pattern: /MS\d{4}|TSYS\d{2}|HTU\d{2}/i },
    { vendor: 'microchip', vendorName: 'Microchip Technology', pattern: /MCP\d{4}|TC\d{4}|EMC\d{4}/i },
];
const SENSOR_TYPES = [
    ['accelerometer', /acceler|accel|linear\s*accel|vibration/i],
    ['gyroscope', /gyro|angular\s*rate/i],
    ['imu', /\bIMU\b|inertial\s*meas|6[\s-]?axis|9[\s-]?axis|6[\s-]?DoF|9[\s-]?DoF/i],
    ['magnetometer', /magneto|magnetic|compass|geomagnetic|hall\s*sensor/i],
    ['touch', /capacitive\s*touch|touch\s*sensor|touch\s*controller|touch\s*detect|cap\s*sense|captouch/i],
    ['pressure', /pressure|baromet|altimet/i],
    ['temperature', /temperature\s*sensor|digital\s*thermometer|thermal/i],
    ['humidity', /humidity|hygrom|moisture/i],
    ['environmental', /environmental|gas\s*sensor|air\s*quality|VOC|CO2|particulate/i],
    ['light', /ambient\s*light|lux|illumin|color\s*sensor|spectral|UV\s*sensor|proximity.*light|light.*proximity/i],
    ['proximity', /proximity|time[\s-]*of[\s-]*flight|ToF|ranging|distance/i],
    ['current', /current\s*(?:shunt|sense|monitor)|power\s*monitor|INA\d{3}/i],
    ['adc', /analog[\s-]*to[\s-]*digital|A\/?D\s*converter|\bADC\b|ADS\d{4}/i],
    ['dac', /digital[\s-]*to[\s-]*analog|D\/?A\s*converter|\bDAC\b/i],
    ['rtc', /real[\s-]*time\s*clock|\bRTC\b/i],
    ['eeprom', /\bEEPROM\b|serial\s*memory/i],
    ['io_expander', /I\/?O\s*expander|port\s*expander|GPIO\s*expander/i],
];
const RE_I2C_ADDR = /(?:I2C|slave|device)\s*address\s*(?:is\s*)?(?:=\s*)?(?:0[xX])?([0-9A-Fa-f]{2})\b|(?:0[xX])([0-9A-Fa-f]{2})\s*(?:\(.*?7[\s-]*bit|when\s+(?:SDO|AD[O0]|ADDR))/gi;
const RE_I2C_7BIT = /(?:7[\s-]*bit)\s*(?:address|addr)\s*[=:]\s*(?:0[xX])?([0-9A-Fa-f]{2})/gi;
const RE_WHO_AM_I = /(?:WHO[\s_]*AM[\s_]*I|CHIP[\s_]*ID|DEVICE[\s_]*ID|ID[\s_]*REG(?:ISTER)?)\s*(?:=|:|\s)\s*(?:0[xX])?([0-9A-Fa-f]{2})/gi;
const RE_SENSOR_PACKAGE = /\b(?:(\d{1,3})\s*[- ]?(?:pin|ball|bump)\s+(WLCSP|LGA|OLGA|HLGA|QFN|QFP|BGA|LCC|VSON|WSON|SOIC|SOP|TSSOP|VSSOP|UDFN|DFN|LFCSP|DSBGA|CSP|BUMP|SOT-23|SOT23|TO-92|TO-39|TO39)|((?:WLCSP|LGA|OLGA|HLGA|QFN|QFP|BGA|LCC|VSON|WSON|SOIC|SOP|TSSOP|VSSOP|UDFN|DFN|LFCSP|DSBGA|CSP|BUMP|SOT-23|SOT23|TO-92|TO-39|TO39))\s*[- ]?(\d{1,3}))\b/i;
const RE_PACKAGE_DIMENSIONS = /(\d+(?:\.\d+)?)\s*(?:mm)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(?:mm)(?:\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm)?/i;
const RE_PACKAGE_PITCH = /(\d+(?:\.\d+)?)\s*[- ]?mm\s+(?:lead\s+)?(?:ball\s+)?(?:bump\s+)?pitch|pitch\s*(?:=|:)?\s*(\d+(?:\.\d+)?)\s*mm/i;
const RE_PACKAGE_PIN_LINE = /^\s*(\d{1,3}|[A-Z]{1,2}\d{1,2})\s+(.+?)\s*$/i;
function classifyPackagePin(name) {
    const upper = name.trim().toUpperCase();
    if (!upper)
        return 'io';
    if (/(^|_)(VDD|VCC|VIN|VIO|VDDIO|VDDI\/O|AVDD|DVDD|VSUPPLY|VBAT|VS)(_|$)/.test(upper))
        return 'power';
    if (/(^|_)(GND|VSS|AGND|DGND|EP|EPAD|PAD)(_|$)/.test(upper))
        return 'ground';
    if (/(^|_)(NC|DNC|RESERVED|ADDR|INT\d*|CS|SDO|SDI|SCL|SDA|SCK|MOSI|MISO|ALERT|RST|RESET)(_|$)/.test(upper))
        return 'special';
    return 'io';
}
function parsePackagePinNumber(value) {
    const trimmed = value.trim().toUpperCase();
    const bgaMatch = /^([A-Z]{1,2})(\d{1,2})$/.exec(trimmed);
    if (bgaMatch) {
        const letters = bgaMatch[1].split('').reduce((acc, char) => acc * 26 + (char.charCodeAt(0) - 64), 0);
        return letters * 100 + Number(bgaMatch[2]);
    }
    const digits = trimmed.replace(/[^\d]/g, '');
    return digits ? Number(digits) : -1;
}
function detectPackageName(texts) {
    for (const text of texts) {
        const match = RE_SENSOR_PACKAGE.exec(text);
        RE_SENSOR_PACKAGE.lastIndex = 0;
        if (!match)
            continue;
        const pinCount = Number(match[1] || match[4] || 0);
        const packageType = String(match[2] || match[3] || '').toUpperCase();
        return {
            name: pinCount ? `${packageType}-${pinCount}` : packageType,
            packageType,
            pinCount,
        };
    }
    return null;
}
function extractPackageDimensions(texts) {
    const result = {};
    for (const text of texts) {
        if (result.width_mm === undefined || result.height_mm === undefined) {
            const dims = RE_PACKAGE_DIMENSIONS.exec(text);
            if (dims) {
                result.width_mm = Number(dims[1]);
                result.height_mm = Number(dims[2]);
            }
            RE_PACKAGE_DIMENSIONS.lastIndex = 0;
        }
        if (result.pitch_mm === undefined) {
            const pitch = RE_PACKAGE_PITCH.exec(text);
            const raw = pitch?.[1] || pitch?.[2];
            if (raw)
                result.pitch_mm = Number(raw);
            RE_PACKAGE_PITCH.lastIndex = 0;
        }
        if (result.width_mm !== undefined && result.height_mm !== undefined && result.pitch_mm !== undefined)
            break;
    }
    return result;
}
function extractPackagePins(snapshot) {
    const pins = [];
    const seen = new Set();
    const normalizePinName = (nameValue, numberValue) => {
        const pinNumber = String(numberValue || '').trim().toUpperCase();
        return String(nameValue || '')
            .trim()
            .toUpperCase()
            .replace(/^[-_\s - ---—–]+/, '')
            .replace(new RegExp(`^${pinNumber.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[_\s/-]*`, 'i'), '')
            .replace(/^[_\s/-]+/, '')
            .replace(/\s+/g, '_');
    };
    const tryPush = (numberValue, nameValue) => {
        const number = parsePackagePinNumber(numberValue);
        const name = normalizePinName(nameValue, numberValue);
        if (number < 0 || !name || seen.has(number))
            return;
        seen.add(number);
        pins.push({ number, name, kind: classifyPackagePin(name) });
    };
    const parseMnemonicFromLine = (value) => {
        const tokens = String(value || '').trim().split(/\s+/).filter(Boolean);
        const mnemonic = [];
        for (const token of tokens) {
            if (!token)
                continue;
            if (/[a-z]/.test(token))
                break;
            mnemonic.push(token);
        }
        return mnemonic.join(' ').trim();
    };
    for (const page of snapshot.package_pages ?? []) {
        for (const table of page.tables ?? []) {
            if (!table || table.length < 2)
                continue;
            const header = table[0].map((cell) => String(cell ?? '').trim().toUpperCase());
            let pinCol = -1;
            let nameCol = -1;
            header.forEach((cell, index) => {
                if (pinCol < 0 && /PIN\s*(NO|NUM|NUMBER|#)|BALL|BUMP/.test(cell))
                    pinCol = index;
                if (nameCol < 0 && /PIN\s*NAME|NAME|SIGNAL|TERMINAL|FUNCTION/.test(cell))
                    nameCol = index;
            });
            if (pinCol < 0 || nameCol < 0 || pinCol === nameCol)
                continue;
            for (const row of table.slice(1)) {
                if (!row || row.length <= Math.max(pinCol, nameCol))
                    continue;
                tryPush(String(row[pinCol] ?? ''), String(row[nameCol] ?? ''));
            }
        }
        const lines = String(page.text || '').split('\n');
        for (let index = 0; index < lines.length; index += 1) {
            const line = lines[index].trim();
            const match = RE_PACKAGE_PIN_LINE.exec(line);
            RE_PACKAGE_PIN_LINE.lastIndex = 0;
            if (!match)
                continue;
            let pinName = parseMnemonicFromLine(match[2]);
            if (!pinName)
                continue;
            const nextLine = String(lines[index + 1] || '').trim();
            if (nextLine
                && !/^\d/.test(nextLine)
                && /^[A-Z0-9/_.+\-\s]{1,20}$/.test(nextLine)
                && /[A-Z]/.test(nextLine)
                && (pinName.length <= 3 || /[/_-]$/.test(pinName) || /^(I\/O|ADDRESS|ADDR|ALT)$/i.test(nextLine))) {
                pinName = `${pinName}${nextLine.replace(/\s+/g, '')}`;
                index += 1;
            }
            tryPush(match[1], pinName);
        }
    }
    return pins.sort((left, right) => left.number - right.number);
}
function extractPackageInfo(snapshot) {
    const pageTexts = (snapshot.package_pages ?? []).map((page) => String(page.text || ''));
    const packageTexts = pageTexts.length ? pageTexts : snapshot.texts;
    const detected = detectPackageName(packageTexts) || detectPackageName(snapshot.texts);
    const dims = (() => {
        const fromPackagePages = extractPackageDimensions(packageTexts);
        if (fromPackagePages.width_mm !== undefined || fromPackagePages.height_mm !== undefined || fromPackagePages.pitch_mm !== undefined) {
            return fromPackagePages;
        }
        return extractPackageDimensions(snapshot.texts);
    })();
    const pins = extractPackagePins(snapshot);
    const normalizedPinCount = (() => {
        const detectedCount = Number(detected?.pinCount ?? 0);
        if (!pins.length)
            return detectedCount;
        if (detectedCount <= 0)
            return pins.length;
        return detectedCount > pins.length + 8 ? pins.length : detectedCount;
    })();
    const normalizedName = (() => {
        const packageType = String(detected?.packageType || '').toUpperCase();
        if (!packageType)
            return detected?.name || '';
        const count = normalizedPinCount || pins.length;
        return count ? `${packageType}-${count}` : packageType;
    })();
    if (!detected && pins.length === 0 && dims.width_mm === undefined && dims.height_mm === undefined && dims.pitch_mm === undefined) {
        return undefined;
    }
    return {
        name: normalizedName,
        package_type: detected?.packageType || '',
        pin_count: normalizedPinCount || pins.length,
        width_mm: dims.width_mm,
        height_mm: dims.height_mm,
        pitch_mm: dims.pitch_mm,
        source: 'sensor-pdf',
        pins,
    };
}
function sanitizeFilename(filename) {
    return filename.replace(/[^A-Za-z0-9._-]/g, '_');
}
function normaliseAccess(raw) {
    const value = raw.toUpperCase().replace(/\s|-/g, '').replace(/\//g, '');
    if (['RW', 'READWRITE'].includes(value))
        return 'RW';
    if (['RO', 'READONLY', 'R'].includes(value))
        return 'RO';
    if (['WO', 'WRITEONLY', 'W'].includes(value))
        return 'WO';
    if (['RC', 'READCLEAR'].includes(value))
        return 'RC';
    if (value.includes('W1C') || value.includes('RW1C'))
        return 'W1C';
    return 'RW';
}
function parseHex(value) {
    const trimmed = value.trim().toUpperCase();
    if (!trimmed)
        return -1;
    const hexMatch = /^(?:0X)?([0-9A-F]{1,4})H?$/.exec(trimmed);
    if (hexMatch) {
        return Number.parseInt(hexMatch[1], 16);
    }
    const decimalMatch = /^(\d{1,5})$/.exec(trimmed);
    if (decimalMatch) {
        return Number.parseInt(decimalMatch[1], 10);
    }
    return -1;
}
function detectVendor(texts) {
    const sample = texts.slice(0, 8).join('\n');
    for (const entry of SENSOR_VENDORS) {
        const match = entry.pattern.exec(sample);
        if (match) {
            return { vendor: entry.vendor, vendorName: entry.vendorName, partNumber: match[0].toUpperCase() };
        }
    }
    const sampleUpper = sample.toUpperCase();
    for (const entry of SENSOR_VENDORS) {
        if (sampleUpper.includes(entry.vendorName.toUpperCase())) {
            return { vendor: entry.vendor, vendorName: entry.vendorName, partNumber: '' };
        }
    }
    return { vendor: 'unknown', vendorName: 'Unknown', partNumber: '' };
}
function detectSensorType(texts) {
    const sample = texts.slice(0, 6).join('\n');
    for (const [sensorType, pattern] of SENSOR_TYPES) {
        if (pattern.test(sample))
            return sensorType;
    }
    return 'unknown';
}
function extractSummary(texts) {
    const { vendor, vendorName, partNumber } = detectVendor(texts);
    const scan = texts.slice(0, 10).join('\n');
    const summary = {
        part_number: partNumber,
        vendor,
        vendor_name: vendorName,
        sensor_type: detectSensorType(texts),
        description: '',
        who_am_i_reg: -1,
        who_am_i_value: -1,
        supply_voltage_min: 0,
        supply_voltage_max: 0,
        temp_range_min: -40,
        temp_range_max: 85,
    };
    for (const line of scan.split('\n').map((value) => value.trim())) {
        if (line.length <= 15 || /^©|^Rev|^Doc|^www/i.test(line))
            continue;
        if (/(digital|sensor|accel|gyro|press|temperature|humidity|magnetic|mems|imu|converter|monitor|expander)/i.test(line)) {
            summary.description = line.slice(0, 200);
            break;
        }
    }
    const whoValueMatch = RE_WHO_AM_I.exec(scan);
    if (whoValueMatch) {
        summary.who_am_i_value = Number.parseInt(whoValueMatch[1], 16);
    }
    RE_WHO_AM_I.lastIndex = 0;
    const whoRegMatch = /(?:WHO[\s_]*AM[\s_]*I|CHIP[\s_]*ID|DEVICE[\s_]*ID)\s*(?:\(?\s*(?:0[xX])([0-9A-Fa-f]{2})\s*\)?)/i.exec(scan);
    if (whoRegMatch)
        summary.who_am_i_reg = Number.parseInt(whoRegMatch[1], 16);
    const vddTable = /\bVDD\b[^\n]{0,60}?(\d+\.\d+)\s+(\d+\.?\d*)\s+(\d+\.?\d*)\s*V/i.exec(scan);
    if (vddTable) {
        const values = [Number(vddTable[1]), Number(vddTable[2]), Number(vddTable[3])].sort((a, b) => a - b);
        if (values[0] >= 0.5 && values[0] <= 5.5) {
            summary.supply_voltage_min = values[0];
            summary.supply_voltage_max = values[values.length - 1];
        }
    }
    else {
        const vRange = /(?:VDD|supply|V_?DD)\s*[=:]\s*(\d+\.?\d*)\s*(?:V|to)\s*(?:to\s+)?(\d+\.?\d*)\s*V?/i.exec(scan)
            || /(\d+\.?\d*)\s*V\s*(?:to|\u2013|-)\s*(\d+\.?\d*)\s*V/i.exec(scan);
        if (vRange) {
            const low = Number(vRange[1]);
            const high = Number(vRange[2]);
            if (low >= 0.5 && high <= 5.5) {
                summary.supply_voltage_min = Math.min(low, high);
                summary.supply_voltage_max = Math.max(low, high);
            }
        }
    }
    const tempMatch = /(?:operating|ambient)\s*(?:temperature)?[:\s]*([+-]?\d+)\s*°?C?\s*(?:to|-)\s*([+-]?\d+)\s*°?C?/i.exec(scan);
    if (tempMatch) {
        summary.temp_range_min = Number(tempMatch[1]);
        summary.temp_range_max = Number(tempMatch[2]);
    }
    return summary;
}
function extractAddresses(texts) {
    const sample = texts.slice(0, 30).join('\n');
    const sampleUpper = sample.toUpperCase();
    const hasI2c = /\bI2C\b|I²C|\bIIC\b|TWI|2-wire/i.test(sample);
    const hasSpi = /\bSPI\b|3-wire|4-wire|serial\s*peripheral/i.test(sample);
    const hasI3c = /\bI3C\b|MIPI\s*I3C/i.test(sample);
    const addresses = new Set();
    const result = {
        protocol: hasI2c && hasSpi ? 'i2c+spi' : hasI2c ? 'i2c' : hasSpi ? 'spi' : hasI3c ? 'i3c' : 'unknown',
        i2c_addresses: [],
        i2c_address_pin: '',
        spi_max_freq_hz: 0,
        spi_max_freq_mhz: 0,
        spi_mode: -1,
        spi_word_size: 8,
    };
    for (const match of sample.matchAll(RE_I2C_ADDR)) {
        const value = match[1] || match[2];
        if (!value)
            continue;
        const addr = Number.parseInt(value, 16);
        if (addr >= 0x03 && addr <= 0x77)
            addresses.add(addr);
    }
    RE_I2C_ADDR.lastIndex = 0;
    for (const match of sample.matchAll(RE_I2C_7BIT)) {
        const addr = Number.parseInt(match[1], 16);
        if (addr >= 0x03 && addr <= 0x77)
            addresses.add(addr);
    }
    RE_I2C_7BIT.lastIndex = 0;
    for (const match of sample.matchAll(/(?:SDO|AD[O0]|ADDR|SA0|A0)\s*(?:=|to)?\s*(?:GND|LOW|0|VSS|VDD|HIGH|1|VDDIO)\s*[→:=\s]+\s*(?:0[xX])([0-9A-Fa-f]{2})/gi)) {
        const addr = Number.parseInt(match[1], 16);
        if (addr >= 0x03 && addr <= 0x77)
            addresses.add(addr);
    }
    for (const match of sample.matchAll(/(?:slave|I2C|device|choose|select)\s+(?:\S+\s+){0,3}address\s+(?:0[xX])([0-9A-Fa-f]{2})(?:\s*,\s*(?:0[xX])([0-9A-Fa-f]{2}))?(?:\s*,\s*(?:0[xX])([0-9A-Fa-f]{2}))?(?:\s*,\s*(?:0[xX])([0-9A-Fa-f]{2}))?/gi)) {
        for (let index = 1; index <= 4; index += 1) {
            const value = match[index];
            if (!value)
                continue;
            const addr = Number.parseInt(value, 16);
            if (addr >= 0x03 && addr <= 0x77)
                addresses.add(addr);
        }
    }
    for (const match of sample.matchAll(/[01]{6,7}\s*\(\s*(?:0[xX])([0-9A-Fa-f]{2})\s*\)/g)) {
        const addr = Number.parseInt(match[1], 16);
        if (addr >= 0x03 && addr <= 0x77)
            addresses.add(addr);
    }
    if (addresses.size === 0 && /DEVICE\s*ADDRESS|ADDRESS\s*PIN|SLAVE\s*ADDRESS/.test(sampleUpper)) {
        for (const match of sample.matchAll(/\b([01]{7})\b/g)) {
            const addr = Number.parseInt(match[1], 2);
            if (addr >= 0x03 && addr <= 0x77)
                addresses.add(addr);
        }
    }
    result.i2c_addresses = [...addresses].sort((a, b) => a - b).map((addr) => `0x${addr.toString(16).toUpperCase().padStart(2, '0')}`);
    const pinMatch = /\b(SDO|AD[O0]|ADDR|SA0|A0)\b.*(?:GND|VDD|VDDIO|address|address\s*select)/i.exec(sample)
        || /(?:pin|input)\s*(SDO|AD[O0]|ADDR|SA0|A0)\s*(?:selects?|configures?|determines?|sets?).{0,30}address/i.exec(sample);
    if (pinMatch)
        result.i2c_address_pin = pinMatch[1].toUpperCase();
    const spiFreq = /(?:SPI|SCLK|SCK)\s*(?:clock\s*)?(?:frequency|speed|max)?\s*[=:≤<]?\s*(\d+)\s*(MHz|kHz)|(?:up\s+to\s+)(\d+)\s*(MHz|kHz)\s*(?:SPI|SCLK|SCK|serial\s*clock)/i.exec(sample);
    if (spiFreq) {
        const freq = Number(spiFreq[1] || spiFreq[3]);
        const unit = (spiFreq[2] || spiFreq[4] || '').toUpperCase();
        result.spi_max_freq_hz = freq * (unit === 'MHZ' ? 1_000_000 : 1_000);
        result.spi_max_freq_mhz = result.spi_max_freq_hz / 1_000_000;
    }
    const spiMode = /SPI\s*mode\s*['\u2018\u2019\u201C\u201D"]?(\d)['\u2018\u2019\u201C\u201D"]?|CPOL\s*=\s*['\u2018\u2019\u201C\u201D"]?(\d)['\u2018\u2019\u201C\u201D"]?\s*,?\s*CPHA\s*=\s*['\u2018\u2019\u201C\u201D"]?(\d)['\u2018\u2019\u201C\u201D"]?/i.exec(sample);
    if (spiMode) {
        result.spi_mode = spiMode[1] ? Number(spiMode[1]) : Number(spiMode[2]) * 2 + Number(spiMode[3]);
    }
    return result;
}
function isRegisterTable(header) {
    const cols = {};
    for (let index = 0; index < header.length; index += 1) {
        const cell = header[index].toUpperCase().replace(/\s+/g, ' ').trim();
        if (!cell)
            continue;
        if (/^REGISTER\s*ADDRESS|^REG\s*ADDRESS|^REG\s*ADDR|^ADDR|^OFFSET|^ADDRESS/.test(cell))
            cols.addr = index;
        else if (/^REGISTER\s*NAME|^NAME|^REGISTER$|^MNEMONIC|^SYMBOL|^REG\s*NAME/.test(cell))
            cols.name = index;
        else if (/^TYPE|^ACCESS|^R\/?W|^MODE/.test(cell))
            cols.access = index;
        else if (/^RESET|^DEFAULT|^POR|^INITIAL/.test(cell))
            cols.reset = index;
        else if (/^DESC|^FUNCTION|^COMMENT|^NOTE/.test(cell))
            cols.desc = index;
        else if (/^SIZE|^WIDTH|^BYTES|^BITS/.test(cell))
            cols.size = index;
    }
    return cols.addr !== undefined && cols.name !== undefined ? cols : null;
}
function resolveRegisterTable(table) {
    const headerSearchDepth = Math.min(3, table.length);
    for (let headerIndex = 0; headerIndex < headerSearchDepth; headerIndex += 1) {
        const header = table[headerIndex].map((cell) => String(cell ?? '').trim());
        const cols = isRegisterTable(header);
        if (!cols)
            continue;
        return {
            rows: [header, ...table.slice(headerIndex + 1).map((row) => row.map((cell) => String(cell ?? '').trim()))],
            cols,
        };
    }
    return null;
}
function cleanRegisterName(name, address) {
    let cleaned = name.trim();
    if (!cleaned || /^(RESERVED|—|-|–|N\/A)$/i.test(cleaned))
        return `RESERVED_${address.toString(16).toUpperCase().padStart(2, '0')}`;
    cleaned = cleaned.replace(/[\s-]+/g, '_').toUpperCase().replace(/[^A-Z0-9_]/g, '');
    return cleaned || `REG_${address.toString(16).toUpperCase().padStart(2, '0')}`;
}
function extractRegistersFromTable(table, cols) {
    const registers = [];
    const seen = new Set();
    for (const row of table.slice(1)) {
        if (!row || cols.addr === undefined || cols.name === undefined)
            continue;
        const rawAddr = String(row[cols.addr] ?? '').trim();
        if (!rawAddr || ['—', '-', '–', '…', 'Reserved'].includes(rawAddr))
            continue;
        const address = parseHex(rawAddr);
        if (address < 0 || address > 0xFFFF || seen.has(address))
            continue;
        const rawName = String(row[cols.name] ?? '').trim();
        if (!rawName)
            continue;
        const access = cols.access !== undefined ? normaliseAccess(String(row[cols.access] ?? '').trim()) : 'RW';
        const reset = cols.reset !== undefined ? parseHex(String(row[cols.reset] ?? '').trim()) : 0;
        const sizeRaw = cols.size !== undefined ? Number(String(row[cols.size] ?? '').trim()) : 1;
        const size = Number.isFinite(sizeRaw) && sizeRaw >= 1 && sizeRaw <= 4 ? sizeRaw : 1;
        const description = cols.desc !== undefined ? String(row[cols.desc] ?? '').trim() : '';
        const name = cleanRegisterName(rawName, address);
        seen.add(address);
        registers.push({
            address: `0x${address.toString(16).toUpperCase().padStart(2, '0')}`,
            address_int: address,
            name,
            c_name: name,
            size,
            access,
            reset_value: `0x${Math.max(reset, 0).toString(16).toUpperCase().padStart(2, '0')}`,
            description,
            fields: [],
        });
    }
    return registers;
}
function extractPointerRegisters(texts) {
    const fullText = texts.join('\n');
    const ptrPattern = /(?:Pointer\s*Address\s*)(?:0[xX])?([0-9A-Fa-f]{1,4})\s*[hH]?\s*\(([^)]*)\)/gi;
    const sectionPattern = /(?:\d+\.)+\d+\s+(.+?)\s*(?:Register|Reg)\s*$/gim;
    const resetPattern = /Reset\s*State\s*[:\s]+(?:0[xX])?([0-9A-Fa-f]{1,8})\s*[hH]?/i;
    const sections = [];
    for (const match of fullText.matchAll(sectionPattern)) {
        sections.push({ position: match.index ?? 0, name: match[1].trim() });
    }
    const registers = [];
    const seen = new Set();
    for (const match of fullText.matchAll(ptrPattern)) {
        const address = parseHex(match[1]);
        if (address < 0 || address > 0xFF || seen.has(address))
            continue;
        const accessRaw = match[2].trim();
        let access = 'RW';
        if (/read\s*only|RO/i.test(accessRaw))
            access = 'RO';
        else if (/write\s*only|WO/i.test(accessRaw))
            access = 'WO';
        let name = `REG_${address.toString(16).toUpperCase().padStart(2, '0')}`;
        for (let index = sections.length - 1; index >= 0; index -= 1) {
            const section = sections[index];
            if (section.position < (match.index ?? 0) && ((match.index ?? 0) - section.position) < 500) {
                const cleaned = section.name.toUpperCase().replace(/[\s-]+/g, '_').replace(/[^A-Z0-9_]/g, '');
                if (cleaned.length > 2)
                    name = cleaned.replace(/^(?:THE_*)?/, '') || name;
                break;
            }
        }
        const vicinity = fullText.slice((match.index ?? 0) + match[0].length, (match.index ?? 0) + match[0].length + 200);
        const resetMatch = resetPattern.exec(vicinity);
        const reset = resetMatch ? Math.max(parseHex(resetMatch[1]), 0) : 0;
        seen.add(address);
        registers.push({
            address: `0x${address.toString(16).toUpperCase().padStart(2, '0')}`,
            address_int: address,
            name,
            c_name: name,
            size: 1,
            access,
            reset_value: `0x${reset.toString(16).toUpperCase().padStart(2, '0')}`,
            description: `Pointer register 0x${address.toString(16).toUpperCase().padStart(2, '0')}`,
            fields: [],
        });
    }
    return registers;
}
function extractCalibrationRegisters(texts) {
    const fullText = texts.join('\n');
    const pattern = /(?:0[xX])([0-9A-Fa-f]{2})\s*\/\s*(?:0[xX])([0-9A-Fa-f]{2})\s+(dig_[A-Z]\d+)\s+(unsigned|signed)\s+(short|int|long|char)/gi;
    const registers = [];
    const seen = new Set();
    for (const match of fullText.matchAll(pattern)) {
        const address = Number.parseInt(match[1], 16);
        if (seen.has(address))
            continue;
        seen.add(address);
        const dataType = match[4].toLowerCase();
        const size = dataType === 'short' ? 2 : dataType === 'char' ? 1 : 4;
        const name = `CALIB_${match[3].toUpperCase()}`;
        registers.push({
            address: `0x${address.toString(16).toUpperCase().padStart(2, '0')}`,
            address_int: address,
            name,
            c_name: name,
            size,
            access: 'RO',
            reset_value: '0x00',
            description: `Calibration ${match[3].toUpperCase()} (${match[4].toLowerCase() === 'unsigned' ? 'u' : 's'}${size * 8})`,
            fields: [],
        });
    }
    return registers;
}
function extractRegistersFromText(texts) {
    const registers = [];
    const seen = new Set();
    const patterns = [
        { regex: /(?:0[xX])([0-9A-Fa-f]{2,4})\s{1,8}([A-Z][A-Z0-9_]{2,30})\s{1,8}(R\/?W|RO|WO|R|W|Read|Write|Read\/Write|Read-only|Write-only)?/gi, addrGroup: 1, nameGroup: 2, accessGroup: 3 },
        { regex: /[Rr]egister\s+(?:0[xX])?([0-9A-Fa-f]{2,4})\s*[:\s]+([A-Z_][A-Z0-9_]{2,30})/g, addrGroup: 1, nameGroup: 2 },
        { regex: /([A-Z][A-Z0-9_]{2,30})\s*\(\s*(?:addr(?:ess)?[:\s]*)?(?:0[xX])([0-9A-Fa-f]{2,4})\s*(?:[hH])?\s*\)/g, addrGroup: 2, nameGroup: 1 },
    ];
    for (const text of texts) {
        for (const line of text.split('\n').map((value) => value.trim()).filter(Boolean)) {
            for (const pattern of patterns) {
                const match = pattern.regex.exec(line);
                pattern.regex.lastIndex = 0;
                if (!match)
                    continue;
                const address = parseHex(match[pattern.addrGroup]);
                const rawName = match[pattern.nameGroup];
                const name = cleanRegisterName(rawName, address);
                if (address < 0 || address > 0xFFFF || seen.has(address) || ['RESERVED', 'TABLE', 'REGISTER', 'SECTION', 'PAGE', 'FIGURE', 'NOTE', 'BIT', 'DESCRIPTION'].includes(name))
                    continue;
                seen.add(address);
                const access = pattern.accessGroup && match[pattern.accessGroup] ? normaliseAccess(match[pattern.accessGroup]) : 'RW';
                registers.push({
                    address: `0x${address.toString(16).toUpperCase().padStart(2, '0')}`,
                    address_int: address,
                    name,
                    c_name: name,
                    size: 1,
                    access,
                    reset_value: '0x00',
                    description: line.slice(0, 120),
                    fields: [],
                });
                break;
            }
        }
    }
    return registers;
}
function dedupeRegisters(registers) {
    const byAddress = new Map();
    for (const register of [...registers].sort((left, right) => left.address_int - right.address_int)) {
        if (!byAddress.has(register.address_int))
            byAddress.set(register.address_int, register);
    }
    return [...byAddress.values()];
}
function extractBoschFields(table) {
    const fields = [];
    if (!table || table.length < 3)
        return fields;
    for (const row of table.slice(1)) {
        if (!row)
            continue;
        const values = row.map((cell) => String(cell ?? '').trim()).filter(Boolean);
        const allText = values.join(' ');
        const bitMatch = /Bit\s+([\d,\s]+)/i.exec(allText);
        if (!bitMatch)
            continue;
        const bitNumbers = [...bitMatch[1].matchAll(/\d+/g)].map((match) => Number(match[0]));
        if (bitNumbers.length === 0)
            continue;
        const bitHigh = Math.max(...bitNumbers);
        const bitLow = Math.min(...bitNumbers);
        let fieldName = '';
        let description = '';
        for (const cell of values) {
            if (/^Bit\s/i.test(cell) || /^Register|^"/i.test(cell))
                continue;
            const named = /(\w+)\s*\[\d+(?::\d+)?\]/.exec(cell);
            if (named && !fieldName) {
                fieldName = named[1].trim();
                continue;
            }
            if (!fieldName && cell.length < 30 && !/\s{2,}/.test(cell)) {
                fieldName = cell;
                continue;
            }
            if (cell.length > 10)
                description = cell;
        }
        if (!fieldName)
            continue;
        const cleanName = fieldName.replace(/[\s-]+/g, '_').toUpperCase().replace(/\[.*?\]/g, '').replace(/[^A-Z0-9_]/g, '');
        if (!cleanName)
            continue;
        fields.push({
            name: cleanName,
            bits: bitHigh !== bitLow ? `${bitHigh}:${bitLow}` : String(bitHigh),
            bit_high: bitHigh,
            bit_low: bitLow,
            access: 'RW',
            reset_value: '0x00',
            description: description.slice(0, 200),
        });
    }
    return fields;
}
function attachBoschFields(snapshot, registers) {
    if (!snapshot.detail_pages || snapshot.detail_pages.length === 0)
        return;
    const byAddress = new Map(registers.map((register) => [register.address_int, register]));
    for (const page of snapshot.detail_pages) {
        for (const table of page.tables ?? []) {
            if (!table || table.length < 3)
                continue;
            const header = table[0].map((cell) => String(cell ?? '').trim().toUpperCase());
            let targetRegister;
            for (const cell of header) {
                if (/0[Xx][0-9A-F]{2,4}\s*[-–…]/.test(cell))
                    continue;
                const match = /(?:REGISTER|REG)\s*(?:0[Xx])([0-9A-F]{2,4})\b/i.exec(cell);
                if (!match)
                    continue;
                targetRegister = byAddress.get(parseHex(match[1]));
                if (targetRegister)
                    break;
            }
            if (!targetRegister)
                continue;
            const fields = extractBoschFields(table);
            if (fields.length > 0) {
                targetRegister.fields = fields;
            }
        }
    }
}
function parseSensorSnapshot(snapshot) {
    const summary = extractSummary(snapshot.texts);
    const address = extractAddresses(snapshot.texts);
    const packageInfo = extractPackageInfo(snapshot);
    const allRegisters = [];
    for (const page of snapshot.register_pages) {
        for (const table of page.tables ?? []) {
            if (!table || table.length < 3)
                continue;
            const resolved = resolveRegisterTable(table);
            if (!resolved)
                continue;
            allRegisters.push(...extractRegistersFromTable(resolved.rows, resolved.cols));
        }
    }
    if (allRegisters.length === 0) {
        allRegisters.push(...extractPointerRegisters(snapshot.texts));
    }
    allRegisters.push(...extractCalibrationRegisters(snapshot.texts));
    if (allRegisters.length === 0) {
        allRegisters.push(...extractRegistersFromText(snapshot.texts));
    }
    const registers = dedupeRegisters(allRegisters);
    attachBoschFields(snapshot, registers);
    if (summary.who_am_i_reg === -1) {
        const who = registers.find((register) => /WHO_AM_I|CHIP_ID|DEVICE_ID|(^|_)ID$/.test(register.name));
        if (who) {
            summary.who_am_i_reg = who.address_int;
            const reset = parseHex(String(who.reset_value ?? '0'));
            if (summary.who_am_i_value === -1 && reset > 0)
                summary.who_am_i_value = reset;
        }
    }
    if (!summary.part_number && registers.length === 0 && (address.i2c_addresses?.length ?? 0) === 0 && !packageInfo)
        return null;
    return {
        summary,
        address,
        package: packageInfo,
        register_map: {
            register_count: registers.length,
            address_bits: 8,
            auto_increment: true,
            registers,
        },
    };
}
async function tryParseSensorPdfNative(rootDir, uploadPath, filename, extractSnapshot) {
    const snapshot = await extractSnapshot(uploadPath, filename);
    if (!snapshot)
        return null;
    const parsed = parseSensorSnapshot(snapshot);
    if (!parsed)
        return null;
    const hasRegisters = (parsed.register_map?.registers?.length ?? 0) > 0;
    const hasPackage = Boolean(parsed.package?.name || (parsed.package?.pins?.length ?? 0) > 0);
    if (!hasRegisters && !hasPackage)
        return null;
    const jobId = (0, node_crypto_1.randomUUID)().replace(/-/g, '').slice(0, 12);
    const safeName = sanitizeFilename(filename);
    const finalPath = path.join((0, runtime_paths_1.uploadArtifactDir)(rootDir, 'sensor-jobs'), `${jobId}_${safeName}`);
    await node_fs_1.promises.mkdir(path.dirname(finalPath), { recursive: true });
    await node_fs_1.promises.rename(uploadPath, finalPath);
    const entry = {
        job_id: jobId,
        filename: safeName,
        upload_path: finalPath,
        result: parsed,
    };
    await (0, job_registry_1.saveSensorJob)(rootDir, entry);
    return { job_id: jobId, filename: safeName, result: parsed };
}
