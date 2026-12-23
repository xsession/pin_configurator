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
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.createApp = createApp;
const cors_1 = __importDefault(require("cors"));
const express_1 = __importDefault(require("express"));
const multer_1 = __importDefault(require("multer"));
const node_fs_1 = require("node:fs");
const path = __importStar(require("node:path"));
const board_registry_1 = require("./board_registry");
const clock_registry_1 = require("./clock_registry");
const datasheet_downloader_1 = require("./datasheet_downloader");
const driver_codegen_1 = require("./driver_codegen");
const dts_generator_1 = require("./dts_generator");
const import_parser_1 = require("./import_parser");
const job_registry_1 = require("./job_registry");
const lookup_registry_1 = require("./lookup_registry");
const module_registry_1 = require("./module_registry");
const package_codegen_1 = require("./package_codegen");
const pdf_generic_parser_1 = require("./pdf_generic_parser");
const pdf_sensor_parser_1 = require("./pdf_sensor_parser");
const pdf_stm32_parser_1 = require("./pdf_stm32_parser");
const pdf_ti_parser_1 = require("./pdf_ti_parser");
const peripheral_registry_1 = require("./peripheral_registry");
const python_jobs_1 = require("./python_jobs");
const runtime_paths_1 = require("./runtime_paths");
const PROJECT_FILE_VERSION = 1;
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;
function pinConfiguratorRoot() {
    return path.resolve(__dirname, '..', '..');
}
function uploadsDir(rootDir) {
    return (0, runtime_paths_1.uploadArtifactDir)(rootDir, 'incoming');
}
function boardsDir(rootDir) {
    return path.join(rootDir, 'boards');
}
function boardEditorDir(rootDir) {
    return path.join(boardsDir(rootDir), 'editor_json');
}
function legacyWebDir(rootDir) {
    return path.join(rootDir, 'web');
}
function configuredCorsOrigins() {
    return new Set(String(process.env.PIN_CONFIGURATOR_CORS_ORIGINS ?? '')
        .split(',')
        .map((origin) => origin.trim())
        .filter(Boolean));
}
function isLoopbackCorsOrigin(origin) {
    try {
        const parsed = new URL(origin);
        const host = parsed.hostname.toLowerCase();
        return (['http:', 'https:'].includes(parsed.protocol)
            && (host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]'));
    }
    catch {
        return false;
    }
}
function corsOptions() {
    const explicitOrigins = configuredCorsOrigins();
    const allowAny = explicitOrigins.has('*');
    return {
        origin(origin, callback) {
            if (!origin || allowAny || explicitOrigins.has(origin) || isLoopbackCorsOrigin(origin)) {
                callback(null, true);
                return;
            }
            callback(new Error(`CORS origin not allowed: ${origin}`), false);
        },
    };
}
function sanitizeBoardDraftName(value) {
    const trimmed = value.trim();
    if (!trimmed) {
        throw new HttpError(400, 'Missing board draft name');
    }
    const normalized = trimmed
        .replace(/\.json$/i, '')
        .replace(/[^a-zA-Z0-9._-]+/g, '_')
        .replace(/^\.+/, '')
        .replace(/_+/g, '_');
    if (!normalized) {
        throw new HttpError(400, 'Board draft name is invalid');
    }
    return `${normalized}.json`;
}
async function extractMcuPdfSnapshot(rootDir, uploadPath, filename) {
    const snapshot = await (0, python_jobs_1.callPythonJob)(rootDir, {
        operation: 'extract-mcu-pdf-snapshot',
        uploadPath,
        filename,
    });
    if (snapshot.status !== 200 || !snapshot.json || typeof snapshot.json !== 'object') {
        return null;
    }
    return snapshot.json;
}
async function extractSensorPdfSnapshot(rootDir, uploadPath, filename) {
    const snapshot = await (0, python_jobs_1.callPythonJob)(rootDir, {
        operation: 'extract-sensor-pdf-snapshot',
        uploadPath,
        filename,
    });
    if (snapshot.status !== 200 || !snapshot.json || typeof snapshot.json !== 'object') {
        return null;
    }
    return snapshot.json;
}
async function reparseSensorJob(rootDir, jobId) {
    const job = await (0, job_registry_1.getSensorJob)(rootDir, jobId);
    if (!job) {
        throw new HttpError(404, 'Job not found');
    }
    if (!job.upload_path) {
        throw new HttpError(400, 'Job has no stored upload path');
    }
    const snapshot = await extractSensorPdfSnapshot(rootDir, job.upload_path, job.filename);
    if (!snapshot) {
        throw new HttpError(500, 'Could not extract sensor PDF snapshot');
    }
    const parsed = (0, pdf_sensor_parser_1.parseSensorSnapshot)(snapshot);
    if (!parsed) {
        throw new HttpError(400, 'Could not parse sensor metadata from stored PDF');
    }
    await (0, job_registry_1.saveSensorJob)(rootDir, {
        ...job,
        result: parsed,
    });
    return {
        job_id: job.job_id,
        filename: job.filename,
        result: parsed,
    };
}
function ensureProjectExtension(filePath) {
    return filePath.toLowerCase().endsWith('.zpinproj') ? filePath : `${filePath}.zpinproj`;
}
async function ensureDirectory(dirPath) {
    await node_fs_1.promises.mkdir(dirPath, { recursive: true });
}
async function saveProjectFile(body) {
    const rawFilePath = String(body.file_path ?? '').trim();
    if (!rawFilePath) {
        throw new HttpError(400, 'Missing file_path');
    }
    const filePath = ensureProjectExtension(rawFilePath);
    await ensureDirectory(path.dirname(filePath));
    const { file_path: _path, expect, ...document } = body;
    const now = await projectStamp(filePath);
    if (expect !== undefined && now !== String(expect))
        throw new HttpError(409, 'The file was changed by another program.');
    const temporary = `${filePath}.new`;
    await node_fs_1.promises.writeFile(temporary, JSON.stringify({ ...document, version: PROJECT_FILE_VERSION }, null, 2), 'utf8');
    await node_fs_1.promises.rename(temporary, filePath);
    return { saved: true, file_path: filePath, stamp: await projectStamp(filePath) };
}
function kicadFile(name) {
    if (!/\.kicad_sch$/i.test(String(name)) || !path.isAbsolute(String(name)))
        throw new HttpError(400, `${name}: only KiCad schematics (.kicad_sch) with their whole path`);
    return String(name);
}
/** KiCad 7 and later put a lock beside a file they have open. */
async function kicadOpen(file) {
    return (await projectStamp(path.join(path.dirname(file), `~${path.basename(file)}.lck`))) !== '';
}
/** Tells one state of a project file from the next; '' when there is none. */
async function projectStamp(filePath) {
    try {
        const { mtimeNs, size } = await node_fs_1.promises.stat(filePath, { bigint: true });
        return `${mtimeNs}-${size}`;
    }
    catch {
        return '';
    }
}
async function loadProjectFile(body) {
    const filePath = String(body.file_path ?? '').trim();
    if (!filePath) {
        throw new HttpError(400, 'Missing file_path');
    }
    try {
        const stamp = await projectStamp(filePath);
        const text = await node_fs_1.promises.readFile(filePath, 'utf8');
        return { ...JSON.parse(text), stamp };
    }
    catch (error) {
        if (error.code === 'ENOENT') {
            throw new HttpError(404, `File not found: ${filePath}`);
        }
        throw new HttpError(400, `Invalid project file: ${String(error)}`);
    }
}
async function saveGeneratedFiles(body) {
    const projectPath = String(body.project_path ?? '');
    const overlay = String(body.overlay ?? '');
    const prjConf = String(body.prj_conf ?? '');
    const board = String(body.board ?? 'custom_board');
    let stats;
    try {
        stats = await node_fs_1.promises.stat(projectPath);
    }
    catch {
        throw new HttpError(400, `Directory does not exist: ${projectPath}`);
    }
    if (!stats.isDirectory()) {
        throw new HttpError(400, `Directory does not exist: ${projectPath}`);
    }
    const overlayPath = path.join(projectPath, `${board}.overlay`);
    const confPath = path.join(projectPath, 'prj.conf');
    await node_fs_1.promises.writeFile(overlayPath, overlay, 'utf8');
    let existing = '';
    try {
        existing = await node_fs_1.promises.readFile(confPath, 'utf8');
    }
    catch {
        existing = '';
    }
    const nextLines = prjConf.split('\n').map((line) => line.trim()).filter((line) => line && !line.startsWith('#'));
    for (const line of nextLines) {
        const key = line.split('=')[0];
        if (!existing.includes(key)) {
            existing += `${existing.endsWith('\n') || existing.length === 0 ? '' : '\n'}${line}`;
        }
    }
    await node_fs_1.promises.writeFile(confPath, `${existing.trim()}\n`, 'utf8');
    return {
        saved: true,
        overlay_path: overlayPath,
        conf_path: confPath,
    };
}
async function scanProject(body) {
    const projectPath = String(body.project_path ?? '');
    let stats;
    try {
        stats = await node_fs_1.promises.stat(projectPath);
    }
    catch {
        throw new HttpError(400, `Directory does not exist: ${projectPath}`);
    }
    if (!stats.isDirectory()) {
        throw new HttpError(400, `Directory does not exist: ${projectPath}`);
    }
    const found = [];
    const candidates = [projectPath, path.join(projectPath, 'boards')];
    for (const dirPath of candidates) {
        try {
            const entries = await node_fs_1.promises.readdir(dirPath, { withFileTypes: true });
            for (const entry of entries.sort((left, right) => left.name.localeCompare(right.name))) {
                if (!entry.isFile()) {
                    continue;
                }
                const ext = path.extname(entry.name);
                if (ext !== '.overlay' && ext !== '.conf') {
                    continue;
                }
                const fullPath = path.join(dirPath, entry.name);
                const content = await node_fs_1.promises.readFile(fullPath, 'utf8');
                const stat = await node_fs_1.promises.stat(fullPath);
                found.push({
                    path: fullPath,
                    relative: path.relative(projectPath, fullPath),
                    name: entry.name,
                    type: ext.slice(1),
                    size: stat.size,
                    content,
                });
            }
        }
        catch {
            // ignore missing boards/ directory
        }
    }
    const prjConfPath = path.join(projectPath, 'prj.conf');
    if (!found.some((entry) => entry.name === 'prj.conf')) {
        try {
            const content = await node_fs_1.promises.readFile(prjConfPath, 'utf8');
            const stat = await node_fs_1.promises.stat(prjConfPath);
            found.push({
                path: prjConfPath,
                relative: 'prj.conf',
                name: 'prj.conf',
                type: 'conf',
                size: stat.size,
                content,
            });
        }
        catch {
            // ignore missing file
        }
    }
    return { files: found };
}
async function listGeneratedPackages(rootDir) {
    const dirEntries = await node_fs_1.promises.readdir(boardsDir(rootDir), { withFileTypes: true });
    const files = [];
    for (const entry of dirEntries.sort((left, right) => left.name.localeCompare(right.name))) {
        if (!entry.isFile() || !entry.name.endsWith('.py') || entry.name.startsWith('_')) {
            continue;
        }
        const fullPath = path.join(boardsDir(rootDir), entry.name);
        const stat = await node_fs_1.promises.stat(fullPath);
        files.push({
            filename: entry.name,
            module: path.parse(entry.name).name,
            size: stat.size,
        });
    }
    return files;
}
async function listBoardEditorDrafts(rootDir) {
    await ensureDirectory(boardEditorDir(rootDir));
    const dirEntries = await node_fs_1.promises.readdir(boardEditorDir(rootDir), { withFileTypes: true });
    const drafts = [];
    for (const entry of dirEntries) {
        if (!entry.isFile() || !entry.name.toLowerCase().endsWith('.json')) {
            continue;
        }
        const fullPath = path.join(boardEditorDir(rootDir), entry.name);
        const stat = await node_fs_1.promises.stat(fullPath);
        drafts.push({
            filename: entry.name,
            size: stat.size,
            updated_at: stat.mtimeMs,
        });
    }
    drafts.sort((left, right) => right.updated_at - left.updated_at || left.filename.localeCompare(right.filename));
    return drafts;
}
async function saveBoardEditorDraft(rootDir, body) {
    const board = body.board;
    if (!board || typeof board !== 'object' || Array.isArray(board)) {
        throw new HttpError(400, 'Missing board object');
    }
    const candidate = board;
    const boardName = String(body.filename ?? candidate.board ?? candidate.id ?? candidate.soc ?? '').trim();
    const filename = sanitizeBoardDraftName(boardName);
    await ensureDirectory(boardEditorDir(rootDir));
    const fullPath = path.join(boardEditorDir(rootDir), filename);
    await node_fs_1.promises.writeFile(fullPath, `${JSON.stringify(board, null, 2)}\n`, 'utf8');
    return {
        saved: true,
        filename,
        path: fullPath,
    };
}
async function loadBoardEditorDraft(rootDir, filenameValue) {
    const filename = sanitizeBoardDraftName(filenameValue);
    const fullPath = path.join(boardEditorDir(rootDir), filename);
    try {
        const text = await node_fs_1.promises.readFile(fullPath, 'utf8');
        return {
            filename,
            board: JSON.parse(text),
        };
    }
    catch (error) {
        if (error.code === 'ENOENT') {
            throw new HttpError(404, `Board draft '${filename}' not found`);
        }
        throw new HttpError(400, `Invalid board draft '${filename}': ${String(error)}`);
    }
}
async function deleteBoardEditorDraft(rootDir, filenameValue) {
    const filename = sanitizeBoardDraftName(filenameValue);
    const fullPath = path.join(boardEditorDir(rootDir), filename);
    try {
        await node_fs_1.promises.unlink(fullPath);
        return { deleted: true, filename };
    }
    catch (error) {
        if (error.code === 'ENOENT') {
            throw new HttpError(404, `Board draft '${filename}' not found`);
        }
        throw new HttpError(500, `Failed to delete board draft '${filename}'`);
    }
}
async function resolveBoardByName(rootDir, boardName) {
    const boards = await (0, board_registry_1.listBoards)(rootDir);
    // A registry id wins over a board name that several boards may share.
    const summary = boards.find((board) => board.id === boardName) ?? boards.find((board) => board.board === boardName);
    if (!summary) {
        return null;
    }
    return await (0, board_registry_1.getBoard)(rootDir, summary.id);
}
function enrichImportedPins(imported, board) {
    if (!board || typeof board !== 'object') {
        return imported;
    }
    const boardPins = board.pins ?? [];
    for (const pin of imported.pins) {
        if (pin.pin_name) {
            continue;
        }
        for (const candidate of boardPins) {
            const match = (candidate.alt_functions ?? []).find((af) => {
                const samePincm = Number(af.pincm ?? -1) === pin.pincm;
                const sameFunction = pin.function_id >= 0 ? Number(af.function_id ?? -1) === pin.function_id : true;
                const samePeripheral = String(af.peripheral ?? '').toLowerCase() === pin.peripheral.toLowerCase();
                const sameSignal = String(af.signal ?? '').toLowerCase() === pin.signal.toLowerCase();
                return samePincm && (sameFunction || (samePeripheral && sameSignal));
            });
            if (match) {
                pin.pin_name = candidate.name;
                break;
            }
        }
    }
    return imported;
}
/** A width or height out of a request: 0 when there is none. */
function pixels(value) {
    const number = Math.trunc(Number(value ?? 0));
    return number >= 8 && number <= 4096 ? number : 0;
}
function textMap(value) {
    return value && typeof value === 'object' && !Array.isArray(value) ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, String(v)])) : {};
}
function parseExternalDevices(value) {
    if (!Array.isArray(value)) {
        return [];
    }
    const devices = [];
    for (const entry of value) {
        if (!entry || typeof entry !== 'object') {
            continue;
        }
        const device = entry;
        const id = String(device.id ?? '').trim();
        if (!id) {
            continue;
        }
        devices.push({
            id,
            display: String(device.display ?? id),
            category: String(device.category ?? 'device'),
            bus: String(device.bus ?? ''),
            compatible: String(device.compatible ?? ''),
            address: String(device.address ?? ''),
            required_signals: Array.isArray(device.required_signals) ? device.required_signals.map((signal) => String(signal)) : [],
            frameworks: Array.isArray(device.frameworks) ? device.frameworks.map((framework) => String(framework)) : [],
            notes: String(device.notes ?? ''),
        });
    }
    return devices;
}
class HttpError extends Error {
    statusCode;
    constructor(statusCode, message) {
        super(message);
        this.statusCode = statusCode;
    }
}
function parseGenerateBody(body) {
    const boardName = String(body.board ?? 'custom_board');
    const assignmentsValue = body.assignments;
    const peripheralsValue = body.peripherals;
    if (body.targets !== undefined && !Array.isArray(body.targets)) {
        throw new HttpError(400, 'targets must be an array');
    }
    const targetsValue = Array.isArray(body.targets) ? body.targets : ['zephyr', 'arduino', 'platformio', 'baremetal'];
    const targets = targetsValue.map((target) => String(target).trim().toLowerCase()).filter(Boolean);
    const supportedTargets = new Set(['zephyr', 'arduino', 'platformio', 'baremetal', 'ti-sysconfig']);
    const unknownTarget = targets.find((target) => !supportedTargets.has(target));
    if (unknownTarget) {
        throw new HttpError(400, `Unsupported output target '${unknownTarget}'`);
    }
    if (!targets.length) {
        throw new HttpError(400, 'At least one output target is required');
    }
    const externalDevicesValue = body.external_devices;
    const targetOptionsValue = body.target_options;
    if (!Array.isArray(assignmentsValue)) {
        throw new HttpError(400, 'Missing assignments array');
    }
    if (!Array.isArray(peripheralsValue)) {
        throw new HttpError(400, 'Missing peripherals array');
    }
    const assignments = assignmentsValue.map((value) => {
        if (!value || typeof value !== 'object') {
            throw new HttpError(400, 'Invalid assignment entry');
        }
        const assignment = value;
        return {
            pin_name: String(assignment.pin_name ?? ''),
            pincm: Number(assignment.pincm ?? 0),
            function_id: Number(assignment.function_id ?? 0),
            af_name: String(assignment.af_name ?? ''),
            peripheral: String(assignment.peripheral ?? ''),
            signal: String(assignment.signal ?? ''),
            direction: String(assignment.direction ?? 'io'),
            zephyr_pinmux: String(assignment.zephyr_pinmux ?? ''),
            custom_name: String(assignment.custom_name ?? ''),
            bias_pull_up: Boolean(assignment.bias_pull_up),
            bias_pull_down: Boolean(assignment.bias_pull_down),
            drive_open_drain: Boolean(assignment.drive_open_drain),
            input_enable: Boolean(assignment.input_enable),
        };
    });
    const peripherals = peripheralsValue.map((value) => {
        if (!value || typeof value !== 'object') {
            throw new HttpError(400, 'Invalid peripheral entry');
        }
        const peripheral = value;
        return {
            name: String(peripheral.name ?? ''),
            dts_node: String(peripheral.dts_node ?? ''),
            compatible: String(peripheral.compatible ?? ''),
            enabled: Boolean(peripheral.enabled),
            core_id: String(peripheral.core_id ?? ''),
        };
    });
    const targetOptions = {};
    if (targetOptionsValue !== undefined && targetOptionsValue !== null) {
        if (typeof targetOptionsValue !== 'object' || Array.isArray(targetOptionsValue)) {
            throw new HttpError(400, 'target_options must be an object keyed by target name');
        }
        for (const [target, rawOptions] of Object.entries(targetOptionsValue)) {
            if (!rawOptions || typeof rawOptions !== 'object' || Array.isArray(rawOptions)) {
                throw new HttpError(400, `target_options.${target} must be an object`);
            }
            targetOptions[target.toLowerCase()] = Object.fromEntries(Object.entries(rawOptions)
                .filter(([, value]) => value !== undefined && value !== null && String(value).trim())
                .map(([key, value]) => [key, String(value).trim()]));
        }
    }
    const externalDevices = Array.isArray(externalDevicesValue)
        ? externalDevicesValue.flatMap((value) => {
            if (!value || typeof value !== 'object') {
                return [];
            }
            const device = value;
            const id = String(device.id ?? '').trim();
            const display = String(device.display ?? id).trim();
            if (!id || !display) {
                return [];
            }
            return [{
                    id,
                    display,
                    category: String(device.category ?? 'device'),
                    bus: String(device.bus ?? ''),
                    compatible: String(device.compatible ?? ''),
                    address: String(device.address ?? ''),
                    required_signals: Array.isArray(device.required_signals) ? device.required_signals.map((signal) => String(signal)) : [],
                    frameworks: Array.isArray(device.frameworks) ? device.frameworks.map((framework) => String(framework)) : [],
                    notes: String(device.notes ?? ''),
                    wires: textMap(device.wires),
                    gpio_properties: textMap(device.gpio_properties),
                    width: pixels(device.width),
                    height: pixels(device.height),
                }];
        })
        : [];
    if (body.soc)
        targetOptions.zephyr = { soc: String(body.soc), ...targetOptions.zephyr };
    return {
        boardName,
        assignments,
        peripherals,
        externalDevices,
        targets: [...new Set(targets)],
        targetOptions,
    };
}
/** The PDF's tables, read once for all the native parsers tried on it (reading takes most of the time). */
function mcuPdfSnapshotOnce(rootDir, uploadPath, filename) {
    let snapshot;
    return () => (snapshot ??= extractMcuPdfSnapshot(rootDir, uploadPath, filename));
}
function createApp(rootDir = pinConfiguratorRoot()) {
    const app = (0, express_1.default)();
    const upload = (0, multer_1.default)({ dest: uploadsDir(rootDir), limits: { fileSize: MAX_UPLOAD_BYTES } });
    const webDir = legacyWebDir(rootDir);
    void ensureDirectory(uploadsDir(rootDir));
    app.use((0, cors_1.default)(corsOptions()));
    app.use(express_1.default.json({ limit: '100mb' }));
    app.use(express_1.default.urlencoded({ extended: true, limit: '100mb' }));
    app.get('/api/boards', asyncHandler(async (_req, res) => {
        res.json(await (0, board_registry_1.listBoards)(rootDir));
    }));
    app.get('/api/board/:name', asyncHandler(async (req, res) => {
        const boardName = Array.isArray(req.params.name) ? req.params.name[0] : req.params.name;
        const board = await (0, board_registry_1.getBoard)(rootDir, boardName);
        if (board === null) {
            throw new HttpError(404, `Board '${boardName}' not found`);
        }
        res.json(board);
    }));
    app.get('/api/modules', asyncHandler(async (_req, res) => {
        res.json(await (0, module_registry_1.listModules)(rootDir));
    }));
    app.post('/api/generate-module-config', asyncHandler(async (req, res) => {
        const body = req.body;
        let modulesMap = {};
        if (typeof body.module === 'string' && body.values && typeof body.values === 'object') {
            modulesMap = { [body.module]: body.values };
        }
        else if (body.modules && typeof body.modules === 'object') {
            modulesMap = body.modules;
        }
        if (Object.keys(modulesMap).length === 0) {
            throw new HttpError(400, 'No module configuration provided');
        }
        res.json(await (0, module_registry_1.generateModuleConfig)(rootDir, modulesMap));
    }));
    app.get('/api/clock-trees', asyncHandler(async (_req, res) => {
        res.json(await (0, clock_registry_1.listClockTrees)(rootDir));
    }));
    app.get('/api/clock-tree/:treeId', asyncHandler(async (req, res) => {
        const treeId = Array.isArray(req.params.treeId) ? req.params.treeId[0] : req.params.treeId;
        const tree = await (0, clock_registry_1.getClockTree)(rootDir, treeId);
        if (tree === null) {
            throw new HttpError(404, `Clock tree '${treeId}' not found`);
        }
        res.json(tree);
    }));
    app.post('/api/clock-frequencies', asyncHandler(async (req, res) => {
        const body = req.body;
        const treeId = String(body.tree ?? '');
        if (!treeId) {
            throw new HttpError(400, "Missing 'tree' field");
        }
        const tree = await (0, clock_registry_1.getTypedClockTree)(rootDir, treeId);
        if (tree === null) {
            throw new HttpError(404, `Clock tree '${treeId}' not found`);
        }
        const values = body.values && typeof body.values === 'object' ? body.values : {};
        const analysis = (0, clock_registry_1.analyzeClockTree)(tree, values);
        res.json({ frequencies: analysis.frequencies, warnings: analysis.warnings });
    }));
    app.post('/api/generate-clock-config', asyncHandler(async (req, res) => {
        const body = req.body;
        const treeId = String(body.tree ?? '');
        if (!treeId) {
            throw new HttpError(400, "Missing 'tree' field");
        }
        const tree = await (0, clock_registry_1.getTypedClockTree)(rootDir, treeId);
        if (tree === null) {
            throw new HttpError(404, `Clock tree '${treeId}' not found`);
        }
        const values = body.values && typeof body.values === 'object' ? body.values : {};
        res.json((0, clock_registry_1.generateClockConfig)(tree, values));
    }));
    app.get('/api/peripheral-templates', asyncHandler(async (_req, res) => {
        res.json(await (0, peripheral_registry_1.listPeripheralTemplates)(rootDir));
    }));
    app.get('/api/peripheral-instances/:boardName', asyncHandler(async (req, res) => {
        const boardName = Array.isArray(req.params.boardName) ? req.params.boardName[0] : req.params.boardName;
        try {
            res.json(await (0, peripheral_registry_1.buildPeripheralInstances)(rootDir, boardName));
        }
        catch (error) {
            throw new HttpError(404, error instanceof Error ? error.message : `Board '${boardName}' not found`);
        }
    }));
    app.post('/api/generate-peripheral-config', asyncHandler(async (req, res) => {
        const body = req.body;
        const boardName = String(body.board ?? '');
        const instances = body.instances;
        if (!boardName) {
            throw new HttpError(400, "Missing 'board' field");
        }
        if (!instances || typeof instances !== 'object' || Object.keys(instances).length === 0) {
            throw new HttpError(400, 'No peripheral instances provided');
        }
        try {
            res.json(await (0, peripheral_registry_1.generatePeripheralConfig)(rootDir, boardName, instances));
        }
        catch (error) {
            throw new HttpError(404, error instanceof Error ? error.message : `Board '${boardName}' not found`);
        }
    }));
    app.post('/api/identify-mcu', asyncHandler(async (req, res) => {
        const body = req.body;
        const partNumber = String(body.part_number ?? '').trim();
        if (!partNumber) {
            throw new HttpError(400, 'No part_number provided');
        }
        res.json(await (0, lookup_registry_1.identifyMcu)(rootDir, partNumber));
    }));
    app.get('/api/driver-templates', asyncHandler(async (_req, res) => {
        res.json((0, lookup_registry_1.listDriverTemplates)());
    }));
    app.post('/api/generate-driver', asyncHandler(async (req, res) => {
        const body = req.body;
        if (!body || Object.keys(body).length === 0) {
            throw new HttpError(400, 'JSON body required');
        }
        const spec = (0, driver_codegen_1.specFromJson)(body);
        res.json((0, driver_codegen_1.generateDriver)(spec));
    }));
    app.post('/api/identify-sensor', asyncHandler(async (req, res) => {
        const body = req.body;
        const partNumber = String(body.part_number ?? '').trim();
        if (!partNumber) {
            throw new HttpError(400, 'No part_number provided');
        }
        res.json((0, lookup_registry_1.identifySensor)(partNumber));
    }));
    app.post('/api/parse-pdf', upload.any(), asyncHandler(async (req, res) => {
        const files = (req.files ?? []);
        const pdfFile = files.find((file) => file.fieldname === 'pdf');
        if (!pdfFile) {
            throw new HttpError(400, "No 'pdf' file in request");
        }
        const snapshot = mcuPdfSnapshotOnce(rootDir, pdfFile.path, pdfFile.originalname);
        const nativeResult = await (0, pdf_ti_parser_1.tryParseTiPdfNative)(rootDir, pdfFile.path, pdfFile.originalname, async () => await snapshot());
        if (nativeResult) {
            for (const file of files) {
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            }
            res.json(nativeResult);
            return;
        }
        const nativeStm32Result = await (0, pdf_stm32_parser_1.tryParseStm32PdfNative)(rootDir, pdfFile.path, pdfFile.originalname, async () => await snapshot());
        if (nativeStm32Result) {
            for (const file of files) {
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            }
            res.json(nativeStm32Result);
            return;
        }
        const nativeGenericResult = await (0, pdf_generic_parser_1.tryParseGenericPdfNative)(rootDir, pdfFile.path, pdfFile.originalname, snapshot);
        if (nativeGenericResult) {
            for (const file of files) {
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            }
            res.json(nativeGenericResult);
            return;
        }
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'parse-pdf',
            uploadPath: pdfFile.path,
            filename: pdfFile.originalname,
        });
        for (const file of files) {
            void node_fs_1.promises.unlink(file.path).catch(() => undefined);
        }
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fetch-datasheet', asyncHandler(async (req, res) => {
        const body = req.body;
        const partNumber = String(body.part_number ?? '').trim();
        if (!partNumber) {
            throw new HttpError(400, 'No part_number provided');
        }
        let downloaded;
        try {
            downloaded = await (0, datasheet_downloader_1.downloadMcuDatasheet)(rootDir, partNumber, (0, runtime_paths_1.uploadArtifactDir)(rootDir, 'downloads'), String(body.url ?? '').trim() || undefined);
        }
        catch (error) {
            const message = error instanceof Error ? error.message : String(error);
            const isUnknownPart = message.startsWith('Unknown MCU part number:');
            const isDownloadFailure = message.startsWith('Could not download datasheet for');
            throw new HttpError(isUnknownPart || isDownloadFailure ? 404 : 500, message);
        }
        const snapshot = mcuPdfSnapshotOnce(rootDir, downloaded.filePath, downloaded.filename);
        const nativeResult = await (0, pdf_ti_parser_1.tryParseTiPdfNative)(rootDir, downloaded.filePath, downloaded.filename, async () => await snapshot());
        if (nativeResult) {
            res.json({
                ...nativeResult,
                message: downloaded.message,
                part_number: partNumber,
            });
            return;
        }
        const nativeStm32Result = await (0, pdf_stm32_parser_1.tryParseStm32PdfNative)(rootDir, downloaded.filePath, downloaded.filename, async () => await snapshot());
        if (nativeStm32Result) {
            res.json({
                ...nativeStm32Result,
                message: downloaded.message,
                part_number: partNumber,
            });
            return;
        }
        const nativeGenericResult = await (0, pdf_generic_parser_1.tryParseGenericPdfNative)(rootDir, downloaded.filePath, downloaded.filename, snapshot);
        if (nativeGenericResult) {
            res.json({
                ...nativeGenericResult,
                message: downloaded.message,
                part_number: partNumber,
            });
            return;
        }
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fetch-datasheet-parse',
            partNumber,
            uploadPath: downloaded.filePath,
            filename: downloaded.filename,
            message: downloaded.message,
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/generate-package', asyncHandler(async (req, res) => {
        const body = req.body;
        const jobId = String(body.job_id ?? '').trim();
        const job = await (0, job_registry_1.getParsedJob)(rootDir, jobId);
        if (!job || !job.full_result) {
            throw new HttpError(404, `Job '${jobId}' not found. Parse a PDF first.`);
        }
        const packages = Array.isArray(body.packages) ? body.packages.map((value) => String(value)) : undefined;
        const externalDevices = parseExternalDevices(body.external_devices);
        try {
            const files = await (0, package_codegen_1.generateBoardFiles)(rootDir, job.full_result, {
                packages,
                boardName: typeof body.board_name === 'string' ? body.board_name : undefined,
                dtsSocInclude: typeof body.dts_soc_include === 'string' ? body.dts_soc_include : undefined,
                dtsPinctrlInclude: typeof body.dts_pinctrl_include === 'string' ? body.dts_pinctrl_include : undefined,
                pinctrlHeader: typeof body.pinctrl_header === 'string' ? body.pinctrl_header : undefined,
                externalDevices,
                register: body.register === undefined ? true : Boolean(body.register),
            });
            (0, board_registry_1.invalidateBoardRegistryCache)();
            res.json({ success: true, files });
        }
        catch (error) {
            throw new HttpError(400, error instanceof Error ? error.message : String(error));
        }
    }));
    app.post('/api/parse-sensor-pdf', upload.any(), asyncHandler(async (req, res) => {
        const files = (req.files ?? []);
        const pdfFile = files.find((file) => file.fieldname === 'pdf');
        if (!pdfFile) {
            throw new HttpError(400, "No 'pdf' file in request");
        }
        const nativeResult = await (0, pdf_sensor_parser_1.tryParseSensorPdfNative)(rootDir, pdfFile.path, pdfFile.originalname, async (uploadPath, filename) => await extractSensorPdfSnapshot(rootDir, uploadPath, filename));
        if (nativeResult) {
            for (const file of files) {
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            }
            res.json(nativeResult);
            return;
        }
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'parse-sensor-pdf',
            uploadPath: pdfFile.path,
            filename: pdfFile.originalname,
        });
        for (const file of files) {
            void node_fs_1.promises.unlink(file.path).catch(() => undefined);
        }
        res.status(response.status).json(response.json);
    }));
    app.get('/api/parse-jobs', asyncHandler(async (_req, res) => {
        res.json(await (0, job_registry_1.listParsedJobs)(rootDir));
    }));
    app.get('/api/sensor-jobs', asyncHandler(async (_req, res) => {
        res.json(await (0, job_registry_1.listSensorJobs)(rootDir));
    }));
    app.get('/api/sensor-job/:jobId', asyncHandler(async (req, res) => {
        const jobId = Array.isArray(req.params.jobId) ? req.params.jobId[0] : req.params.jobId;
        const job = await (0, job_registry_1.getSensorJob)(rootDir, jobId);
        if (!job || !job.result) {
            throw new HttpError(404, 'Job not found');
        }
        res.json({
            job_id: job.job_id,
            filename: job.filename,
            result: job.result,
        });
    }));
    app.post('/api/sensor-jobs/reparse', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const requestedJobIds = Array.isArray(body.job_ids)
            ? body.job_ids.map((value) => String(value)).filter(Boolean)
            : [];
        const jobIds = requestedJobIds.length
            ? requestedJobIds
            : (await (0, job_registry_1.listSensorJobs)(rootDir)).map((job) => job.job_id);
        const results = [];
        for (const jobId of jobIds) {
            try {
                results.push(await reparseSensorJob(rootDir, jobId));
            }
            catch (error) {
                results.push({
                    job_id: jobId,
                    filename: '',
                    error: error instanceof Error ? error.message : String(error),
                });
            }
        }
        res.json({
            updated: results.filter((entry) => !entry.error).length,
            failed: results.filter((entry) => entry.error).length,
            jobs: results,
        });
    }));
    app.get('/api/sensor-job/:jobId/header', asyncHandler(async (req, res) => {
        const jobId = Array.isArray(req.params.jobId) ? req.params.jobId[0] : req.params.jobId;
        const job = await (0, job_registry_1.getSensorJob)(rootDir, jobId);
        if (!job || !job.result) {
            throw new HttpError(404, 'Job not found');
        }
        const prefix = String(req.query.prefix ?? '').trim();
        const partNumber = job.result.summary?.part_number || 'sensor';
        res.json({
            job_id: job.job_id,
            filename: `${partNumber.toLowerCase()}_regs.h`,
            code: (0, job_registry_1.generateSensorRegisterHeader)(job.result, prefix),
        });
    }));
    app.post('/api/sensor-job/:jobId/driver', asyncHandler(async (req, res) => {
        const jobId = Array.isArray(req.params.jobId) ? req.params.jobId[0] : req.params.jobId;
        const job = await (0, job_registry_1.getSensorJob)(rootDir, jobId);
        if (!job || !job.result) {
            throw new HttpError(404, 'Job not found');
        }
        const body = req.body ?? {};
        res.json((0, job_registry_1.generateSensorDriverFromJob)(job.result, {
            name: typeof body.name === 'string' ? body.name : undefined,
            compatible: typeof body.compatible === 'string' ? body.compatible : undefined,
            bus: typeof body.bus === 'string' ? body.bus : undefined,
            has_interrupt: Boolean(body.has_interrupt),
        }));
    }));
    app.post('/api/save-project', asyncHandler(async (req, res) => {
        res.json(await saveGeneratedFiles(req.body));
    }));
    app.post('/api/project-file/save', asyncHandler(async (req, res) => {
        res.json(await saveProjectFile(req.body));
    }));
    app.post('/api/project-file/stamp', asyncHandler(async (req, res) => {
        res.json({ stamp: await projectStamp(String(req.body.file_path ?? '')) });
    }));
    // KiCad schematics for the board builder: web/kicad.js reads and edits them, here they only come and go as text.
    app.post('/api/fpga/design/read', asyncHandler(async (req, res) => {
        const file = String(req.body.path ?? '');
        if (!/\.(ohdl\.json|qsf|sdc|xdc|pcf|lpf|ucf|cst|pdc|s?v|vhdl?)$/i.test(file) || !path.isAbsolute(file))
            throw new HttpError(400, 'Choose a project.ohdl.json, a constraint file or an HDL file');
        const stamp = await projectStamp(file);
        if (!stamp)
            throw new HttpError(404, `File not found: ${file}`);
        res.json({ path: file, text: await node_fs_1.promises.readFile(file, 'utf8'), stamp });
    }));
    app.post('/api/fpga/design/write', asyncHandler(async (req, res) => {
        const { path: name = '', constraints, stamp } = req.body;
        if (!/\.ohdl\.json$/i.test(name) || !path.isAbsolute(name) || !constraints || typeof constraints !== 'object')
            throw new HttpError(400, 'Only a project.ohdl.json is written');
        const now = await projectStamp(name);
        if (!now || now !== stamp)
            return void res.status(409).json({ error: `${path.basename(name)} was changed since it was opened here.`, changed: true });
        const project = JSON.parse(await node_fs_1.promises.readFile(name, 'utf8'));
        await node_fs_1.promises.writeFile(`${name}.new`, JSON.stringify({ ...project, constraints, revision: Number(project.revision ?? 0) + 1 }, null, 2), 'utf8');
        await node_fs_1.promises.rename(`${name}.new`, name);
        res.json({ stamp: await projectStamp(name) });
    }));
    app.post('/api/kicad/read', asyncHandler(async (req, res) => {
        const files = {}, missing = [];
        for (const name of (req.body.paths ?? []).slice(0, 200)) {
            const file = kicadFile(name);
            try {
                files[name] = { text: await node_fs_1.promises.readFile(file, 'utf8'), stamp: await projectStamp(file), open: await kicadOpen(file) };
            }
            catch {
                missing.push(name);
            }
        }
        res.json({ files, missing });
    }));
    app.post('/api/kicad/stamps', asyncHandler(async (req, res) => {
        const stamps = {};
        for (const name of req.body.paths ?? [])
            stamps[name] = await projectStamp(kicadFile(name));
        res.json({ stamps });
    }));
    app.post('/api/kicad/write', asyncHandler(async (req, res) => {
        const { files = {}, force } = req.body;
        const entries = Object.entries(files).map(([name, entry]) => ({ name, file: kicadFile(name), ...entry }));
        const held = [];
        for (const entry of entries) {
            const base = path.basename(entry.file), now = await projectStamp(entry.file);
            if (!now || now !== entry.stamp)
                return void res.status(409).json({ error: `${base} was changed since it was read here.`, changed: true });
            if (!String(entry.text ?? '').startsWith('(kicad_sch'))
                throw new HttpError(400, `${base}: this is no schematic`);
            if (await kicadOpen(entry.file))
                held.push(base);
        }
        if (held.length && !force)
            return void res.status(409).json({ error: `${held.join(', ')} is open in KiCad.`, open: true });
        const when = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace('T', '_').replaceAll(':', '-');
        const stamps = {};
        let backup = '';
        for (const { file } of entries) {
            backup = path.join(path.dirname(file), 'embeddyn-backups', when);
            await ensureDirectory(backup);
            await node_fs_1.promises.copyFile(file, path.join(backup, path.basename(file)));
        }
        for (const { name, file, text } of entries) {
            await node_fs_1.promises.writeFile(`${file}.new`, text, 'utf8');
            await node_fs_1.promises.rename(`${file}.new`, file);
            stamps[name] = await projectStamp(file);
        }
        res.json({ stamps, backup });
    }));
    app.post('/api/project-file/load', asyncHandler(async (req, res) => {
        res.json(await loadProjectFile(req.body));
    }));
    app.post('/api/scan-project', asyncHandler(async (req, res) => {
        res.json(await scanProject(req.body));
    }));
    app.get('/api/generated-packages', asyncHandler(async (_req, res) => {
        res.json(await listGeneratedPackages(rootDir));
    }));
    app.get('/api/board-editor/drafts', asyncHandler(async (_req, res) => {
        res.json({ drafts: await listBoardEditorDrafts(rootDir) });
    }));
    app.get('/api/board-editor/draft/:filename', asyncHandler(async (req, res) => {
        const filename = Array.isArray(req.params.filename) ? req.params.filename[0] : req.params.filename;
        res.json(await loadBoardEditorDraft(rootDir, filename));
    }));
    app.post('/api/board-editor/save', asyncHandler(async (req, res) => {
        res.json(await saveBoardEditorDraft(rootDir, req.body));
    }));
    app.post('/api/board-editor/delete', asyncHandler(async (req, res) => {
        const body = req.body;
        res.json(await deleteBoardEditorDraft(rootDir, String(body.filename ?? '')));
    }));
    app.post('/api/import-config', upload.any(), asyncHandler(async (req, res) => {
        let overlayText = '';
        let confText = '';
        let boardName = '';
        if (req.is('application/json')) {
            const body = req.body;
            overlayText = String(body.overlay ?? '');
            confText = String(body.conf ?? '');
            boardName = String(body.board_name ?? '');
        }
        else {
            const files = (req.files ?? []);
            const overlayFile = files.find((file) => file.fieldname === 'overlay');
            const confFile = files.find((file) => file.fieldname === 'conf');
            if (overlayFile) {
                overlayText = await node_fs_1.promises.readFile(overlayFile.path, 'utf8');
                boardName = path.basename(overlayFile.originalname ?? '', '.overlay');
            }
            if (confFile) {
                confText = await node_fs_1.promises.readFile(confFile.path, 'utf8');
            }
            for (const file of files) {
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            }
            const formBoardName = req.body.board_name;
            if (formBoardName !== undefined) {
                boardName = String(formBoardName || boardName);
            }
        }
        if (!overlayText && !confText) {
            throw new HttpError(400, 'No overlay or conf content provided');
        }
        const imported = (0, import_parser_1.parseImport)(overlayText, confText, boardName);
        const board = boardName ? await resolveBoardByName(rootDir, boardName) : null;
        res.json(enrichImportedPins(imported, board));
    }));
    app.get('/api/fpga/capabilities', asyncHandler(async (_req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, { operation: 'fpga-capabilities' });
        res.status(response.status).json(response.json);
    }));
    app.get('/api/fpga/tools', asyncHandler(async (_req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, { operation: 'fpga-tools' });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fpga/plan', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fpga-plan',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fpga/upload-bitstream', upload.any(), asyncHandler(async (req, res) => {
        const files = (req.files ?? []);
        const bitstream = files.find((file) => file.fieldname === 'bitstream');
        if (!bitstream) {
            throw new HttpError(400, 'No bitstream file in request');
        }
        const suffix = path.extname(bitstream.originalname ?? '').toLowerCase();
        const allowed = new Set(['.bit', '.bin', '.mcs', '.svf', '.sof', '.pof', '.jic', '.fs', '.jed']);
        if (!allowed.has(suffix)) {
            for (const file of files)
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
            throw new HttpError(400, `Unsupported FPGA image extension: ${suffix || '(none)'}`);
        }
        const targetDir = path.join(uploadsDir(rootDir), 'fpga');
        await ensureDirectory(targetDir);
        const safeName = path.basename(bitstream.originalname).replace(/[^a-zA-Z0-9._-]+/g, '_');
        const targetPath = path.join(targetDir, `${Date.now()}_${safeName}`);
        await node_fs_1.promises.rename(bitstream.path, targetPath);
        for (const file of files) {
            if (file.path !== bitstream.path)
                void node_fs_1.promises.unlink(file.path).catch(() => undefined);
        }
        const inspection = await (0, python_jobs_1.callPythonJob)(rootDir, { operation: 'fpga-inspect', config: { bitstream: targetPath } });
        if (inspection.status !== 200) {
            void node_fs_1.promises.unlink(targetPath).catch(() => undefined);
            res.status(inspection.status).json(inspection.json);
            return;
        }
        res.json({ path: targetPath, name: safeName, inspection: inspection.json });
    }));
    app.post('/api/fpga/inspect', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fpga-inspect',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fpga/execute', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const { operation: liveOperation, timeout, ...config } = body;
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fpga-execute',
            config,
            liveOperation: String(liveOperation ?? ''),
            timeout: timeout === undefined ? 600 : Number(timeout),
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fpga/artifacts', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fpga-artifacts',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/fpga/bundle', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'fpga-bundle',
            config: req.body ?? {},
        });
        if (response.status !== 200 || !response.json || typeof response.json !== 'object') {
            res.status(response.status).json(response.json);
            return;
        }
        const payload = response.json;
        const filePath = String(payload.path ?? '');
        if (!filePath) {
            throw new HttpError(500, 'FPGA bundle generator did not return a file path');
        }
        const filename = String(payload.filename ?? 'fpga-bringup-bundle.zip');
        res.download(filePath, filename, (error) => {
            void node_fs_1.promises.unlink(filePath).catch(() => undefined);
            if (error && !res.headersSent) {
                res.status(500).json({ error: error.message });
            }
        });
    }));
    app.get('/api/neopixel/capabilities', asyncHandler(async (_req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, { operation: 'neopixel-capabilities' });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/neopixel/preview', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const { frames, ...config } = body;
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'neopixel-preview',
            config,
            frames: frames === undefined ? 12 : Number(frames),
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/neopixel/wled-state', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'neopixel-wled-state',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/neopixel/import-wled', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'neopixel-import-wled',
            state: body.state ?? body,
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/neopixel/artifacts', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'neopixel-artifacts',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/neopixel/bundle', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'neopixel-bundle',
            config: req.body ?? {},
        });
        if (response.status !== 200 || !response.json || typeof response.json !== 'object') {
            res.status(response.status).json(response.json);
            return;
        }
        const payload = response.json;
        const filePath = String(payload.path ?? '');
        if (!filePath) {
            throw new HttpError(500, 'NeoPixel bundle generator did not return a file path');
        }
        const filename = String(payload.filename ?? 'neopixel-pattern-bundle.zip');
        res.download(filePath, filename, (error) => {
            void node_fs_1.promises.unlink(filePath).catch(() => undefined);
            if (error && !res.headersSent) {
                res.status(500).json({ error: error.message });
            }
        });
    }));
    app.get('/api/canopen/capabilities', asyncHandler(async (_req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, { operation: 'canopen-capabilities' });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/validate', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-validate',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/import-eds', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-import-eds',
            text: String(body.text ?? ''),
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/import-xdd', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-import-xdd',
            text: String(body.text ?? ''),
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/export-eds', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-export-eds',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/export-dcf', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-export-dcf',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/export-xdd', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-export-xdd',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/export-xdc', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-export-xdc',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/apply-profile', asyncHandler(async (req, res) => {
        const body = req.body ?? {};
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-apply-profile',
            config: body,
            profileTemplate: String(body.profile_template ?? ''),
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/network-report', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-network-report',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/artifacts', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-artifacts',
            config: req.body ?? {},
        });
        res.status(response.status).json(response.json);
    }));
    app.post('/api/canopen/bundle', asyncHandler(async (req, res) => {
        const response = await (0, python_jobs_1.callPythonJob)(rootDir, {
            operation: 'canopen-bundle',
            config: req.body ?? {},
        });
        if (response.status !== 200 || !response.json || typeof response.json !== 'object') {
            res.status(response.status).json(response.json);
            return;
        }
        const payload = response.json;
        const filePath = String(payload.path ?? '');
        if (!filePath) {
            throw new HttpError(500, 'CANopen bundle generator did not return a file path');
        }
        const filename = String(payload.filename ?? 'canopen-editor-bundle.zip');
        res.download(filePath, filename, (error) => {
            void node_fs_1.promises.unlink(filePath).catch(() => undefined);
            if (error && !res.headersSent) {
                res.status(500).json({ error: error.message });
            }
        });
    }));
    app.post('/api/generate', asyncHandler(async (req, res) => {
        const { boardName, assignments, peripherals, externalDevices, targets, targetOptions } = parseGenerateBody(req.body);
        res.json((0, dts_generator_1.generateOverlay)(assignments, peripherals, boardName, targets, externalDevices, targetOptions));
    }));
    app.use('/api', (_req, res) => {
        res.status(404).json({ error: 'Not found' });
    });
    app.use(express_1.default.static(webDir));
    app.get('/', (_req, res) => {
        res.sendFile(path.join(webDir, 'index.html'));
    });
    app.get('*', (_req, res) => {
        res.redirect('/');
    });
    app.use((error, _req, res, _next) => {
        const statusCode = error instanceof HttpError ? error.statusCode : 500;
        const message = error instanceof Error ? error.message : 'Unexpected error';
        res.status(statusCode).json({ error: message });
    });
    return app;
}
function asyncHandler(handler) {
    return (req, res, next) => {
        void handler(req, res, next).catch(next);
    };
}
