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
exports.listParsedJobs = listParsedJobs;
exports.listParsedJobEntries = listParsedJobEntries;
exports.listSensorJobs = listSensorJobs;
exports.getSensorJob = getSensorJob;
exports.generateSensorRegisterHeader = generateSensorRegisterHeader;
exports.generateSensorRegisterDefines = generateSensorRegisterDefines;
exports.generateSensorDriverFromJob = generateSensorDriverFromJob;
exports.getParsedJob = getParsedJob;
exports.buildParsedJobResult = buildParsedJobResult;
exports.saveParsedJob = saveParsedJob;
exports.saveSensorJob = saveSensorJob;
const node_fs_1 = require("node:fs");
const path = __importStar(require("node:path"));
const driver_codegen_1 = require("./driver_codegen");
const SPDX = '/* SPDX-License-Identifier: Apache-2.0 */';
function parsedJobsPath(rootDir) {
    return path.join(rootDir, 'backend_ts', '.bridge_state', 'parsed_jobs.json');
}
function sensorJobsPath(rootDir) {
    return path.join(rootDir, 'backend_ts', '.bridge_state', 'sensor_jobs.json');
}
async function loadManifest(filePath) {
    try {
        const text = (await node_fs_1.promises.readFile(filePath, 'utf8')).replace(/^\uFEFF/, '');
        const parsed = JSON.parse(text);
        return parsed && typeof parsed === 'object' ? parsed : {};
    }
    catch (error) {
        if (error.code === 'ENOENT') {
            return {};
        }
        throw error;
    }
}
async function sensorJobHasArtifact(job) {
    const uploadPath = String(job.upload_path ?? '').trim();
    if (!uploadPath)
        return true;
    try {
        await node_fs_1.promises.access(uploadPath);
        return true;
    }
    catch {
        return false;
    }
}
async function listParsedJobs(rootDir) {
    const manifest = await loadManifest(parsedJobsPath(rootDir));
    return Object.values(manifest).map((job) => ({
        job_id: job.job_id,
        filename: job.filename,
        soc: job.result?.device?.soc ?? '',
        packages: (job.result?.packages ?? []).map((pkg) => String(pkg.name ?? '')),
        pin_count: Number(job.result?.pin_mux_count ?? 0),
    }));
}
async function listParsedJobEntries(rootDir) {
    const manifest = await loadManifest(parsedJobsPath(rootDir));
    return Object.values(manifest);
}
async function listSensorJobs(rootDir) {
    const manifest = await loadManifest(sensorJobsPath(rootDir));
    const liveJobs = [];
    for (const job of Object.values(manifest)) {
        if (await sensorJobHasArtifact(job)) {
            liveJobs.push(job);
        }
    }
    return liveJobs.map((job) => ({
        job_id: job.job_id,
        filename: job.filename,
        part_number: job.result?.summary?.part_number ?? '',
        vendor: job.result?.summary?.vendor_name ?? '',
        sensor_type: job.result?.summary?.sensor_type ?? '',
        register_count: Number(job.result?.register_map?.register_count ?? job.result?.register_map?.registers?.length ?? 0),
        i2c_addresses: (job.result?.address?.i2c_addresses ?? []).map((address) => String(address)),
        protocol: job.result?.address?.protocol ?? '',
        package: job.result?.package
            ? {
                name: job.result.package.name ?? '',
                package_type: job.result.package.package_type ?? '',
                pin_count: Number(job.result.package.pin_count ?? 0),
                width_mm: Number(job.result.package.width_mm ?? 0),
                height_mm: Number(job.result.package.height_mm ?? 0),
                pitch_mm: Number(job.result.package.pitch_mm ?? 0),
                source: job.result.package.source ?? '',
                pins: (job.result.package.pins ?? []).map((pin) => ({
                    number: Number(pin.number ?? 0),
                    name: String(pin.name ?? ''),
                    kind: String(pin.kind ?? ''),
                })),
            }
            : undefined,
    }));
}
async function getSensorJob(rootDir, jobId) {
    const manifest = await loadManifest(sensorJobsPath(rootDir));
    const job = manifest[jobId] ?? null;
    if (!job)
        return null;
    return await sensorJobHasArtifact(job) ? job : null;
}
function normalisePrefix(value) {
    const cleaned = value.trim().replace(/[\s-]+/g, '_').replace(/[^A-Za-z0-9_]/g, '_').replace(/_+/g, '_');
    return cleaned ? cleaned.toUpperCase() : 'SENSOR';
}
function formatHex(value) {
    return value.toString(16).toUpperCase().padStart(2, '0');
}
function generateSensorRegisterHeader(info, guardPrefix = '') {
    const partNumber = info.summary?.part_number || 'SENSOR';
    const prefix = normalisePrefix(guardPrefix || partNumber);
    const guard = `__${prefix}_REGS_H__`;
    const lines = [
        SPDX,
        '/**',
        ` * @file ${prefix.toLowerCase()}_regs.h`,
        ` * @brief Register map for ${partNumber}`,
    ];
    if (info.summary?.description) {
        lines.push(` *        ${info.summary.description}`);
    }
    lines.push(' *');
    lines.push(' * Auto-generated by Pyontrust Sensor Parser.');
    lines.push(` * Vendor: ${info.summary?.vendor_name ?? ''}`);
    lines.push(` * Type:   ${info.summary?.sensor_type ?? ''}`);
    lines.push(' */');
    lines.push('');
    lines.push(`#ifndef ${guard}`);
    lines.push(`#define ${guard}`);
    lines.push('');
    const i2cAddresses = info.address?.i2c_addresses ?? [];
    if (i2cAddresses.length > 0) {
        lines.push('/* -- I2C Addresses -------------------------------------- */');
        i2cAddresses.forEach((address, index) => {
            const suffix = i2cAddresses.length > 1 ? `_${index}` : '';
            const formatted = typeof address === 'string' ? address.replace(/^0x/i, '').toUpperCase().padStart(2, '0') : '00';
            lines.push(`#define ${prefix}_I2C_ADDR${suffix}  0x${formatted}u`);
        });
        if (info.address?.i2c_address_pin) {
            lines.push(`/* Address selected by ${info.address.i2c_address_pin} pin */`);
        }
        lines.push('');
    }
    const whoAmIValue = Number(info.summary?.who_am_i_value ?? -1);
    if (whoAmIValue >= 0) {
        lines.push('/* -- Device Identification ------------------------------ */');
        const whoAmIReg = Number(info.summary?.who_am_i_reg ?? -1);
        if (whoAmIReg >= 0) {
            lines.push(`#define ${prefix}_WHO_AM_I_REG   0x${formatHex(whoAmIReg)}u`);
        }
        lines.push(`#define ${prefix}_WHO_AM_I_VAL   0x${formatHex(whoAmIValue)}u`);
        lines.push('');
    }
    const registers = info.register_map?.registers ?? [];
    if (registers.length > 0) {
        lines.push('/* -- Register Addresses --------------------------------- */');
        const maxNameLength = Math.max(...registers.map((register) => `${prefix}_REG_${register.c_name}`.length));
        for (const register of registers) {
            const defineName = `${prefix}_REG_${register.c_name}`;
            const padding = ' '.repeat(maxNameLength - defineName.length + 2);
            let comment = `  /* ${register.access}`;
            const resetValue = register.reset_value ? String(register.reset_value).replace(/^0x/i, '').toUpperCase() : '';
            if (resetValue) {
                comment += `, reset=0x${resetValue}`;
            }
            if (register.description) {
                comment += ` - ${register.description.slice(0, 60)}`;
            }
            comment += ' */';
            lines.push(`#define ${defineName}${padding}0x${formatHex(register.address_int)}u${comment}`);
        }
        lines.push('');
    }
    const registersWithFields = registers.filter((register) => (register.fields ?? []).length > 0);
    if (registersWithFields.length > 0) {
        lines.push('/* -- Bit-Field Definitions ------------------------------ */');
        for (const register of registersWithFields) {
            lines.push('');
            lines.push(`/* ${register.c_name} (0x${formatHex(register.address_int)}) bit fields */`);
            for (const field of register.fields ?? []) {
                const width = field.bit_high - field.bit_low + 1;
                const mask = ((1 << width) - 1) << field.bit_low;
                const fieldName = `${prefix}_${register.c_name}_${field.name}`;
                lines.push(`#define ${fieldName}_SHIFT  ${field.bit_low}u`);
                lines.push(`#define ${fieldName}_MASK   0x${formatHex(mask)}u`);
                if (width === 1) {
                    lines.push(`#define ${fieldName}_BIT    (1u << ${field.bit_low})`);
                }
            }
        }
        lines.push('');
    }
    lines.push(`#endif /* ${guard} */`);
    return lines.join('\n');
}
function generateSensorRegisterDefines(info) {
    const lines = [];
    for (const register of info.register_map?.registers ?? []) {
        lines.push(`#define REG_${register.c_name}  0x${formatHex(register.address_int)}u`);
    }
    const whoAmIValue = Number(info.summary?.who_am_i_value ?? -1);
    if (whoAmIValue >= 0) {
        lines.push('');
        lines.push(`#define EXPECTED_WHO_AM_I  0x${formatHex(whoAmIValue)}u`);
    }
    return lines.join('\n');
}
function generateSensorDriverFromJob(info, overrides = {}) {
    const part = info.summary?.part_number || 'sensor';
    const vendor = info.summary?.vendor || 'vendor';
    const protocol = String(info.address?.protocol ?? '').toLowerCase();
    const bus = overrides.bus || (protocol.includes('i2c') ? 'i2c' : protocol.includes('spi') ? 'spi' : 'i2c');
    const spec = {
        name: overrides.name || part.toLowerCase().replace(/-/g, '_'),
        driver_type: 'sensor',
        compatible: overrides.compatible || `${vendor},${part.toLowerCase()}`,
        bus,
        description: info.summary?.description || `${part} ${info.summary?.sensor_type ?? 'sensor'} driver`,
        vendor,
        has_interrupt: Boolean(overrides.has_interrupt),
        num_channels: 1,
        registers: (info.register_map?.registers ?? []).map((register) => ({
            name: register.c_name,
            address: register.address_int,
            size: Number(register.size ?? 1),
            rw: register.access || 'rw',
        })),
        author: '',
        year: '',
    };
    return {
        ...(0, driver_codegen_1.generateDriver)(spec),
        register_header: generateSensorRegisterHeader(info),
        register_defines: generateSensorRegisterDefines(info),
    };
}
async function getParsedJob(rootDir, jobId) {
    const manifest = await loadManifest(parsedJobsPath(rootDir));
    return manifest[jobId] ?? null;
}
function buildParsedJobResult(info) {
    return {
        device: {
            soc: info.device.soc,
            vendor: info.device.vendor,
            flash_size_kb: info.device.flash_size_kb,
            sram_size_kb: info.device.sram_size_kb,
            clock_hz: info.device.clock_hz,
        },
        packages: info.packages.map((pkg) => ({
            name: pkg.name,
            pin_count: pkg.pin_count,
            pins: pkg.pins.map((pin) => ({
                number: pin.number,
                name: pin.name,
                port: pin.port,
                gpio_num: pin.gpio_num,
                kind: pin.kind,
            })),
        })),
        pin_mux_count: Object.keys(info.pin_mux).length,
        pin_mux_total_funcs: Object.values(info.pin_mux).reduce((count, entries) => count + entries.length, 0),
        pin_mux_sample: Object.fromEntries(Object.entries(info.pin_mux).slice(0, 5).map(([pinName, entries]) => [
            pinName,
            entries.map((entry) => ({
                function_id: entry.function_id,
                function_name: entry.function_name,
                peripheral: entry.peripheral,
                signal: entry.signal,
                direction: entry.direction,
            })),
        ])),
    };
}
async function saveParsedJob(rootDir, entry) {
    const filePath = parsedJobsPath(rootDir);
    const manifest = await loadManifest(filePath);
    manifest[entry.job_id] = entry;
    await node_fs_1.promises.mkdir(path.dirname(filePath), { recursive: true });
    await node_fs_1.promises.writeFile(filePath, `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');
}
async function saveSensorJob(rootDir, entry) {
    const filePath = sensorJobsPath(rootDir);
    const manifest = await loadManifest(filePath);
    manifest[entry.job_id] = entry;
    await node_fs_1.promises.mkdir(path.dirname(filePath), { recursive: true });
    await node_fs_1.promises.writeFile(filePath, `${JSON.stringify(manifest, null, 2)}\n`, 'utf8');
}
