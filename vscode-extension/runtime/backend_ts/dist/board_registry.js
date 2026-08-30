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
exports.invalidateBoardRegistryCache = invalidateBoardRegistryCache;
exports.getBoardRegistry = getBoardRegistry;
exports.listBoards = listBoards;
exports.getBoard = getBoard;
const node_fs_1 = require("node:fs");
const path = __importStar(require("node:path"));
let cachedSnapshotPath = '';
let cachedRegistry = null;
function invalidateBoardRegistryCache() {
    cachedSnapshotPath = '';
    cachedRegistry = null;
}
function snapshotPath(rootDir) {
    return path.join(rootDir, 'backend_ts', 'src', 'generated', 'boards.json');
}
async function getBoardRegistry(rootDir) {
    const nextSnapshotPath = snapshotPath(rootDir);
    if (cachedRegistry && cachedSnapshotPath === nextSnapshotPath) {
        return cachedRegistry;
    }
    const text = await node_fs_1.promises.readFile(nextSnapshotPath, 'utf8');
    const parsed = JSON.parse(text);
    if (!Array.isArray(parsed.summaries) || !parsed.byId || typeof parsed.byId !== 'object') {
        throw new Error(`Invalid board registry snapshot: ${nextSnapshotPath}`);
    }
    cachedSnapshotPath = nextSnapshotPath;
    cachedRegistry = {
        summaries: parsed.summaries,
        byId: parsed.byId,
    };
    return cachedRegistry;
}
async function listBoards(rootDir) {
    return (await getBoardRegistry(rootDir)).summaries;
}
async function getBoard(rootDir, boardId) {
    const registry = await getBoardRegistry(rootDir);
    return registry.byId[boardId] ?? null;
}
