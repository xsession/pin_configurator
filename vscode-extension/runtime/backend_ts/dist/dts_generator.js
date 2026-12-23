"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.generateOverlay = generateOverlay;
const device_drivers_json_1 = __importDefault(require("./generated/device_drivers.json"));
const zephyr_family_1 = require("./zephyr_family");
const KCONFIG_MAP = {
    'ti,mspm0-uart': ['CONFIG_SERIAL=y', 'CONFIG_UART_CONSOLE=y'],
    'ti,mspm0-spi': ['CONFIG_SPI=y'],
    'ti,mspm0-i2c': ['CONFIG_I2C=y'],
    'ti,mspm0-can': ['CONFIG_CAN=y'],
    'ti,mspm0-gpio': ['CONFIG_GPIO=y'],
    'ti,mspm0-timer': ['CONFIG_COUNTER=y'],
    'ti,mspm0-timer-pwm': ['CONFIG_PWM=y'],
    'ti,mspm0-adc': ['CONFIG_ADC=y'],
    'ti,mspm0-dac': [],
    'ti,mspm0-comp': [],
    // Current RP2040 compatibles used by Zephyr 4.4.x.
    'raspberrypi,pico-uart': ['CONFIG_SERIAL=y', 'CONFIG_UART_CONSOLE=y'],
    'raspberrypi,pico-spi': ['CONFIG_SPI=y'],
    'raspberrypi,pico-i2c': ['CONFIG_I2C=y'],
    'raspberrypi,pico-pwm': ['CONFIG_PWM=y'],
    'raspberrypi,pico-adc': ['CONFIG_ADC=y'],
    'raspberrypi,pico-gpio-port': ['CONFIG_GPIO=y'],
    // Backward-compatible aliases for saved projects created by older releases.
    'raspberrypi,rp2040-uart': ['CONFIG_SERIAL=y', 'CONFIG_UART_CONSOLE=y'],
    'raspberrypi,rp2040-spi': ['CONFIG_SPI=y'],
    'raspberrypi,rp2040-i2c': ['CONFIG_I2C=y'],
    'raspberrypi,rp2040-pwm': ['CONFIG_PWM=y'],
    'raspberrypi,rp2040-adc': ['CONFIG_ADC=y'],
    'raspberrypi,rp2040-gpio': ['CONFIG_GPIO=y'],
};
const DEVICE_KCONFIG_MAP = {
    'bosch,bme280': ['CONFIG_SENSOR=y', 'CONFIG_BME280=y'],
    'st,lis2dh': ['CONFIG_SENSOR=y', 'CONFIG_LIS2DH=y'],
    'solomon,ssd1306fb': ['CONFIG_DISPLAY=y', 'CONFIG_SSD1306=y'],
    'sitronix,st7789v': ['CONFIG_DISPLAY=y', 'CONFIG_ST7789V=y'],
};
const DEVICE_CATEGORY_KCONFIG = {
    sensor: ['CONFIG_SENSOR=y'],
    display: ['CONFIG_DISPLAY=y'],
};
const ARDUINO_DEVICE_SNIPPETS = {
    'bosch,bme280': [
        '  // Example: Adafruit_BME280 bme280;',
        '  // bme280.begin(0x76);',
    ],
    'solomon,ssd1306fb': [
        '  // Example: Adafruit_SSD1306 display(128, 64, &Wire);',
        '  // display.begin(SSD1306_SWITCHCAPVCC, 0x3C);',
    ],
    'sitronix,st7789v': [
        '  // Example: Adafruit_ST7789 display(TFT_CS, TFT_DC, TFT_RST);',
        '  // display.init(240, 320);',
    ],
};
const BOARD_BUILD_PROFILES = {
    rpi_pico: {
        arduino: {
            fqbn: 'arduino:mbed_rp2040:pico',
        },
        platformio: {
            platform: 'raspberrypi',
            board: 'pico',
            framework: 'arduino',
            monitor_speed: '115200',
        },
    },
};
const SUPPORTED_TARGETS = ['zephyr', 'arduino', 'platformio', 'baremetal'];
// Accepted so the shared web UI can ask for it, but generated only by the Python backend.
const PYTHON_ONLY_TARGETS = ['ti-sysconfig'];
function normalizeTargets(targets) {
    const requested = targets === undefined ? [...SUPPORTED_TARGETS] : targets;
    const normalized = [];
    for (const raw of requested) {
        const target = String(raw ?? '').trim().toLowerCase();
        if (!target)
            continue;
        if (!SUPPORTED_TARGETS.includes(target) && !PYTHON_ONLY_TARGETS.includes(target)) {
            throw new Error(`Unsupported output target ${JSON.stringify(raw)}; supported targets: ${SUPPORTED_TARGETS.join(', ')}`);
        }
        if (!normalized.includes(target))
            normalized.push(target);
    }
    if (!normalized.length)
        throw new Error('At least one output target is required');
    return normalized;
}
function targetProfile(boardName, target, targetOptions = {}) {
    return {
        ...(BOARD_BUILD_PROFILES[boardName]?.[target] ?? {}),
        ...(targetOptions[target] ?? {}),
    };
}
function yamlScalar(value) {
    return JSON.stringify(value);
}
function functionMacro(functionId) {
    const names = {
        0: 'MSPM0_PIN_FUNCTION_ANALOG',
        1: 'MSPM0_PIN_FUNCTION_GPIO',
    };
    return names[functionId] ?? `MSPM0_PIN_FUNCTION_${functionId}`;
}
function pinctrlNodeName(assignment) {
    return `${assignment.peripheral}_${assignment.signal}_${assignment.pin_name.toLowerCase()}`;
}
function sanitizeSymbol(value) {
    return value.toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'PIN';
}
function pinNumericValue(pinName, fallback) {
    const match = pinName.match(/(\d+)$/);
    return match ? Number(match[1]) : fallback;
}
function sanitizeNodeName(value) {
    return value.toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '') || 'device';
}
function parseAddress(address) {
    const text = (address ?? '').trim().toLowerCase();
    if (!text)
        return null;
    const parsed = text.startsWith('0x') ? Number.parseInt(text.slice(2), 16) : Number.parseInt(text, 10);
    return Number.isFinite(parsed) ? parsed : null;
}
function busKind(bus) {
    const lowered = (bus ?? '').toLowerCase();
    for (const prefix of ['i2c', 'spi', 'uart']) {
        if (lowered.startsWith(prefix))
            return prefix;
    }
    return lowered;
}
function dtsCommentText(value) {
    return String(value ?? '').replace(/\s+/g, ' ').replace(/\*\//g, '* /').trim();
}
// The Python server's src/data/device_drivers.json; the two generators are compared in tests/test_backend_parity.py.
const DEVICE_DRIVERS = device_drivers_json_1.default;
const DEVICE_ALIASES = { 'solomon,ssd1306fb': 'solomon,ssd1306' };
function gpioPhandle(wire, flags) {
    const match = /^(gpio[a-z0-9]*) (\d{1,3})$/.exec(wire ?? '');
    if (!match)
        return '';
    const words = flags.split(' ').filter(Boolean);
    const active = words[0] === 'low' ? 'GPIO_ACTIVE_LOW' : 'GPIO_ACTIVE_HIGH';
    const more = [active, ...words.slice(1)].join(' | ');
    return `<&${match[1]} ${Number(match[2])} ${words.length > 1 ? `(${more})` : more}>`;
}
/** The properties of a panel with this many pixels. The ILI9341 is 240 wide and 320 high; the other way round it is turned. */
function sized(props, width, height) {
    if (!width || !height || !props.some((prop) => prop.startsWith('width = ')))
        return props;
    const changed = { width: `<${width}>`, height: `<${height}>`, 'multiplex-ratio': `<${height - 1}>`, rotation: width > height ? '<90>' : '<0>' };
    return props.map((prop) => { const name = prop.split(' = ')[0]; return name in changed ? `${name} = ${changed[name]};` : prop; });
}
function gpioLines(gpios, wires) {
    const lines = [];
    for (const [signal, target] of Object.entries(gpios)) {
        const [prop, ...flags] = String(target).split(' ');
        const pin = gpioPhandle(wires[signal], flags.join(' '));
        if (pin && /^[a-z0-9,-]*gpios$/.test(prop))
            lines.push(`${prop} = ${pin};`);
    }
    return lines;
}
function generateExternalDeviceZephyr(devices) {
    const blocks = [];
    const kconfigs = new Set();
    const selects = new Map();
    let chosen = '';
    for (const device of devices) {
        if (!(device.frameworks ?? []).includes('zephyr') || !device.compatible)
            continue;
        const compatible = DEVICE_ALIASES[device.compatible] ?? device.compatible;
        const driver = DEVICE_DRIVERS[compatible] ?? {};
        const parent = driver.parent;
        if (!device.bus && !parent && !driver.root)
            continue;
        const spi = busKind(device.bus) === 'spi';
        const wires = Object.fromEntries(Object.entries(device.wires ?? {}).map(([key, value]) => [key.toUpperCase(), String(value)]));
        if (Object.keys(wires).length) {
            const missing = [...(driver.needs ?? []), ...(spi ? driver.spi_needs ?? [] : [])].filter((signal) => !gpioPhandle(wires[signal], ''));
            if (missing.length) {
                blocks.push(`/* ${dtsCommentText(device.display)}: not written, ${missing.join(', ')} not wired to a GPIO */\n`);
                continue;
            }
        }
        else if (driver.needs?.length && !device.bus)
            continue;
        let nodeId = sanitizeNodeName(device.id);
        if (!/^[a-z]/.test(nodeId))
            nodeId = `part_${nodeId}`;
        const compatTail = sanitizeNodeName(compatible.slice(compatible.indexOf(',') + 1));
        let addressValue = parseAddress(device.address);
        const selectSignal = spi ? ['CS', 'CSN', 'CE', 'NSS', 'SS'].find((signal) => wires[signal]) : undefined;
        const select = selectSignal ? gpioPhandle(wires[selectSignal], 'low') : '';
        if (select && device.bus) {
            selects.set(device.bus, [...(selects.get(device.bus) ?? []), select]);
            addressValue = selects.get(device.bus).length - 1;
        }
        else if (spi && addressValue === null)
            addressValue = 0;
        const addressed = Boolean(device.bus) && busKind(device.bus) !== 'uart' && addressValue !== null;
        let lines = [`compatible = "${compatible}";`];
        if (addressed)
            lines.push(`reg = <0x${addressValue.toString(16)}>;`);
        if (spi && !parent?.spi_dev)
            lines.push(`spi-max-frequency = <${(driver.mhz ?? 1) * 1000000}>;`);
        if (device.display)
            lines.push(`/* display: ${dtsCommentText(device.display)} */`);
        if (device.notes)
            lines.push(`/* ${dtsCommentText(device.notes)} */`);
        lines.push(...gpioLines({ ...device.gpio_properties, ...driver.gpios }, wires));
        for (const [prop, signals] of Object.entries(driver.lists ?? {})) {
            lines.push(`${prop} = ${signals.map((signal) => gpioPhandle(wires[signal], '') || '<0>').join(', ')};`);
        }
        lines.push(...sized(driver.props ?? [], device.width ?? 0, device.height ?? 0));
        const name = addressed ? `${compatTail}@${addressValue.toString(16)}` : nodeId;
        if (parent) {
            const around = [`compatible = "${parent.compatible}";`, ...(parent.spi_dev ? [`spi-dev = <&${device.bus}>;`] : []), ...gpioLines(parent.gpios, wires), ...parent.lines];
            if (driver.child)
                lines = lines.slice(1);
            else if (!parent.spi_dev)
                lines = lines.filter((line) => !line.startsWith('reg ='));
            let inner = lines.map((line) => `\t\t\t${line}\n`).join('');
            if (!driver.child)
                inner += '\t\t\tstatus = "okay";\n';
            const tail = sanitizeNodeName(parent.compatible.split(',').pop());
            blocks.push(`/ {\n\t${nodeId}_${tail} {\n${around.map((line) => `\t\t${line}\n`).join('')}\n\t\t${nodeId}: ${name} {\n${inner}\t\t};\n\t};\n};\n`);
        }
        else {
            const inner = lines.map((line) => `\t\t${line}\n`).join('');
            blocks.push(`${driver.root ? '/' : `&${device.bus}`} {\n\t${nodeId}: ${name} {\n${inner}\t\tstatus = "okay";\n\t};\n};\n`);
        }
        const characters = compatible === 'hit,hd44780';
        if (Object.keys(wires).length && device.category === 'display' && !characters)
            chosen ||= nodeId;
        if (!characters)
            for (const line of DEVICE_CATEGORY_KCONFIG[device.category ?? ''] ?? [])
                kconfigs.add(line);
        for (const line of [...(DEVICE_KCONFIG_MAP[device.compatible] ?? []), ...(driver.kconfig ?? [])])
            kconfigs.add(line);
        if (parent?.spi_dev)
            kconfigs.add('CONFIG_MIPI_DBI=y');
    }
    for (const [bus, pins] of selects)
        blocks.push(`&${bus} {\n\tcs-gpios = ${pins.join(', ')};\n};\n`);
    if (chosen)
        blocks.push(`/ {\n\tchosen {\n\t\tzephyr,display = &${chosen};\n\t};\n};\n`);
    return { blocks, kconfigs };
}
function generateExternalDeviceArduino(devices) {
    const includes = [];
    const setupLines = [];
    const startedBuses = new Set();
    for (const device of devices) {
        if (!(device.frameworks ?? []).includes('arduino'))
            continue;
        const kind = busKind(device.bus);
        if (kind === 'i2c') {
            if (!includes.includes('#include <Wire.h>'))
                includes.push('#include <Wire.h>');
            if (device.bus && !startedBuses.has(device.bus)) {
                setupLines.push(`  // ${device.bus} for external devices`);
                setupLines.push('  Wire.begin();');
                startedBuses.add(device.bus);
            }
        }
        else if (kind === 'spi') {
            if (!includes.includes('#include <SPI.h>'))
                includes.push('#include <SPI.h>');
            if (device.bus && !startedBuses.has(device.bus)) {
                setupLines.push(`  // ${device.bus} for external devices`);
                setupLines.push('  SPI.begin();');
                startedBuses.add(device.bus);
            }
        }
        setupLines.push(`  // Device: ${device.display} on ${device.bus || 'unassigned bus'}${device.address ? ` (${device.address})` : ''}`);
        if (device.notes)
            setupLines.push(`  // ${device.notes}`);
        setupLines.push(...(ARDUINO_DEVICE_SNIPPETS[device.compatible === 'solomon,ssd1306' ? 'solomon,ssd1306fb' : device.compatible ?? ''] ?? [`  // Compatible: ${device.compatible ?? ''}`]));
    }
    return { includes, setupLines };
}
function arduinoMode(assignment) {
    if (assignment.direction === 'analog')
        return 'INPUT';
    if (assignment.direction === 'out')
        return 'OUTPUT';
    if (assignment.bias_pull_up)
        return 'INPUT_PULLUP';
    return 'INPUT';
}
function baremetalMode(direction) {
    if (direction === 'analog')
        return 'PIN_MODE_ANALOG';
    if (direction === 'out')
        return 'PIN_MODE_OUTPUT';
    return 'PIN_MODE_INPUT';
}
function isRp2040Target(assignments, boardName) {
    if (boardName === 'rpi_pico')
        return true;
    return assignments.some((assignment) => /^(UART|I2C|SPI|PWM|ADC|PIO)/.test((assignment.zephyr_pinmux ?? '').trim()));
}
function zephyrPinmuxExpr(assignment, rp2040 = false) {
    const raw = assignment.zephyr_pinmux?.trim();
    if (raw) {
        if (!rp2040)
            return raw;
        const pwm = raw.match(/^PWM(\d+)_([AB])_GP(\d+)$/);
        if (pwm)
            return `PWM_${pwm[1]}${pwm[2]}_P${pwm[3]}`;
        const adc = raw.match(/^ADC(\d+)_GP(\d+)$/);
        if (adc)
            return `ADC_CH${adc[1]}_P${adc[2]}`;
        return raw.replace(/_GP(?=\d+$)/, '_P');
    }
    return `MSP_PINMUX(${assignment.pincm},${functionMacro(assignment.function_id)})`;
}
function zephyrHeader(assignments, boardName, peripherals, pinctrlHeader = '') {
    const includes = [
        pinctrlHeader ? `#include <zephyr/dt-bindings/pinctrl/${pinctrlHeader}>` : isRp2040Target(assignments, boardName)
            ? '#include <zephyr/dt-bindings/pinctrl/rpi-pico-rp2040-pinctrl.h>'
            : '#include <zephyr/dt-bindings/pinctrl/mspm0-pinctrl.h>',
    ];
    if (peripherals.some((peripheral) => Boolean(peripheral.enabled) && peripheral.name.startsWith('i2c'))) {
        includes.push('#include <zephyr/dt-bindings/i2c/i2c.h>');
    }
    return `/*
 * Auto-generated DTS overlay for ${boardName}
 * Created by Zephyr Pin Configurator
 *
 * SPDX-License-Identifier: Apache-2.0
 */

${includes.join('\n')}

`;
}
function pinProperties(assignment, pinmux, indent, supportsDriveOpenDrain = true) {
    const props = [`${indent}pinmux = <${pinmux}>;`];
    if (assignment.input_enable || assignment.direction === 'in' || assignment.direction === 'io')
        props.push(`${indent}input-enable;`);
    if (assignment.bias_pull_up)
        props.push(`${indent}bias-pull-up;`);
    if (assignment.bias_pull_down)
        props.push(`${indent}bias-pull-down;`);
    // The RP2040/Raspberry Pi Pico Zephyr pinctrl binding does not expose the
    // generic drive-open-drain property. Keep the assignment intent in the shared
    // model, but avoid emitting unsupported DTS into RP2040 overlays.
    if (assignment.drive_open_drain && supportsDriveOpenDrain)
        props.push(`${indent}drive-open-drain;`);
    return props;
}
/** Overlay, prj.conf and notes for the families in zephyr_family.ts. */
function generateFamilyOutput(family, assignments, peripherals, externalDevices, boardName) {
    const { render, header } = zephyr_family_1.RENDERERS[family];
    const enabled = new Map(peripherals.filter((p) => p.enabled).map((p) => [p.name, p]));
    const { nodes, blocks, kconfig, notes } = render(assignments, enabled);
    let overlay = zephyrHeader(assignments, boardName, peripherals, header);
    if (notes.length)
        overlay += `/*\n * Not written:\n${notes.map((note) => ` *   ${dtsCommentText(note)}\n`).join('')} */\n\n`;
    if (nodes.length)
        overlay += `&pinctrl {\n${nodes.join('\n')}};\n\n`;
    const devices = generateExternalDeviceZephyr(externalDevices);
    overlay += [...blocks, ...devices.blocks].map((text) => `${text}\n`).join('');
    const lines = [...new Set(['CONFIG_CLOCK_CONTROL=y', ...kconfig, ...devices.kconfigs])].sort();
    return { overlay: `${overlay.trimEnd()}\n`, prjConf: `# Auto-generated by Zephyr Pin Configurator\n\n${lines.join('\n')}\n`, notes };
}
function generateZephyrOutput(assignments, peripherals, externalDevices, boardName) {
    const periphPins = new Map();
    for (const assignment of assignments) {
        const existing = periphPins.get(assignment.peripheral) ?? [];
        existing.push(assignment);
        periphPins.set(assignment.peripheral, existing);
    }
    const enabledPeripherals = new Map(peripherals.filter((p) => p.enabled).map((p) => [p.name, p]));
    const rp2040 = isRp2040Target(assignments, boardName);
    // Group logical peripherals by the Zephyr device-tree controller they share.
    // RP2040 PWM slices, for example, all belong to the single &pwm node.
    const nodeGroups = new Map();
    for (const [name, peripheral] of [...enabledPeripherals.entries()].sort(([a], [b]) => a.localeCompare(b))) {
        if (name.startsWith('gpio'))
            continue;
        const configs = nodeGroups.get(peripheral.dts_node) ?? [];
        configs.push(peripheral);
        nodeGroups.set(peripheral.dts_node, configs);
    }
    const pinctrlNodes = [];
    const pinctrlStateLabels = new Map();
    if (rp2040) {
        for (const [dtsNode, configs] of [...nodeGroups.entries()].sort(([a], [b]) => a.localeCompare(b))) {
            const pins = configs.flatMap((config) => periphPins.get(config.name) ?? []);
            if (pins.length === 0)
                continue;
            const nodeId = sanitizeNodeName(dtsNode.replace(/^&/, ''));
            const stateLabel = `pcfg_${nodeId}_default`;
            configs.forEach((config) => pinctrlStateLabels.set(config.name, stateLabel));
            let node = `\t${stateLabel}: ${stateLabel} {\n`;
            [...pins].sort((a, b) => a.pincm - b.pincm).forEach((assignment, index) => {
                node += `\t\tgroup${index + 1} {\n`;
                if ((assignment.custom_name ?? '').trim())
                    node += `\t\t\t/* ${assignment.custom_name.trim()} -> ${assignment.pin_name} */\n`;
                node += `${pinProperties(assignment, zephyrPinmuxExpr(assignment, true), '\t\t\t', false).join('\n')}\n`;
                node += '\t\t};\n';
            });
            node += '\t};\n';
            pinctrlNodes.push(node);
        }
    }
    else {
        for (const assignment of [...assignments].sort((a, b) => a.pincm - b.pincm)) {
            const label = pinctrlNodeName(assignment);
            let node = `\t${label}: ${label} {\n`;
            if ((assignment.custom_name ?? '').trim())
                node += `\t\t/* ${assignment.custom_name.trim()} -> ${assignment.pin_name} */\n`;
            node += `${pinProperties(assignment, zephyrPinmuxExpr(assignment), '\t\t').join('\n')}\n`;
            node += '\t};\n';
            pinctrlNodes.push(node);
        }
    }
    const periphBlocks = [];
    const gpioNodes = new Map();
    for (const [name, peripheral] of [...enabledPeripherals.entries()].sort(([a], [b]) => a.localeCompare(b))) {
        if (!name.startsWith('gpio'))
            continue;
        const configs = gpioNodes.get(peripheral.dts_node) ?? [];
        configs.push(peripheral);
        gpioNodes.set(peripheral.dts_node, configs);
    }
    for (const [dtsNode, configs] of [...gpioNodes.entries()].sort(([a], [b]) => a.localeCompare(b))) {
        const coreIds = [...new Set(configs.map((p) => p.core_id).filter(Boolean))].sort();
        const coreComment = coreIds.length > 0 ? `\t/* assigned-core: ${coreIds.join(', ')} */\n` : '';
        periphBlocks.push(`${dtsNode} {\n${coreComment}\tstatus = "okay";\n};\n`);
    }
    const noPinRequired = new Set(['adc0', 'dac0', 'comp0', 'comp1']);
    for (const [dtsNode, configs] of [...nodeGroups.entries()].sort(([a], [b]) => a.localeCompare(b))) {
        const names = configs.map((config) => config.name);
        const pinsForNode = names.flatMap((name) => periphPins.get(name) ?? []);
        if (pinsForNode.length === 0 && !names.some((name) => noPinRequired.has(name)))
            continue;
        let block = `${dtsNode} {\n`;
        const coreIds = [...new Set(configs.map((p) => p.core_id).filter(Boolean))].sort();
        if (coreIds.length > 0)
            block += `\t/* assigned-core: ${coreIds.join(', ')} */\n`;
        block += '\tstatus = "okay";\n';
        if (pinsForNode.length > 0) {
            if (rp2040) {
                const stateLabel = names.map((name) => pinctrlStateLabels.get(name)).find((label) => Boolean(label));
                if (stateLabel)
                    block += `\tpinctrl-0 = <&${stateLabel}>;\n\tpinctrl-names = "default";\n`;
            }
            else {
                const labels = [...pinsForNode]
                    .sort((a, b) => a.pincm - b.pincm)
                    .map((assignment) => `&${pinctrlNodeName(assignment)}`)
                    .join(' ');
                block += `\tpinctrl-0 = <${labels}>;\n\tpinctrl-names = "default";\n`;
            }
        }
        if (names.some((name) => name.startsWith('uart')))
            block += '\tcurrent-speed = <115200>;\n';
        if (names.some((name) => name.startsWith('i2c')))
            block += '\tclock-frequency = <I2C_BITRATE_STANDARD>;\n';
        block += '};\n';
        periphBlocks.push(block);
    }
    let overlay = zephyrHeader(assignments, boardName, peripherals);
    if (pinctrlNodes.length > 0)
        overlay += `&pinctrl {\n${pinctrlNodes.join('\n')}};\n\n`;
    for (const block of periphBlocks)
        overlay += `${block}\n`;
    const deviceZephyr = generateExternalDeviceZephyr(externalDevices);
    for (const block of deviceZephyr.blocks)
        overlay += `${block}\n`;
    const kconfigs = new Set(['CONFIG_CLOCK_CONTROL=y']);
    for (const peripheral of peripherals) {
        if (!peripheral.enabled)
            continue;
        for (const line of KCONFIG_MAP[peripheral.compatible] ?? [])
            kconfigs.add(line);
    }
    for (const line of deviceZephyr.kconfigs)
        kconfigs.add(line);
    const prjConf = `# Auto-generated by Zephyr Pin Configurator\n\n${[...kconfigs].sort().join('\n')}\n`;
    return { overlay: `${overlay.trimEnd()}\n`, prjConf };
}
function arduinoSources(assignments, peripherals, externalDevices, boardName) {
    const constants = [];
    const setupLines = [];
    const sorted = [...assignments].sort((a, b) => a.pincm - b.pincm);
    sorted.forEach((assignment, index) => {
        const symbol = `PIN_${sanitizeSymbol(assignment.peripheral)}_${sanitizeSymbol(assignment.signal)}`;
        const pinValue = pinNumericValue(assignment.pin_name, index + 1);
        const aliasComment = (assignment.custom_name ?? '').trim()
            ? ` // ${(assignment.custom_name ?? '').trim()} -> ${assignment.pin_name}`
            : '';
        constants.push(`constexpr uint8_t ${symbol} = ${pinValue};${aliasComment}`);
        const coreId = peripherals.find((p) => p.name === assignment.peripheral)?.core_id;
        if (coreId)
            setupLines.push(`  // ${assignment.peripheral} owned by ${coreId}`);
        setupLines.push(`  pinMode(${symbol}, ${arduinoMode(assignment)});`);
    });
    const deviceArduino = generateExternalDeviceArduino(externalDevices);
    const includeBlock = deviceArduino.includes.length ? `${deviceArduino.includes.join('\n')}\n` : '';
    const header = `#pragma once\n#include <Arduino.h>\n\n${constants.join('\n')}${constants.length ? '\n' : ''}`;
    const sketch = `#include "pin_config.h"\n${includeBlock}\n// Auto-generated Arduino pin map for ${boardName}\nvoid setup() {\n${[...setupLines, ...deviceArduino.setupLines].join('\n') || '  // No assigned pins'}\n}\n\nvoid loop() {\n}\n`;
    return { header, sketch };
}
function generateArduinoOutput(assignments, peripherals, externalDevices, boardName, profile) {
    const { header, sketch } = arduinoSources(assignments, peripherals, externalDevices, boardName);
    const files = {
        'pin_config.h': header,
        [`${boardName}.ino`]: sketch,
    };
    const fqbn = (profile.fqbn ?? '').trim();
    if (fqbn) {
        files['sketch.yaml'] = `default_fqbn: ${yamlScalar(fqbn)}\n`;
        files['README.generated.md'] = `# Generated Arduino project\n\nBoard FQBN: \`${fqbn}\`\n\nCompile from this sketch directory with:\n\n\`\`\`sh\narduino-cli compile .\n\`\`\`\n`;
    }
    else {
        files['TARGET_MAPPING_REQUIRED.md'] = '# Arduino board mapping required\n\nThe sketch source is complete, but Arduino CLI needs an exact FQBN. Pass `target_options.arduino.fqbn` to `/api/generate` for generic MCU/package definitions.\n';
    }
    return files;
}
function generatePlatformioOutput(assignments, peripherals, externalDevices, boardName, profile) {
    const { header, sketch } = arduinoSources(assignments, peripherals, externalDevices, boardName);
    const files = {
        'include/pin_config.h': header,
        'src/main.cpp': sketch,
    };
    const platform = (profile.platform ?? '').trim();
    const board = (profile.board ?? '').trim();
    const framework = (profile.framework ?? 'arduino').trim() || 'arduino';
    if (platform && board) {
        const environment = sanitizeNodeName(profile.environment ?? board);
        let ini = `[platformio]\ndefault_envs = ${environment}\n\n[env:${environment}]\nplatform = ${platform}\nboard = ${board}\nframework = ${framework}\n`;
        if ((profile.monitor_speed ?? '').trim())
            ini += `monitor_speed = ${profile.monitor_speed.trim()}\n`;
        files['platformio.ini'] = ini;
        files['README.generated.md'] = `# Generated PlatformIO project\n\nEnvironment: \`${environment}\`  \nPlatform: \`${platform}\`  \nBoard: \`${board}\`  \nFramework: \`${framework}\`\n\nCompile from this directory with:\n\n\`\`\`sh\npio run\n\`\`\`\n`;
    }
    else {
        files['platformio.ini.example'] = `; Fill in the exact physical board mapping, then rename this file to platformio.ini.\n[env:generated]\nplatform = <platform-id>\nboard = <board-id>\nframework = ${framework}\n`;
        files['TARGET_MAPPING_REQUIRED.md'] = '# PlatformIO board mapping required\n\nThe source tree is complete, but PlatformIO requires an exact physical board ID. Pass `target_options.platformio.platform` and `target_options.platformio.board` to `/api/generate` for generic MCU/package definitions.\n';
    }
    return files;
}
function generateBaremetalOutput(assignments, peripherals, boardName) {
    const entries = [];
    const comments = [];
    [...assignments].sort((a, b) => a.pincm - b.pincm).forEach((assignment, index) => {
        const pinValue = pinNumericValue(assignment.pin_name, index + 1);
        entries.push(`  { "${assignment.pin_name}", ${pinValue}, ${baremetalMode(assignment.direction)} },`);
        const coreId = peripherals.find((p) => p.name === assignment.peripheral)?.core_id;
        if (coreId)
            comments.push(`  /* ${assignment.peripheral} owned by ${coreId} */`);
        const display = (assignment.custom_name ?? '').trim() || assignment.pin_name;
        comments.push(`  /* ${assignment.peripheral}.${assignment.signal} -> ${display} (${assignment.pin_name}) */`);
    });
    return {
        'pin_config.h': '#pragma once\n\ntypedef enum {\n  PIN_MODE_INPUT,\n  PIN_MODE_OUTPUT,\n  PIN_MODE_ANALOG,\n} pin_mode_t;\n\ntypedef struct {\n  const char *name;\n  unsigned int pin;\n  pin_mode_t mode;\n} pin_config_entry_t;\n\nvoid pin_config_apply(void);\n',
        'pin_config.c': `#include "pin_config.h"\n\nstatic const pin_config_entry_t board_pin_config[] = {\n${entries.join('\n') || '  { 0, 0, PIN_MODE_INPUT },'}\n};\n\nvoid pin_config_apply(void) {\n${comments.join('\n') || '  /* No assigned pins */'}\n\n  (void)board_pin_config;\n  /* Add MCU-specific register writes for ${boardName} here. */\n}\n`,
    };
}
function generateOverlay(assignments, peripherals, boardName = 'custom_board', targets = ['zephyr', 'arduino', 'platformio', 'baremetal'], externalDevices = [], targetOptions = {}) {
    const requestedTargets = normalizeTargets(targets);
    const soc = Object.values(targetOptions).map((options) => options?.soc).find(Boolean) ?? '';
    const { family, reason } = (0, zephyr_family_1.zephyrFamily)(boardName, soc, assignments, peripherals);
    const zephyr = reason
        // no files: an overlay in another family's words would only mislead
        ? { overlay: `/* ${dtsCommentText(reason)} */\n`, prjConf: `# ${reason}\n` }
        : zephyr_family_1.RENDERERS[family]
            ? generateFamilyOutput(family, assignments, peripherals, externalDevices, boardName)
            : generateZephyrOutput(assignments, peripherals, externalDevices, boardName);
    const { overlay, prjConf } = zephyr;
    const generatedTargets = {};
    const targetMeta = {};
    if (requestedTargets.includes('zephyr')) {
        generatedTargets.zephyr = reason ? {} : { [`${boardName}.overlay`]: overlay, 'prj.conf': prjConf };
        targetMeta.zephyr = reason
            ? { buildable: false, reason }
            : { buildable: true, ...(zephyr.notes?.length ? { warnings: zephyr.notes } : {}) };
    }
    if (requestedTargets.includes('arduino')) {
        const profile = targetProfile(boardName, 'arduino', targetOptions);
        generatedTargets.arduino = generateArduinoOutput(assignments, peripherals, externalDevices, boardName, profile);
        targetMeta.arduino = { buildable: Boolean(profile.fqbn), fqbn: profile.fqbn ?? '' };
    }
    if (requestedTargets.includes('platformio')) {
        const profile = targetProfile(boardName, 'platformio', targetOptions);
        generatedTargets.platformio = generatePlatformioOutput(assignments, peripherals, externalDevices, boardName, profile);
        targetMeta.platformio = {
            buildable: Boolean(profile.platform && profile.board),
            platform: profile.platform ?? '',
            board: profile.board ?? '',
            framework: profile.framework ?? 'arduino',
        };
    }
    if (requestedTargets.includes('baremetal')) {
        generatedTargets.baremetal = generateBaremetalOutput(assignments, peripherals, boardName);
        targetMeta.baremetal = { buildable: false, reason: 'MCU-specific startup/register glue is required' };
    }
    if (requestedTargets.includes('ti-sysconfig')) {
        generatedTargets['ti-sysconfig'] = {};
        targetMeta['ti-sysconfig'] = {
            buildable: false,
            reason: 'TI SysConfig export is available in the desktop app and the Python server, not in this backend yet',
        };
    }
    return {
        overlay,
        prj_conf: prjConf,
        targets: generatedTargets,
        target_meta: targetMeta,
    };
}
