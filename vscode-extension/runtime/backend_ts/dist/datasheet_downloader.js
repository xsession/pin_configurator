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
exports.downloadMcuDatasheet = downloadMcuDatasheet;
const node_fs_1 = require("node:fs");
const path = __importStar(require("node:path"));
const lookup_registry_1 = require("./lookup_registry");
const REQUEST_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Zephyr-Pin-Configurator/1.0',
    Accept: 'application/pdf,*/*',
};
function safeFileStem(value) {
    return value.replace(/[^\w.-]/g, '_');
}
function looksLikePdf(bytes, contentType) {
    if (bytes.length >= 5 && Buffer.from(bytes.subarray(0, 5)).toString('ascii') === '%PDF-') {
        return true;
    }
    return (contentType ?? '').toLowerCase().includes('pdf');
}
async function downloadMcuDatasheet(rootDir, partNumber, outputDir, explicitUrl) {
    const part = partNumber.trim();
    const url = explicitUrl?.trim();
    let urlsToTry = [];
    let vendorName = null;
    if (url) {
        urlsToTry = [url];
    }
    else {
        const identified = await (0, lookup_registry_1.identifyMcu)(rootDir, part);
        if (!identified.known || identified.datasheet_urls.length === 0) {
            throw new Error(`Unknown MCU part number: '${part}'. Cannot determine vendor.`);
        }
        urlsToTry = identified.datasheet_urls;
        vendorName = identified.vendor_name;
    }
    await node_fs_1.promises.mkdir(outputDir, { recursive: true });
    const filename = `${safeFileStem(part)}_datasheet.pdf`;
    const destinationPath = path.join(outputDir, filename);
    for (const candidateUrl of urlsToTry) {
        try {
            const response = await fetch(candidateUrl, {
                headers: REQUEST_HEADERS,
                redirect: 'follow',
                signal: AbortSignal.timeout(30_000),
            });
            if (!response.ok) {
                continue;
            }
            const bytes = new Uint8Array(await response.arrayBuffer());
            if (!looksLikePdf(bytes, response.headers.get('content-type'))) {
                continue;
            }
            await node_fs_1.promises.writeFile(destinationPath, bytes);
            const sizeKb = bytes.length / 1024;
            const vendorMessage = vendorName ? ` (${vendorName})` : '';
            return {
                filePath: destinationPath,
                filename,
                message: `Downloaded ${sizeKb.toFixed(0)} KB from ${candidateUrl}${vendorMessage}`,
            };
        }
        catch {
            continue;
        }
    }
    throw new Error(`Could not download datasheet for '${part}'. Tried: ${urlsToTry.join(', ')}`);
}
