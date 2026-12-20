"""Clean-room CANopen object-dictionary editor backend.

The module models common CANopen editor workflows without copying any existing
editor source.  It focuses on practical embedded bring-up use: Object
Dictionary editing, PDO map validation, EDS/DCF import/export, initialization
SDO scripts, CANopenNode/Zephyr starter artifacts, and dense UI-friendly
summaries.
"""
from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable
import xml.etree.ElementTree as ET
import zipfile

MAX_OBJECTS = 1024
MAX_PDOS_PER_DIRECTION = 8
MAX_PDO_BITS_CLASSIC = 64
MAX_NAME = 96

DATA_TYPES: dict[str, dict[str, Any]] = {
    "BOOLEAN": {"code": 0x0001, "bits": 1, "c": "bool", "eds": "0x0001"},
    "INTEGER8": {"code": 0x0002, "bits": 8, "c": "int8_t", "eds": "0x0002"},
    "INTEGER16": {"code": 0x0003, "bits": 16, "c": "int16_t", "eds": "0x0003"},
    "INTEGER32": {"code": 0x0004, "bits": 32, "c": "int32_t", "eds": "0x0004"},
    "UNSIGNED8": {"code": 0x0005, "bits": 8, "c": "uint8_t", "eds": "0x0005"},
    "UNSIGNED16": {"code": 0x0006, "bits": 16, "c": "uint16_t", "eds": "0x0006"},
    "UNSIGNED32": {"code": 0x0007, "bits": 32, "c": "uint32_t", "eds": "0x0007"},
    "REAL32": {"code": 0x0008, "bits": 32, "c": "float", "eds": "0x0008"},
    "VISIBLE_STRING": {"code": 0x0009, "bits": 8, "c": "char", "eds": "0x0009"},
    "OCTET_STRING": {"code": 0x000A, "bits": 8, "c": "uint8_t", "eds": "0x000A"},
    "UNICODE_STRING": {"code": 0x000B, "bits": 16, "c": "uint16_t", "eds": "0x000B"},
    "DOMAIN": {"code": 0x000F, "bits": 8, "c": "uint8_t", "eds": "0x000F"},
    "INTEGER64": {"code": 0x0015, "bits": 64, "c": "int64_t", "eds": "0x0015"},
    "UNSIGNED64": {"code": 0x001B, "bits": 64, "c": "uint64_t", "eds": "0x001B"},
}

DATA_TYPE_BY_CODE = {spec["code"]: name for name, spec in DATA_TYPES.items()}
ACCESS_TYPES = {"ro", "wo", "rw", "rwr", "rww", "const"}
PDO_MAPPING_VALUES = {"none", "rpdo", "tpdo", "both"}
OBJECT_TYPES = {"VAR": 0x07, "ARRAY": 0x08, "RECORD": 0x09}
OBJECT_TYPES_BY_CODE = {value: key for key, value in OBJECT_TYPES.items()}

OBJECT_RANGES = [
    {"id": "mandatory", "name": "Mandatory communication", "start": 0x1000, "end": 0x1001, "accent": "critical"},
    {"id": "communication", "name": "Communication profile", "start": 0x1000, "end": 0x1FFF, "accent": "protocol"},
    {"id": "manufacturer", "name": "Manufacturer specific", "start": 0x2000, "end": 0x5FFF, "accent": "local"},
    {"id": "standardized", "name": "Standardized profile", "start": 0x6000, "end": 0x9FFF, "accent": "profile"},
    {"id": "reserved", "name": "Reserved / network", "start": 0xA000, "end": 0xFFFF, "accent": "reserved"},
]

DEVICE_PROFILES = {
    "generic-io": {"name": "CiA 401 style generic I/O", "device_type": "0x00000000"},
    "drive-402": {"name": "CiA 402 style drive", "device_type": "0x00020192"},
    "sensor": {"name": "Sensor / measurement node", "device_type": "0x00000000"},
    "custom": {"name": "Custom device", "device_type": "0x00000000"},
}

XDD_NS = "http://www.canopen.org/xml/1.1"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
PINCFG_NS = "https://codelayer.hu/pin-configurator/canopen"
ET.register_namespace("", XDD_NS)
ET.register_namespace("xsi", XSI_NS)
ET.register_namespace("pincfg", PINCFG_NS)

XDD_TYPE_TAGS = {
    "BOOLEAN": "BOOL",
    "INTEGER8": "SINT",
    "INTEGER16": "INT",
    "INTEGER32": "DINT",
    "INTEGER64": "LINT",
    "UNSIGNED8": "USINT",
    "UNSIGNED16": "UINT",
    "UNSIGNED32": "UDINT",
    "UNSIGNED64": "ULINT",
    "REAL32": "REAL",
    "VISIBLE_STRING": "VISIBLE_STRING",
    "OCTET_STRING": "OCTET_STRING",
    "UNICODE_STRING": "UNICODE_STRING",
    "DOMAIN": "DOMAIN",
}
DATA_TYPE_BY_XDD_TAG = {value.upper(): key for key, value in XDD_TYPE_TAGS.items()}
XDD_ACCESS = {"ro": "read", "wo": "write", "rw": "readWrite", "rwr": "readWrite", "rww": "readWrite", "const": "const"}
ACCESS_BY_XDD = {"read": "ro", "write": "wo", "readWrite": "rw", "const": "const", "readwrite": "rw"}

PROFILE_TEMPLATES: dict[str, dict[str, Any]] = {
    "communication-minimal": {
        "name": "Communication minimum",
        "description": "Heartbeat, EMCY, SYNC, identity and error-history helper objects.",
        "entries": [
            {"index": 0x1003, "subindex": 0, "name": "Pre-defined error field count", "data_type": "UNSIGNED8", "access": "rw", "default": "0", "pdo_mapping": "none"},
            {"index": 0x1014, "subindex": 0, "name": "COB-ID EMCY", "data_type": "UNSIGNED32", "access": "rw", "default": "0x00000080", "pdo_mapping": "none"},
            {"index": 0x1015, "subindex": 0, "name": "Inhibit time EMCY", "data_type": "UNSIGNED16", "access": "rw", "default": "0", "pdo_mapping": "none"},
        ],
    },
    "cia-401-digital-io": {
        "name": "CiA 401 digital I/O starter",
        "description": "Common digital input/output objects useful for I/O modules and board bring-up.",
        "entries": [
            {"index": 0x6000, "subindex": 1, "name": "Read input 8-bit", "data_type": "UNSIGNED8", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": 0x6200, "subindex": 1, "name": "Write output 8-bit", "data_type": "UNSIGNED8", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": 0x6401, "subindex": 1, "name": "Read analog input 16-bit", "data_type": "INTEGER16", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": 0x6411, "subindex": 1, "name": "Write analog output 16-bit", "data_type": "INTEGER16", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
        ],
    },
    "cia-402-minimal-drive": {
        "name": "CiA 402 minimal drive starter",
        "description": "Controlword/statusword, mode, target and actual position/speed objects for quick drive prototyping.",
        "entries": [
            {"index": 0x6040, "subindex": 0, "name": "Controlword", "data_type": "UNSIGNED16", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": 0x6041, "subindex": 0, "name": "Statusword", "data_type": "UNSIGNED16", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": 0x6060, "subindex": 0, "name": "Modes of operation", "data_type": "INTEGER8", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": 0x6061, "subindex": 0, "name": "Modes of operation display", "data_type": "INTEGER8", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": 0x607A, "subindex": 0, "name": "Target position", "data_type": "INTEGER32", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": 0x6064, "subindex": 0, "name": "Position actual value", "data_type": "INTEGER32", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": 0x60FF, "subindex": 0, "name": "Target velocity", "data_type": "INTEGER32", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": 0x606C, "subindex": 0, "name": "Velocity actual value", "data_type": "INTEGER32", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
        ],
    },
}

BITRATES = [10_000, 20_000, 50_000, 125_000, 250_000, 500_000, 800_000, 1_000_000]


def _clean_text(value: Any, max_len: int = 256) -> str:
    text = str(value or "").strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Control characters are not allowed")
    if len(text) > max_len:
        raise ValueError(f"Value is too long (max {max_len} characters)")
    return text


def _clean_token(value: Any, field: str, max_len: int = 64) -> str:
    text = _clean_text(value, max_len)
    if text and not re.fullmatch(r"[A-Za-z0-9_.:+/@#-]+", text):
        raise ValueError(f"Invalid characters in {field}")
    return text


def _clean_identifier(value: Any, default: str = "canopen_node") -> str:
    text = _clean_text(value or default, 80).lower()
    text = re.sub(r"[^a-z0-9_]+", "_", text).strip("_")
    if not text or text[0].isdigit():
        text = f"node_{text or 'device'}"
    return text[:80]


def _int_value(value: Any, field: str, *, minimum: int = 0, maximum: int = 2**31 - 1, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        result = int(str(value), 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if result < minimum or result > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}")
    return result


def _hex16(value: Any, field: str = "index", default: int = 0) -> int:
    return _int_value(value, field, minimum=0, maximum=0xFFFF, default=default)


def _hex32(value: Any, field: str = "value", default: int = 0) -> int:
    return _int_value(value, field, minimum=0, maximum=0xFFFFFFFF, default=default)


def _hexstr(value: Any, width: int = 4) -> str:
    # The page sends identity fields (vendor ID, product code, ...) as typed: "0x00000000" or 42
    number = value if isinstance(value, int) else int(str(value).strip() or "0", 0)
    return f"0x{number:0{width}X}"


def _eds_int(value: Any, default: int = 0) -> int:
    text = str(value or "").strip()
    if not text:
        return default
    if text.lower().endswith("h"):
        text = "0x" + text[:-1]
    return int(text, 0)


def _data_type(value: Any, default: str = "UNSIGNED32") -> str:
    text = _clean_token(value, "data_type", 48).upper()
    if not text:
        return default
    aliases = {
        "BOOL": "BOOLEAN",
        "UINT8": "UNSIGNED8",
        "UINT16": "UNSIGNED16",
        "UINT32": "UNSIGNED32",
        "UINT64": "UNSIGNED64",
        "INT8": "INTEGER8",
        "INT16": "INTEGER16",
        "INT32": "INTEGER32",
        "INT64": "INTEGER64",
        "STRING": "VISIBLE_STRING",
        "VISIBLESTR": "VISIBLE_STRING",
        "REAL": "REAL32",
    }
    text = aliases.get(text, text)
    return text if text in DATA_TYPES else default


def _access(value: Any, default: str = "rw") -> str:
    text = _clean_token(value, "access", 16).lower()
    return text if text in ACCESS_TYPES else default


def _pdo_mapping(value: Any, default: str = "none") -> str:
    if isinstance(value, bool):
        return "both" if value else "none"
    text = _clean_token(value, "pdo_mapping", 16).lower()
    if text in {"1", "yes", "true", "pdo", "optional"}:
        return "both"
    if text in {"0", "no", "false"}:
        return "none"
    return text if text in PDO_MAPPING_VALUES else default


def _object_type(value: Any, default: str = "VAR") -> str:
    if value in (None, ""):
        return default
    try:
        code = int(str(value), 0)
        return OBJECT_TYPES_BY_CODE.get(code, default)
    except ValueError:
        text = _clean_token(value, "object_type", 32).upper()
        return text if text in OBJECT_TYPES else default


def _default_for_data_type(data_type: str, value: Any = None) -> str:
    if value not in (None, ""):
        return _clean_text(value, 128)
    if data_type == "VISIBLE_STRING":
        return ""
    return "0x0"


def _group_for_index(index: int) -> str:
    if 0x1000 <= index <= 0x1FFF:
        return "communication"
    if 0x2000 <= index <= 0x5FFF:
        return "manufacturer"
    if 0x6000 <= index <= 0x9FFF:
        return "standardized"
    return "reserved"


def _normalize_device(raw: dict[str, Any]) -> dict[str, Any]:
    device = raw.get("device") if isinstance(raw.get("device"), dict) else raw
    profile = _clean_token(device.get("profile") or raw.get("profile") or "custom", "profile", 48).lower()
    if profile not in DEVICE_PROFILES:
        profile = "custom"
    node_id = _int_value(device.get("node_id") or raw.get("node_id"), "node_id", minimum=1, maximum=127, default=1)
    bitrate = _int_value(device.get("bitrate") or raw.get("bitrate"), "bitrate", minimum=10_000, maximum=1_000_000, default=500_000)
    if bitrate not in BITRATES:
        # Keep non-standard values legal but surfaced by validation.
        pass
    name = _clean_text(device.get("device_name") or raw.get("name") or "Pin Configurator CANopen Node", MAX_NAME)
    return {
        "name": name,
        "profile": profile,
        "profile_name": DEVICE_PROFILES[profile]["name"],
        "node_id": node_id,
        "bitrate": bitrate,
        "device_type": _clean_text(device.get("device_type") or DEVICE_PROFILES[profile]["device_type"], 32),
        "vendor_name": _clean_text(device.get("vendor_name") or "CodeLayer", 80),
        "vendor_number": _hex32(device.get("vendor_number"), "vendor_number", 0x00000000),
        "product_name": _clean_text(device.get("product_name") or name, 80),
        "product_number": _hex32(device.get("product_number"), "product_number", 0x00000001),
        "revision_number": _hex32(device.get("revision_number"), "revision_number", 0x00000001),
        "serial_number": _hex32(device.get("serial_number"), "serial_number", 0x00000000),
        "heartbeat_ms": _int_value(device.get("heartbeat_ms") or raw.get("heartbeat_ms"), "heartbeat_ms", minimum=0, maximum=60_000, default=1000),
        "sync_period_us": _int_value(device.get("sync_period_us") or raw.get("sync_period_us"), "sync_period_us", minimum=0, maximum=60_000_000, default=0),
    }


def _base_entries(device: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"index": 0x1000, "subindex": 0, "name": "Device type", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "ro", "default": device["device_type"], "pdo_mapping": "none", "description": "CANopen device profile / type."},
        {"index": 0x1001, "subindex": 0, "name": "Error register", "object_type": "VAR", "data_type": "UNSIGNED8", "access": "ro", "default": "0x00", "pdo_mapping": "tpdo", "description": "Mandatory error register."},
        {"index": 0x1005, "subindex": 0, "name": "COB-ID SYNC", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "rw", "default": "0x00000080", "pdo_mapping": "none", "description": "SYNC producer/consumer COB-ID."},
        {"index": 0x1006, "subindex": 0, "name": "Communication cycle period", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "rw", "default": str(device["sync_period_us"]), "pdo_mapping": "none", "description": "SYNC cycle in microseconds; 0 disables periodic SYNC."},
        {"index": 0x1008, "subindex": 0, "name": "Manufacturer device name", "object_type": "VAR", "data_type": "VISIBLE_STRING", "access": "const", "default": device["name"], "pdo_mapping": "none", "description": "Human-readable product name."},
        {"index": 0x1009, "subindex": 0, "name": "Manufacturer hardware version", "object_type": "VAR", "data_type": "VISIBLE_STRING", "access": "const", "default": "1.0", "pdo_mapping": "none", "description": "Hardware version string."},
        {"index": 0x100A, "subindex": 0, "name": "Manufacturer software version", "object_type": "VAR", "data_type": "VISIBLE_STRING", "access": "const", "default": "0.1.0", "pdo_mapping": "none", "description": "Firmware version string."},
        {"index": 0x1017, "subindex": 0, "name": "Producer heartbeat time", "object_type": "VAR", "data_type": "UNSIGNED16", "access": "rw", "default": str(device["heartbeat_ms"]), "pdo_mapping": "none", "description": "Heartbeat producer period in milliseconds."},
        {"index": 0x1018, "subindex": 0, "name": "Identity object", "object_type": "RECORD", "data_type": "UNSIGNED8", "access": "ro", "default": "4", "pdo_mapping": "none", "description": "Highest identity-object sub-index."},
        {"index": 0x1018, "subindex": 1, "name": "Vendor-ID", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "ro", "default": _hexstr(device["vendor_number"], 8), "pdo_mapping": "none", "description": "Identity vendor number."},
        {"index": 0x1018, "subindex": 2, "name": "Product code", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "ro", "default": _hexstr(device["product_number"], 8), "pdo_mapping": "none", "description": "Identity product code."},
        {"index": 0x1018, "subindex": 3, "name": "Revision number", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "ro", "default": _hexstr(device["revision_number"], 8), "pdo_mapping": "none", "description": "Identity revision number."},
        {"index": 0x1018, "subindex": 4, "name": "Serial number", "object_type": "VAR", "data_type": "UNSIGNED32", "access": "ro", "default": _hexstr(device["serial_number"], 8), "pdo_mapping": "none", "description": "Identity serial number."},
        {"index": 0x2000, "subindex": 0, "name": "Control command", "object_type": "VAR", "data_type": "UNSIGNED16", "access": "rw", "default": "0x0000", "pdo_mapping": "rpdo", "description": "Example RPDO command word."},
        {"index": 0x2001, "subindex": 0, "name": "Status word", "object_type": "VAR", "data_type": "UNSIGNED16", "access": "ro", "default": "0x0000", "pdo_mapping": "tpdo", "description": "Example TPDO status word."},
        {"index": 0x2002, "subindex": 0, "name": "Target value", "object_type": "VAR", "data_type": "INTEGER32", "access": "rw", "default": "0", "pdo_mapping": "rpdo", "description": "Example RPDO target value."},
        {"index": 0x2003, "subindex": 0, "name": "Actual value", "object_type": "VAR", "data_type": "INTEGER32", "access": "ro", "default": "0", "pdo_mapping": "tpdo", "description": "Example TPDO feedback value."},
    ]


def _normalize_entry(raw: dict[str, Any], default_index: int = 0x2000) -> dict[str, Any]:
    index = _hex16(raw.get("index"), "index", default_index)
    subindex = _int_value(raw.get("subindex"), "subindex", minimum=0, maximum=255, default=0)
    data_type = _data_type(raw.get("data_type") or raw.get("dataType"), "UNSIGNED32")
    object_type = _object_type(raw.get("object_type") or raw.get("objectType"), "VAR" if subindex else "VAR")
    name = _clean_text(raw.get("name") or raw.get("parameter_name") or f"Object {_hexstr(index)}:{subindex:02X}", MAX_NAME)
    default_value = _default_for_data_type(data_type, raw.get("default") if "default" in raw else raw.get("default_value"))
    bits = DATA_TYPES[data_type]["bits"]
    mapped_bits = _int_value(raw.get("bit_length") or raw.get("bits"), "bit_length", minimum=1, maximum=64, default=bits)
    entry = {
        "index": index,
        "index_hex": _hexstr(index),
        "subindex": subindex,
        "subindex_hex": f"0x{subindex:02X}",
        "key": f"{index:04X}:{subindex:02X}",
        "section": f"{index:04X}" if subindex == 0 else f"{index:04X}sub{subindex:X}",
        "name": name,
        "symbol": _clean_identifier(raw.get("symbol") or name),
        "object_type": object_type,
        "object_type_code": OBJECT_TYPES[object_type],
        "data_type": data_type,
        "data_type_code": DATA_TYPES[data_type]["code"],
        "bit_length": mapped_bits,
        "storage_bits": bits,
        "access": _access(raw.get("access"), "rw"),
        "default": default_value,
        "pdo_mapping": _pdo_mapping(raw.get("pdo_mapping") if "pdo_mapping" in raw else raw.get("pdoMapping"), "none"),
        "group": _group_for_index(index),
        "description": _clean_text(raw.get("description") or "", 512),
    }
    return entry


def _entry_by_key(entries: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {entry["key"]: entry for entry in entries}


def _mapping_bits_from_entry(entry: dict[str, Any]) -> int:
    return int(entry.get("bit_length") or DATA_TYPES.get(entry.get("data_type", "UNSIGNED32"), DATA_TYPES["UNSIGNED32"])["bits"])


def _normalize_pdo_mapping(raw: dict[str, Any], entries_by_key: dict[str, dict[str, Any]]) -> dict[str, Any]:
    index = _hex16(raw.get("index"), "pdo mapping index", 0x2000)
    subindex = _int_value(raw.get("subindex"), "pdo mapping subindex", minimum=0, maximum=255, default=0)
    key = f"{index:04X}:{subindex:02X}"
    entry = entries_by_key.get(key)
    bit_length = _int_value(raw.get("bit_length") or raw.get("bits"), "PDO bit_length", minimum=1, maximum=64, default=_mapping_bits_from_entry(entry) if entry else 32)
    return {
        "index": index,
        "index_hex": _hexstr(index),
        "subindex": subindex,
        "subindex_hex": f"0x{subindex:02X}",
        "key": key,
        "name": _clean_text(raw.get("name") or (entry or {}).get("name") or f"{_hexstr(index)}:{subindex:02X}", MAX_NAME),
        "bit_length": bit_length,
    }


def _default_pdos(device: dict[str, Any]) -> list[dict[str, Any]]:
    node_id = device["node_id"]
    return [
        {
            "direction": "rx",
            "number": 1,
            "name": "RPDO1 commands",
            "enabled": True,
            "cob_id": 0x200 + node_id,
            "transmission_type": 255,
            "event_timer_ms": 0,
            "inhibit_time_100us": 0,
            "mappings": [
                {"index": 0x2000, "subindex": 0, "bit_length": 16},
                {"index": 0x2002, "subindex": 0, "bit_length": 32},
            ],
        },
        {
            "direction": "tx",
            "number": 1,
            "name": "TPDO1 status",
            "enabled": True,
            "cob_id": 0x180 + node_id,
            "transmission_type": 254,
            "event_timer_ms": 100,
            "inhibit_time_100us": 0,
            "mappings": [
                {"index": 0x2001, "subindex": 0, "bit_length": 16},
                {"index": 0x2003, "subindex": 0, "bit_length": 32},
            ],
        },
    ]


def _normalize_pdo(raw: dict[str, Any], entries_by_key: dict[str, dict[str, Any]], device: dict[str, Any], slot: int = 1) -> dict[str, Any]:
    direction = _clean_token(raw.get("direction") or raw.get("type") or "tx", "pdo direction", 8).lower()
    if direction not in {"rx", "tx"}:
        direction = "tx"
    number = _int_value(raw.get("number"), "pdo number", minimum=1, maximum=MAX_PDOS_PER_DIRECTION, default=slot)
    default_base = 0x200 if direction == "rx" else 0x180
    cob_id = _hex32(raw.get("cob_id") or raw.get("cobId"), "cob_id", default_base + device["node_id"] + (number - 1) * 0x100)
    mappings = [_normalize_pdo_mapping(item, entries_by_key) for item in (raw.get("mappings") or []) if isinstance(item, dict)]
    total_bits = sum(item["bit_length"] for item in mappings)
    return {
        "direction": direction,
        "number": number,
        "name": _clean_text(raw.get("name") or f"{direction.upper()}PDO{number}", MAX_NAME),
        "enabled": bool(raw.get("enabled", True)),
        "cob_id": cob_id,
        "cob_id_hex": _hexstr(cob_id, 8),
        "transmission_type": _int_value(raw.get("transmission_type"), "transmission_type", minimum=0, maximum=255, default=255 if direction == "rx" else 254),
        "event_timer_ms": _int_value(raw.get("event_timer_ms"), "event_timer_ms", minimum=0, maximum=65535, default=0),
        "inhibit_time_100us": _int_value(raw.get("inhibit_time_100us"), "inhibit_time_100us", minimum=0, maximum=65535, default=0),
        "mappings": mappings[:8],
        "total_bits": total_bits,
        "total_bytes": (total_bits + 7) // 8,
    }


def normalize_project(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}
    device = _normalize_device(raw)
    provided_entries = raw.get("entries") if isinstance(raw.get("entries"), list) else []
    base_entries = _base_entries(device)
    entries = [_normalize_entry(item, 0x2000 + idx) for idx, item in enumerate(provided_entries) if isinstance(item, dict)]
    existing = {(entry["index"], entry["subindex"]) for entry in entries}
    for entry in base_entries:
        if (entry["index"], entry["subindex"]) not in existing:
            entries.append(_normalize_entry(entry))
    entries = sorted(entries, key=lambda item: (item["index"], item["subindex"]))[:MAX_OBJECTS]
    entries_by_key = _entry_by_key(entries)
    raw_pdos = raw.get("pdos") if isinstance(raw.get("pdos"), list) else []
    if not raw_pdos:
        raw_pdos = _default_pdos(device)
    pdos = [_normalize_pdo(item, entries_by_key, device, idx + 1) for idx, item in enumerate(raw_pdos) if isinstance(item, dict)]
    pdos = sorted(pdos, key=lambda item: (item["direction"], item["number"]))[: MAX_PDOS_PER_DIRECTION * 2]
    project = {
        "schema_version": 1,
        "name": _clean_text(raw.get("name") or device["name"], MAX_NAME),
        "identifier": _clean_identifier(raw.get("identifier") or device["name"]),
        "device": device,
        "entries": entries,
        "pdos": pdos,
        "layout": optimal_layout_model(),
    }
    project["validation"] = validate_project(project)
    return project



_NUMERIC_DEVICE_FIELDS = ("node_id", "bitrate", "vendor_number", "product_number", "revision_number", "serial_number")


def _is_normalized(project: dict[str, Any]) -> bool:
    """True only for the output of normalize_project. The page sends that output back with
    the identity fields re-typed as text ("0x00000000"), so schema_version alone proves nothing."""
    device = project.get("device")
    entries = project.get("entries")
    return (
        project.get("schema_version") == 1
        and isinstance(device, dict)
        and all(isinstance(device.get(field), int) for field in _NUMERIC_DEVICE_FIELDS)
        and isinstance(entries, list)
        and all(isinstance(entry, dict) and "key" in entry and isinstance(entry.get("index"), int) for entry in entries)
        and isinstance(project.get("pdos"), list)
    )


def _ensure_project(project_or_raw: dict[str, Any]) -> dict[str, Any]:
    if _is_normalized(project_or_raw):
        return project_or_raw
    return normalize_project(project_or_raw)

def _can_map_direction(entry: dict[str, Any], direction: str) -> bool:
    mapping = entry.get("pdo_mapping")
    access = entry.get("access")
    if direction == "rx":
        return mapping in {"rpdo", "both"} and access in {"rw", "wo", "rwr", "rww"}
    return mapping in {"tpdo", "both"} and access in {"ro", "rw", "rwr", "rww", "const"}


def validate_project(project_or_raw: dict[str, Any]) -> dict[str, Any]:
    project = _ensure_project(project_or_raw)
    warnings: list[str] = []
    errors: list[str] = []
    entries = project.get("entries", [])
    device = project.get("device", {})
    seen: set[tuple[int, int]] = set()
    for entry in entries:
        pair = (entry["index"], entry["subindex"])
        if pair in seen:
            errors.append(f"Duplicate object {entry['key']}")
        seen.add(pair)
        if entry["index"] < 0x1000:
            warnings.append(f"{entry['key']} is in the data-type/reserved area; application objects usually start at 0x2000.")
        if entry["pdo_mapping"] != "none" and entry["object_type"] != "VAR":
            warnings.append(f"{entry['key']} is marked PDO-mappable but is not a VAR object.")
    keys = {entry["key"] for entry in entries}
    for required in ["1000:00", "1001:00", "1018:01", "1018:02", "1018:03", "1018:04"]:
        if required not in keys:
            errors.append(f"Mandatory identity/communication object {required} is missing.")
    if device.get("bitrate") not in BITRATES:
        warnings.append(f"Bitrate {device.get('bitrate')} bit/s is not one of the common CANopen nominal bitrates.")
    entries_by_key = _entry_by_key(entries)
    for pdo in project.get("pdos", []):
        if pdo["total_bits"] > MAX_PDO_BITS_CLASSIC:
            errors.append(f"{pdo['name']} maps {pdo['total_bits']} bits; classic CANopen PDO payload limit is 64 bits.")
        if not pdo["mappings"]:
            warnings.append(f"{pdo['name']} has no mapped entries.")
        for mapping in pdo["mappings"]:
            entry = entries_by_key.get(mapping["key"])
            if not entry:
                errors.append(f"{pdo['name']} maps missing object {mapping['key']}.")
                continue
            if not _can_map_direction(entry, pdo["direction"]):
                warnings.append(f"{pdo['name']} maps {mapping['key']} although that object is not marked as {pdo['direction'].upper()}PDO-compatible.")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "object_count": len(entries), "pdo_count": len(project.get("pdos", []))}


def _pdo_comm_index(pdo: dict[str, Any]) -> int:
    return (0x1400 if pdo["direction"] == "rx" else 0x1800) + pdo["number"] - 1


def _pdo_map_index(pdo: dict[str, Any]) -> int:
    return (0x1600 if pdo["direction"] == "rx" else 0x1A00) + pdo["number"] - 1


def _pdo_mapping_value(mapping: dict[str, Any]) -> int:
    return (int(mapping["index"]) << 16) | (int(mapping["subindex"]) << 8) | int(mapping["bit_length"])


def synthesized_pdo_entries(project_or_raw: dict[str, Any]) -> list[dict[str, Any]]:
    project = _ensure_project(project_or_raw)
    entries: list[dict[str, Any]] = []
    for pdo in project.get("pdos", []):
        comm = _pdo_comm_index(pdo)
        mapping = _pdo_map_index(pdo)
        entries.extend([
            _normalize_entry({"index": comm, "subindex": 0, "name": f"{pdo['name']} communication parameter", "object_type": "RECORD", "data_type": "UNSIGNED8", "access": "ro", "default": "5"}),
            _normalize_entry({"index": comm, "subindex": 1, "name": "COB-ID used by PDO", "data_type": "UNSIGNED32", "access": "rw", "default": _hexstr(pdo["cob_id"], 8)}),
            _normalize_entry({"index": comm, "subindex": 2, "name": "Transmission type", "data_type": "UNSIGNED8", "access": "rw", "default": str(pdo["transmission_type"])}),
            _normalize_entry({"index": comm, "subindex": 3, "name": "Inhibit time", "data_type": "UNSIGNED16", "access": "rw", "default": str(pdo["inhibit_time_100us"])}),
            _normalize_entry({"index": comm, "subindex": 5, "name": "Event timer", "data_type": "UNSIGNED16", "access": "rw", "default": str(pdo["event_timer_ms"])}),
            _normalize_entry({"index": mapping, "subindex": 0, "name": f"{pdo['name']} mapping parameter", "object_type": "RECORD", "data_type": "UNSIGNED8", "access": "rw", "default": str(len(pdo["mappings"]))}),
        ])
        for idx, item in enumerate(pdo["mappings"], 1):
            entries.append(_normalize_entry({"index": mapping, "subindex": idx, "name": item["name"], "data_type": "UNSIGNED32", "access": "rw", "default": _hexstr(_pdo_mapping_value(item), 8)}))
    return entries


def object_dictionary(project_or_raw: dict[str, Any], include_pdo: bool = True) -> list[dict[str, Any]]:
    project = _ensure_project(project_or_raw)
    entries = list(project["entries"])
    if include_pdo:
        existing = {(entry["index"], entry["subindex"]) for entry in entries}
        for entry in synthesized_pdo_entries(project):
            if (entry["index"], entry["subindex"]) not in existing:
                entries.append(entry)
    return sorted(entries, key=lambda item: (item["index"], item["subindex"]))


def _eds_value(value: Any, data_type: str) -> str:
    text = str(value if value is not None else "").strip()
    if data_type == "VISIBLE_STRING":
        return text
    if text == "":
        return "0x0"
    return text


def _write_eds_section(lines: list[str], section: str, pairs: dict[str, Any]) -> None:
    lines.append(f"[{section}]")
    for key, value in pairs.items():
        if value is None:
            continue
        lines.append(f"{key}={value}")
    lines.append("")


def export_eds(project_or_raw: dict[str, Any], *, dcf: bool = False) -> str:
    project = _ensure_project(project_or_raw)
    device = project["device"]
    entries = object_dictionary(project, include_pdo=True)
    lines: list[str] = []
    _write_eds_section(lines, "FileInfo", {
        "FileName": f"{project['identifier']}.{'dcf' if dcf else 'eds'}",
        "FileVersion": 1,
        "FileRevision": 0,
        "EDSVersion": "4.0",
        "Description": "Generated by Pin Configurator CANopen Editor",
        "CreationTime": "00:00",
        "CreationDate": "01-01-2026",
        "CreatedBy": "Pin Configurator",
    })
    _write_eds_section(lines, "DeviceInfo", {
        "VendorName": device["vendor_name"],
        "VendorNumber": _hexstr(device["vendor_number"], 8),
        "ProductName": device["product_name"],
        "ProductNumber": _hexstr(device["product_number"], 8),
        "RevisionNumber": _hexstr(device["revision_number"], 8),
        "OrderCode": project["identifier"],
        "BaudRate_10": 1 if 10_000 in BITRATES else 0,
        "BaudRate_20": 1,
        "BaudRate_50": 1,
        "BaudRate_125": 1,
        "BaudRate_250": 1,
        "BaudRate_500": 1,
        "BaudRate_800": 1,
        "BaudRate_1000": 1,
        "SimpleBootUpMaster": 0,
        "SimpleBootUpSlave": 1,
        "Granularity": 8,
        "DynamicChannelsSupported": 0,
        "GroupMessaging": 0,
        "NrOfRXPDO": len([p for p in project["pdos"] if p["direction"] == "rx"]),
        "NrOfTXPDO": len([p for p in project["pdos"] if p["direction"] == "tx"]),
        "LSS_Supported": 0,
    })
    if dcf:
        _write_eds_section(lines, "DeviceComissioning", {
            "NodeID": device["node_id"],
            "NodeName": device["name"],
            "Baudrate": device["bitrate"],
            "NetNumber": 1,
            "NetworkName": "CANopen",
            "CANopenManager": 0,
        })
    mandatory = [entry for entry in entries if entry["index"] in {0x1000, 0x1001, 0x1018}]
    optional = [entry for entry in entries if 0x1002 <= entry["index"] <= 0x1FFF and entry["index"] not in {0x1018}]
    manufacturer = [entry for entry in entries if 0x2000 <= entry["index"] <= 0x5FFF]
    for name, seq in [("MandatoryObjects", mandatory), ("OptionalObjects", optional), ("ManufacturerObjects", manufacturer)]:
        roots = sorted({entry["index"] for entry in seq})
        pairs: dict[str, Any] = {"SupportedObjects": len(roots)}
        for i, index in enumerate(roots, 1):
            pairs[str(i)] = _hexstr(index)
        _write_eds_section(lines, name, pairs)
    roots: dict[int, list[dict[str, Any]]] = {}
    for entry in entries:
        roots.setdefault(entry["index"], []).append(entry)
    for index, items in sorted(roots.items()):
        top = next((item for item in items if item["subindex"] == 0), items[0])
        has_children = any(item["subindex"] > 0 for item in items)
        root_object_type = "RECORD" if has_children and top["object_type"] == "VAR" else top["object_type"]
        pairs = {
            "ParameterName": top["name"],
            "ObjectType": _hexstr(OBJECT_TYPES[root_object_type], 1),
        }
        if has_children:
            pairs["SubNumber"] = max(item["subindex"] for item in items)
        else:
            pairs.update({
                "DataType": _hexstr(top["data_type_code"], 4),
                "AccessType": top["access"],
                "DefaultValue": _eds_value(top["default"], top["data_type"]),
                "PDOMapping": 0 if top["pdo_mapping"] == "none" else 1,
            })
        _write_eds_section(lines, f"{index:04X}", pairs)
        if has_children:
            for item in sorted(items, key=lambda entry: entry["subindex"]):
                _write_eds_section(lines, f"{index:04X}sub{item['subindex']:X}", {
                    "ParameterName": item["name"],
                    "ObjectType": _hexstr(OBJECT_TYPES.get(item["object_type"], 7), 1),
                    "DataType": _hexstr(item["data_type_code"], 4),
                    "AccessType": item["access"],
                    "DefaultValue": _eds_value(item["default"], item["data_type"]),
                    "PDOMapping": 0 if item["pdo_mapping"] == "none" else 1,
                })
    return "\n".join(lines).rstrip() + "\n"


def import_eds_text(text: str) -> dict[str, Any]:
    if any(ord(char) < 32 and char not in "\r\n\t" for char in text):
        raise ValueError("Control characters are not allowed")
    parser = ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read_string(text)
    device_info = parser["DeviceInfo"] if parser.has_section("DeviceInfo") else {}
    commissioning = parser["DeviceComissioning"] if parser.has_section("DeviceComissioning") else {}
    device = {
        "device_name": device_info.get("ProductName", "Imported CANopen Node"),
        "vendor_name": device_info.get("VendorName", ""),
        "vendor_number": device_info.get("VendorNumber", "0"),
        "product_name": device_info.get("ProductName", ""),
        "product_number": device_info.get("ProductNumber", "0"),
        "revision_number": device_info.get("RevisionNumber", "0"),
        "node_id": commissioning.get("NodeID", 1),
        "bitrate": commissioning.get("Baudrate", 500000),
    }
    entries: list[dict[str, Any]] = []
    pattern = re.compile(r"^([0-9A-Fa-f]{4})(?:sub([0-9A-Fa-f]+))?$")
    for section in parser.sections():
        match = pattern.match(section)
        if not match:
            continue
        index = int(match.group(1), 16)
        subindex = int(match.group(2), 16) if match.group(2) is not None else 0
        data = parser[section]
        object_type = _object_type(data.get("ObjectType"), "RECORD" if data.get("SubNumber") else "VAR")
        data_type_code = _eds_int(data.get("DataType", "0x0007"), 0x0007)
        data_type = DATA_TYPE_BY_CODE.get(data_type_code, "UNSIGNED32")
        entries.append({
            "index": index,
            "subindex": subindex,
            "name": data.get("ParameterName", f"{index:04X}:{subindex:02X}"),
            "object_type": object_type,
            "data_type": data_type,
            "access": data.get("AccessType", "rw"),
            "default": data.get("DefaultValue", ""),
            "pdo_mapping": bool(_eds_int(data.get("PDOMapping", "0"), 0)),
            "description": data.get("Description", ""),
        })
    return normalize_project({"name": device["device_name"], "device": device, "entries": entries})


def import_eds_payload(payload: dict[str, Any]) -> dict[str, Any]:
    text = payload.get("text") if isinstance(payload, dict) else ""
    return import_eds_text(str(text or ""))


def _q(name: str, namespace: str = XDD_NS) -> str:
    return f"{{{namespace}}}{name}"


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _find_child_text(parent: ET.Element | None, names: Iterable[str], default: str = "") -> str:
    if parent is None:
        return default
    wanted = {name.lower() for name in names}
    for child in parent.iter():
        if _local_name(child.tag).lower() in wanted and child.text:
            return _clean_text(child.text, 256)
    return default


def _set_text(parent: ET.Element, name: str, value: Any, namespace: str = XDD_NS) -> ET.Element:
    child = ET.SubElement(parent, _q(name, namespace))
    child.text = str(value)
    return child


def _indent_xml(elem: ET.Element, level: int = 0) -> None:
    spaces = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = spaces + "  "
        for child in elem:
            _indent_xml(child, level + 1)
        if not child.tail or not child.tail.strip():  # type: ignore[possibly-used-before-assignment]
            child.tail = spaces  # type: ignore[possibly-used-before-assignment]
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = spaces


def _entry_to_xdd_parameter(parent: ET.Element, entry: dict[str, Any]) -> None:
    parameter = ET.SubElement(parent, _q("parameter"), {
        "uniqueID": f"UID_PARAM_{entry['index']:04X}_{entry['subindex']:02X}",
        "access": XDD_ACCESS.get(entry.get("access", "rw"), "readWrite"),
    })
    label = ET.SubElement(parameter, _q("label"), {"lang": "en"})
    label.text = entry.get("name") or entry.get("key")
    if entry.get("description"):
        description = ET.SubElement(parameter, _q("description"), {"lang": "en"})
        description.text = entry.get("description")
    ET.SubElement(parameter, _q(XDD_TYPE_TAGS.get(entry.get("data_type", "UNSIGNED32"), "UDINT")))
    ET.SubElement(parameter, _q("defaultValue"), {"value": str(entry.get("default", "0"))})
    for key, value in {
        "CANopen_index": _hexstr(entry["index"]),
        "CANopen_subindex": f"0x{entry['subindex']:02X}",
        "CANopen_objectType": entry.get("object_type", "VAR"),
        "CANopen_dataType": entry.get("data_type", "UNSIGNED32"),
        "PDOMapping": entry.get("pdo_mapping", "none"),
        "bitLength": entry.get("bit_length") or entry.get("storage_bits"),
    }.items():
        ET.SubElement(parameter, _q("property"), {"name": key, "value": str(value)})


def export_xdd(project_or_raw: dict[str, Any], *, configured: bool = False) -> str:
    """Export a clean-room XDD/XDC-like XML project description.

    The structure follows the public CiA 311 / CANopenNode documentation shape
    at a practical level, while using explicit ``pincfg`` metadata for fields
    that must round-trip inside Pin Configurator without copying any upstream
    CANopenEditor source implementation.
    """

    project = _ensure_project(project_or_raw)
    device = project["device"]
    root = ET.Element(_q("ISO15745ProfileContainer"), {_q("schemaLocation", XSI_NS): "http://www.canopen.org/xml/1.1 CANopen.xsd"})
    profile = ET.SubElement(root, _q("ISO15745Profile"))
    header = ET.SubElement(profile, _q("ProfileHeader"))
    _set_text(header, "ProfileIdentification", "CANopen device profile")
    _set_text(header, "ProfileRevision", "1.1")
    _set_text(header, "ProfileName", project["name"])
    _set_text(header, "ProfileSource", "Pin Configurator clean-room CANopen editor")

    body = ET.SubElement(profile, _q("ProfileBody"), {
        _q("type", XSI_NS): "ProfileBody_Device_CANopen",
        "fileName": f"{project['identifier']}.{'xdc' if configured else 'xdd'}",
        "fileCreator": "Pin Configurator",
        "fileVersion": "1",
    })
    identity = ET.SubElement(body, _q("DeviceIdentity"))
    _set_text(identity, "vendorName", device["vendor_name"])
    _set_text(identity, "vendorID", _hexstr(device["vendor_number"], 8))
    _set_text(identity, "productName", device["product_name"])
    _set_text(identity, "productCode", _hexstr(device["product_number"], 8))
    _set_text(identity, "revisionNumber", _hexstr(device["revision_number"], 8))
    _set_text(identity, "serialNumber", _hexstr(device["serial_number"], 8))

    if configured:
        commissioning = ET.SubElement(body, _q("DeviceCommissioning"))
        _set_text(commissioning, "NodeID", device["node_id"])
        _set_text(commissioning, "Baudrate", device["bitrate"])
        _set_text(commissioning, "NodeName", device["name"])

    app = ET.SubElement(body, _q("ApplicationProcess"))
    parameter_list = ET.SubElement(app, _q("parameterList"))
    for entry in object_dictionary(project, include_pdo=True):
        _entry_to_xdd_parameter(parameter_list, entry)

    pdo_list = ET.SubElement(app, _q("pdoList", PINCFG_NS))
    for pdo in project.get("pdos", []):
        pdo_node = ET.SubElement(pdo_list, _q("pdo", PINCFG_NS), {
            "direction": pdo["direction"],
            "number": str(pdo["number"]),
            "name": pdo["name"],
            "enabled": "1" if pdo.get("enabled", True) else "0",
            "cobId": _hexstr(pdo["cob_id"], 8),
            "transmissionType": str(pdo["transmission_type"]),
            "eventTimerMs": str(pdo["event_timer_ms"]),
            "inhibitTime100us": str(pdo["inhibit_time_100us"]),
        })
        for item in pdo.get("mappings", []):
            ET.SubElement(pdo_node, _q("map", PINCFG_NS), {
                "index": _hexstr(item["index"]),
                "subIndex": f"0x{item['subindex']:02X}",
                "bits": str(item["bit_length"]),
                "name": item.get("name", ""),
            })

    _indent_xml(root)
    return "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n" + ET.tostring(root, encoding="unicode") + "\n"


def export_xdc(project_or_raw: dict[str, Any]) -> str:
    return export_xdd(project_or_raw, configured=True)


def _parse_xdd_parameter(parameter: ET.Element) -> dict[str, Any] | None:
    props = {child.attrib.get("name", ""): child.attrib.get("value", "") for child in parameter.iter() if _local_name(child.tag) == "property"}
    uid = parameter.attrib.get("uniqueID", "")
    match = re.search(r"([0-9A-Fa-f]{4})[_:]?([0-9A-Fa-f]{2})?$", uid)
    index_raw = props.get("CANopen_index") or (f"0x{match.group(1)}" if match else "")
    if not index_raw:
        return None
    sub_raw = props.get("CANopen_subindex") or (f"0x{match.group(2)}" if match and match.group(2) else "0")
    type_tag = "UDINT"
    for child in parameter:
        local = _local_name(child.tag).upper()
        if local in DATA_TYPE_BY_XDD_TAG:
            type_tag = local
            break
    default = ""
    for child in parameter.iter():
        if _local_name(child.tag) == "defaultValue":
            default = child.attrib.get("value", child.text or "")
            break
    label = _find_child_text(parameter, ["label"], "") or f"{_eds_int(index_raw):04X}:{_eds_int(sub_raw):02X}"
    return {
        "index": index_raw,
        "subindex": sub_raw,
        "name": label,
        "object_type": props.get("CANopen_objectType", "VAR"),
        "data_type": props.get("CANopen_dataType") or DATA_TYPE_BY_XDD_TAG.get(type_tag, "UNSIGNED32"),
        "access": ACCESS_BY_XDD.get(parameter.attrib.get("access", "readWrite"), "rw"),
        "default": default,
        "pdo_mapping": props.get("PDOMapping", "none"),
        "description": _find_child_text(parameter, ["description"], ""),
    }


def import_xdd_text(text: str) -> dict[str, Any]:
    if any(ord(char) < 32 and char not in "\r\n\t" for char in text):
        raise ValueError("Control characters are not allowed")
    root = ET.fromstring(text)
    identity = next((el for el in root.iter() if _local_name(el.tag) == "DeviceIdentity"), None)
    commissioning = next((el for el in root.iter() if _local_name(el.tag) == "DeviceCommissioning"), None)
    device = {
        "device_name": _find_child_text(identity, ["productName", "productCode"], "Imported XDD CANopen Node"),
        "vendor_name": _find_child_text(identity, ["vendorName"], ""),
        "vendor_number": _find_child_text(identity, ["vendorID", "vendorNumber"], "0"),
        "product_name": _find_child_text(identity, ["productName"], ""),
        "product_number": _find_child_text(identity, ["productCode", "productNumber"], "0"),
        "revision_number": _find_child_text(identity, ["revisionNumber"], "0"),
        "serial_number": _find_child_text(identity, ["serialNumber"], "0"),
        "node_id": _find_child_text(commissioning, ["NodeID", "nodeID"], "1"),
        "bitrate": _find_child_text(commissioning, ["Baudrate", "bitrate"], "500000"),
    }
    entries: list[dict[str, Any]] = []
    for parameter in root.iter():
        if _local_name(parameter.tag) != "parameter":
            continue
        item = _parse_xdd_parameter(parameter)
        if item is not None:
            entries.append(item)
    pdos: list[dict[str, Any]] = []
    for pdo_node in root.iter():
        if _local_name(pdo_node.tag) != "pdo":
            continue
        maps = []
        for map_node in pdo_node:
            if _local_name(map_node.tag) != "map":
                continue
            maps.append({
                "index": map_node.attrib.get("index", "0x2000"),
                "subindex": map_node.attrib.get("subIndex", "0"),
                "bit_length": map_node.attrib.get("bits", "32"),
            })
        pdos.append({
            "direction": pdo_node.attrib.get("direction", "tx"),
            "number": pdo_node.attrib.get("number", "1"),
            "name": pdo_node.attrib.get("name", "PDO"),
            "enabled": pdo_node.attrib.get("enabled", "1") != "0",
            "cob_id": pdo_node.attrib.get("cobId", "0x180"),
            "transmission_type": pdo_node.attrib.get("transmissionType", "254"),
            "event_timer_ms": pdo_node.attrib.get("eventTimerMs", "0"),
            "inhibit_time_100us": pdo_node.attrib.get("inhibitTime100us", "0"),
            "mappings": maps,
        })
    return normalize_project({"name": device["device_name"], "device": device, "entries": entries, "pdos": pdos})


def import_xdd_payload(payload: dict[str, Any]) -> dict[str, Any]:
    text = payload.get("text") if isinstance(payload, dict) else ""
    return import_xdd_text(str(text or ""))


def import_any_payload(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("text") if isinstance(payload, dict) else "")
    return import_xdd_text(text) if text.lstrip().startswith("<") else import_eds_text(text)


def apply_profile_template(project_or_raw: dict[str, Any], profile_id: str | None = None) -> dict[str, Any]:
    profile_id = _clean_token(profile_id or project_or_raw.get("profile_template") or "communication-minimal", "profile_template", 64)
    if profile_id not in PROFILE_TEMPLATES:
        raise ValueError(f"Unknown CANopen profile template: {profile_id}")
    project = normalize_project(project_or_raw)
    existing = {(entry["index"], entry["subindex"]) for entry in project["entries"]}
    for item in PROFILE_TEMPLATES[profile_id]["entries"]:
        normalized = _normalize_entry(item)
        if (normalized["index"], normalized["subindex"]) not in existing:
            project["entries"].append(normalized)
            existing.add((normalized["index"], normalized["subindex"]))
    project["entries"] = sorted(project["entries"], key=lambda entry: (entry["index"], entry["subindex"]))[:MAX_OBJECTS]
    project["applied_profile_template"] = profile_id
    project["validation"] = validate_project(project)
    return project


def normalize_network(payload: dict[str, Any]) -> dict[str, Any]:
    raw_network = payload.get("network") if isinstance(payload.get("network"), dict) else payload
    devices_raw = raw_network.get("devices") if isinstance(raw_network, dict) else None
    devices = [normalize_project(item) for item in devices_raw if isinstance(item, dict)] if isinstance(devices_raw, list) else [normalize_project(payload)]
    return {
        "schema_version": 1,
        "name": _clean_text(raw_network.get("name") if isinstance(raw_network, dict) else "CANopen network", 80) or "CANopen network",
        "devices": devices[:127],
    }


def network_pdo_report(payload: dict[str, Any]) -> str:
    network = normalize_network(payload)
    lines = [f"# CANopen network PDO report: {network['name']}", "", "| Node | Device | Bitrate | TPDOs | RPDOs | Issues |", "|---:|---|---:|---:|---:|---:|"]
    for device_project in network["devices"]:
        validation = device_project.get("validation") or validate_project(device_project)
        tx = len([pdo for pdo in device_project["pdos"] if pdo["direction"] == "tx"])
        rx = len([pdo for pdo in device_project["pdos"] if pdo["direction"] == "rx"])
        lines.append(f"| {device_project['device']['node_id']} | {device_project['name']} | {device_project['device']['bitrate']} | {tx} | {rx} | {len(validation['errors'])}/{len(validation['warnings'])} |")
    lines.append("")
    for device_project in network["devices"]:
        lines.append(f"## Node {device_project['device']['node_id']} - {device_project['name']}")
        lines.append("")
        lines.append("| PDO | COB-ID | Direction | Bytes | Mapped objects |")
        lines.append("|---|---:|---|---:|---|")
        for pdo in device_project["pdos"]:
            mapped = ", ".join(mapping["key"] for mapping in pdo.get("mappings", [])) or "-"
            lines.append(f"| {pdo['name']} | `{pdo['cob_id_hex']}` | {pdo['direction'].upper()} | {pdo['total_bytes']} | {mapped} |")
        lines.append("")
    return "\n".join(lines)


def generate_markdown_documentation(project_or_raw: dict[str, Any]) -> str:
    project = _ensure_project(project_or_raw)
    lines = [f"# CANopen Object Dictionary: {project['name']}", "", "## Device", ""]
    for label, value in [
        ("Node-ID", project["device"]["node_id"]),
        ("Bitrate", f"{project['device']['bitrate']} bit/s"),
        ("Vendor", project["device"]["vendor_name"]),
        ("Product", project["device"]["product_name"]),
        ("Profile", project["device"]["profile_name"]),
    ]:
        lines.append(f"- {label}: {value}")
    lines.extend(["", "## Object dictionary", "", "| Index | Sub | Name | Type | Access | PDO | Default |", "|---:|---:|---|---|---|---|---|"])
    for entry in object_dictionary(project, include_pdo=True):
        lines.append(f"| `{entry['index_hex']}` | `{entry['subindex_hex']}` | {entry['name']} | {entry['data_type']} | {entry['access']} | {entry['pdo_mapping']} | `{entry['default']}` |")
    lines.extend(["", "## PDO summary", "", pdo_report(project)])
    return "\n".join(lines).rstrip() + "\n"


def export_dcf(project_or_raw: dict[str, Any]) -> str:
    return export_eds(project_or_raw, dcf=True)


def pdo_report(project_or_raw: dict[str, Any]) -> str:
    project = _ensure_project(project_or_raw)
    lines = [f"# CANopen PDO report: {project['name']}", "", f"Node-ID: {project['device']['node_id']}  ", f"Bitrate: {project['device']['bitrate']} bit/s", ""]
    for pdo in project["pdos"]:
        lines.append(f"## {pdo['name']} ({pdo['direction'].upper()}PDO{pdo['number']})")
        lines.append("")
        lines.append(f"- COB-ID: `{pdo['cob_id_hex']}`")
        lines.append(f"- Transmission type: `{pdo['transmission_type']}`")
        lines.append(f"- Payload: `{pdo['total_bits']} bits / {pdo['total_bytes']} bytes`")
        lines.append("")
        lines.append("| Object | Name | Bits |")
        lines.append("|---|---:|---:|")
        for mapping in pdo["mappings"]:
            lines.append(f"| `{mapping['key']}` | {mapping['name']} | {mapping['bit_length']} |")
        lines.append("")
    validation = project.get("validation") or validate_project(project)
    lines.append("## Validation")
    lines.append("")
    if validation["errors"]:
        lines.extend(f"- ERROR: {item}" for item in validation["errors"])
    if validation["warnings"]:
        lines.extend(f"- WARNING: {item}" for item in validation["warnings"])
    if not validation["errors"] and not validation["warnings"]:
        lines.append("- No blocking issues found by static validation.")
    return "\n".join(lines) + "\n"


def generate_sdo_init_script(project_or_raw: dict[str, Any]) -> str:
    project = _ensure_project(project_or_raw)
    device = project["device"]
    writes: list[tuple[int, int, str, str]] = []
    writes.append((0x1017, 0, str(device["heartbeat_ms"]), "producer heartbeat time"))
    if device.get("sync_period_us"):
        writes.append((0x1006, 0, str(device["sync_period_us"]), "communication cycle period"))
    for pdo in project["pdos"]:
        comm = _pdo_comm_index(pdo)
        mapping_index = _pdo_map_index(pdo)
        writes.append((mapping_index, 0, "0", f"disable {pdo['name']} mapping before edit"))
        for idx, mapping in enumerate(pdo["mappings"], 1):
            writes.append((mapping_index, idx, str(_pdo_mapping_value(mapping)), f"map {mapping['key']}"))
        writes.append((mapping_index, 0, str(len(pdo["mappings"])), f"enable {pdo['name']} mapping count"))
        writes.append((comm, 1, str(pdo["cob_id"]), f"{pdo['name']} COB-ID"))
        writes.append((comm, 2, str(pdo["transmission_type"]), f"{pdo['name']} transmission type"))
        if pdo["inhibit_time_100us"]:
            writes.append((comm, 3, str(pdo["inhibit_time_100us"]), f"{pdo['name']} inhibit time"))
        if pdo["event_timer_ms"]:
            writes.append((comm, 5, str(pdo["event_timer_ms"]), f"{pdo['name']} event timer"))
    lines = [
        "#!/usr/bin/env python3",
        '"""Apply generated CANopen SDO startup values with python-canopen."""',
        "import argparse",
        "import canopen",
        "",
        "def main():",
        "    parser = argparse.ArgumentParser()",
        f"    parser.add_argument('--channel', default='can0')",
        f"    parser.add_argument('--bustype', default='socketcan')",
        f"    parser.add_argument('--node-id', type=int, default={device['node_id']})",
        "    parser.add_argument('--eds', default='device.eds')",
        "    args = parser.parse_args()",
        "    network = canopen.Network()",
        f"    network.connect(channel=args.channel, bustype=args.bustype, bitrate={device['bitrate']})",
        "    node = canopen.RemoteNode(args.node_id, args.eds)",
        "    network.add_node(node)",
        "    try:",
    ]
    for index, subindex, value, comment in writes:
        lines.append(f"        # {comment}")
        lines.append(f"        node.sdo.download(0x{index:04X}, 0x{subindex:02X}, int({value!r}, 0).to_bytes(4, 'little'))")
    lines.extend([
        "    finally:",
        "        network.disconnect()",
        "",
        "if __name__ == '__main__':",
        "    main()",
        "",
    ])
    return "\n".join(lines)


def generate_canopennode_snapshot(project_or_raw: dict[str, Any]) -> dict[str, str]:
    project = _ensure_project(project_or_raw)
    guard = f"{project['identifier'].upper()}_OD_SNAPSHOT_H"
    entries = object_dictionary(project, include_pdo=True)
    h_lines = [
        "/* Generated by Pin Configurator CANopen Editor. */",
        "#pragma once",
        "#include <stdint.h>",
        "#include <stdbool.h>",
        "",
        "typedef struct {",
        "    uint16_t index;",
        "    uint8_t subindex;",
        "    const char *name;",
        "    const char *data_type;",
        "    const char *access;",
        "    const char *default_value;",
        "    bool rpdo;",
        "    bool tpdo;",
        "} pincfg_canopen_od_entry_t;",
        "",
        f"extern const pincfg_canopen_od_entry_t {project['identifier']}_od_entries[];",
        f"extern const unsigned {project['identifier']}_od_entry_count;",
        "",
    ]
    c_lines = [
        "/* Generated by Pin Configurator CANopen Editor.",
        " * This is a readable OD snapshot for firmware integration review.",
        " * Use CANopenEditor/CanOpenNode generators when you need exact stack-specific OD.c/OD.h layout.",
        " */",
        f"#include \"{project['identifier']}_od_snapshot.h\"",
        "",
        f"const pincfg_canopen_od_entry_t {project['identifier']}_od_entries[] = {{",
    ]
    for entry in entries:
        rpdo = entry["pdo_mapping"] in {"rpdo", "both"}
        tpdo = entry["pdo_mapping"] in {"tpdo", "both"}
        name = entry["name"].replace('"', '\\"')
        default = str(entry["default"]).replace('"', '\\"')
        c_lines.append(f"    {{0x{entry['index']:04X}, 0x{entry['subindex']:02X}, \"{name}\", \"{entry['data_type']}\", \"{entry['access']}\", \"{default}\", {str(rpdo).lower()}, {str(tpdo).lower()}}},")
    c_lines.extend(["};", "", f"const unsigned {project['identifier']}_od_entry_count = sizeof({project['identifier']}_od_entries) / sizeof({project['identifier']}_od_entries[0]);", ""])
    return {
        f"canopennode/{project['identifier']}_od_snapshot.h": "\n".join(h_lines),
        f"canopennode/{project['identifier']}_od_snapshot.c": "\n".join(c_lines),
        "canopennode/README_CANopenNode_export.md": f"""# CANopenNode clean-room export notes

This bundle intentionally does not copy the upstream CANopenEditor C# generator.
It emits a review-friendly OD snapshot and machine-readable project JSON so a
project can be checked into firmware and then, if needed, regenerated with the
official CANopenEditor/CANopenNode generator for exact stack-specific `OD.c` and
`OD.h` layout.

Generated helper files:

- `{project['identifier']}_od_snapshot.h`
- `{project['identifier']}_od_snapshot.c`
- `../project/canopen_project.json`
- `../xdd/device.xdd`

Use this path for embedded bring-up reviews, CI diffs, and Zephyr/CANopenNode
starter integration before final stack-specific generation.
""",
    }


def generate_zephyr_starter(project_or_raw: dict[str, Any]) -> dict[str, str]:
    project = _ensure_project(project_or_raw)
    device = project["device"]
    return {
        "zephyr_canopen/README.md": f"""# Zephyr CANopenNode starter notes\n\nThis folder is generated from the Pin Configurator CANopen Editor. Zephyr's CANopenNode sample keeps its object dictionary under `samples/modules/canopennode/objdict`; copy `../eds/device.eds` and the OD snapshot into the appropriate object-dictionary workflow for your Zephyr tree.\n\nSuggested build exploration:\n\n```sh\nwest update\nwest build -b <board> samples/modules/canopennode -- -DCONF_FILE=prj_no_storage.conf\n```\n\nGenerated defaults:\n\n- Node-ID: {device['node_id']}\n- Bitrate: {device['bitrate']} bit/s\n- Heartbeat: {device['heartbeat_ms']} ms\n""",
        "zephyr_canopen/prj_canopen_overlay.conf": f"""# Generated CANopen starter values. Verify against your Zephyr/CANopenNode module revision.\nCONFIG_CAN=y\nCONFIG_CANOPENNODE=y\nCONFIG_CANOPEN_NODE_ID={device['node_id']}\nCONFIG_CANOPEN_SYNC_THREAD=y\n""",
        "zephyr_canopen/host_sdo_init.py": generate_sdo_init_script(project),
    }


def generate_artifacts(project_or_raw: dict[str, Any]) -> dict[str, str]:
    project = normalize_project(project_or_raw)
    files: dict[str, str] = {
        "README.md": generate_bundle_readme(project),
        "project/canopen_project.json": json.dumps(project, indent=2, sort_keys=True),
        "eds/device.eds": export_eds(project),
        "dcf/device.dcf": export_dcf(project),
        "xdd/device.xdd": export_xdd(project),
        "xdc/device.xdc": export_xdc(project),
        "reports/pdo_report.md": pdo_report(project),
        "reports/network_pdo_report.md": network_pdo_report({"network": {"name": f"{project['name']} single-node network", "devices": [project]}}),
        "docs/object_dictionary.md": generate_markdown_documentation(project),
        "scripts/sdo_init.py": generate_sdo_init_script(project),
    }
    files.update(generate_canopennode_snapshot(project))
    files.update(generate_zephyr_starter(project))
    return files


def generate_bundle_readme(project: dict[str, Any]) -> str:
    validation = project.get("validation") or validate_project(project)
    return f"""# CANopen editor bundle: {project['name']}\n\nGenerated by Pin Configurator CANopen Editor.\n\n## Device\n\n- Node-ID: {project['device']['node_id']}\n- Bitrate: {project['device']['bitrate']} bit/s\n- Profile: {project['device']['profile_name']}\n- Objects: {validation['object_count']}\n- PDOs: {validation['pdo_count']}\n\n## Files\n\n- `eds/device.eds` - Electronic Data Sheet style export\n- `dcf/device.dcf` - Device Configuration File style export with node commissioning values\n- `reports/pdo_report.md` - PDO payload summary and static warnings\n- `scripts/sdo_init.py` - python-canopen SDO startup sequence\n- `canopennode/*_od_snapshot.*` - readable C snapshot for firmware review\n- `zephyr_canopen/` - Zephyr CANopenNode starter notes\n\n## Validation\n\nErrors: {len(validation['errors'])}\nWarnings: {len(validation['warnings'])}\n"""


def write_bundle_zip(project_or_raw: dict[str, Any], output_path: str | Path | None = None) -> Path:
    files = generate_artifacts(project_or_raw)
    if output_path is None:
        output_path = Path(tempfile.gettempdir()) / "canopen-editor-bundle.zip"
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in sorted(files.items()):
            zf.writestr(name, content)
    return path


def optimal_layout_model() -> dict[str, Any]:
    return {
        "principle": "Three-pane dense engineering layout: network/OD navigation left, object/PDO editor center, validation/export/live-sequence right.",
        "panes": [
            {"id": "left", "name": "Network + OD tree", "width": "260-320px", "purpose": "Node identity, imported EDS files, object-dictionary ranges, profile wizard, search filters."},
            {"id": "center", "name": "Object dictionary + PDO map", "width": "fluid", "purpose": "Spreadsheet-like OD table, selected object detail drawer, and visual RPDO/TPDO byte packing."},
            {"id": "right", "name": "Validation + generated outputs", "width": "300-360px", "purpose": "Errors/warnings, NMT/heartbeat/SYNC summary, EDS/DCF/CANopenNode/Zephyr exports and SDO init sequence."},
        ],
        "tabs": ["OD", "PDO mapping", "NMT/heartbeat", "EDS/DCF", "Generated code"],
        "why": [
            "OD editing needs fast index-range navigation and spreadsheet density.",
            "PDO mapping is a byte-budget task, so payload occupancy must be visible next to mapped objects.",
            "EDS/DCF export and SDO startup order need validation visibility before users apply configuration to hardware.",
        ],
    }


def capabilities() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "data_types": DATA_TYPES,
        "access_types": sorted(ACCESS_TYPES),
        "pdo_mapping": sorted(PDO_MAPPING_VALUES),
        "object_types": OBJECT_TYPES,
        "object_ranges": OBJECT_RANGES,
        "device_profiles": DEVICE_PROFILES,
        "profile_templates": PROFILE_TEMPLATES,
        "bitrates": BITRATES,
        "max_pdo_bits_classic": MAX_PDO_BITS_CLASSIC,
        "layout": optimal_layout_model(),
        "formats": ["eds", "dcf", "xdd", "xdc", "markdown", "canopennode-snapshot", "network-pdo-report"],
    }


def checksum_artifacts(files: dict[str, str]) -> dict[str, str]:
    return {name: sha256(content.encode("utf-8")).hexdigest() for name, content in files.items()}
