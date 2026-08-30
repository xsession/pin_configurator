"""Zephyr-backed catalog of supported MCU boards, sensor bindings, and displays."""

from __future__ import annotations

import os
import pathlib
import re
from typing import Iterable

import yaml


_HERE = pathlib.Path(__file__).resolve().parent
_CATALOG_CACHE: dict[str, dict] = {}


def _valid_zephyr_root(path: pathlib.Path) -> bool:
    return (
        path.is_dir()
        and (path / "boards").is_dir()
        and (path / "dts" / "bindings").is_dir()
    )


def _candidate_roots(preferred: str | os.PathLike[str] | None = None) -> Iterable[pathlib.Path]:
    seen: set[str] = set()

    def emit(path: pathlib.Path | None):
        if path is None:
            return
        resolved = str(path.expanduser().resolve(strict=False))
        if resolved in seen:
            return
        seen.add(resolved)
        yield pathlib.Path(resolved)

    if preferred:
        yield from emit(pathlib.Path(preferred))

    env_root = os.environ.get("ZEPHYR_BASE")
    if env_root:
        yield from emit(pathlib.Path(env_root))

    for parent in [_HERE, *_HERE.parents]:
        for candidate in (
            parent / "zephyr",
            parent / "locator_base" / "zephyr",
            parent / "WORK" / "codelayer" / "locator_base" / "zephyr",
            parent / "codelayer" / "locator_base" / "zephyr",
        ):
            yield from emit(candidate)


def detect_zephyr_root(preferred: str | os.PathLike[str] | None = None) -> pathlib.Path:
    if preferred:
        preferred_path = pathlib.Path(preferred).expanduser().resolve(strict=False)
        if _valid_zephyr_root(preferred_path):
            return preferred_path
        raise FileNotFoundError(
            f"Unable to locate a Zephyr tree at {preferred_path}. Provide a valid zephyr_root or set ZEPHYR_BASE."
        )

    for candidate in _candidate_roots(preferred):
        if _valid_zephyr_root(candidate):
            return candidate
    raise FileNotFoundError(
        "Unable to locate a Zephyr tree. Provide zephyr_root explicitly or set ZEPHYR_BASE."
    )


def _load_yaml(path: pathlib.Path) -> dict:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def _slug(value: str, fallback: str) -> str:
    raw = (value or "").strip().lower() or fallback
    cleaned = [char if char.isalnum() else "_" for char in raw]
    collapsed = "".join(cleaned).strip("_") or fallback
    while "__" in collapsed:
        collapsed = collapsed.replace("__", "_")
    return collapsed


def _flatten_soc_variants(entries: list[dict], prefix: str = "") -> list[str]:
    flattened = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        full_name = f"{prefix}/{name}" if prefix and name else (name or prefix)
        if full_name:
            flattened.append(full_name)
        flattened.extend(_flatten_soc_variants(entry.get("variants") or [], full_name))
    return flattened


def _binding_buses(data: dict, path: pathlib.Path) -> list[str]:
    buses = set()

    def walk_include(value):
        if isinstance(value, str):
            token = value.lower()
            if "i2c" in token:
                buses.add("i2c")
            if "spi" in token:
                buses.add("spi")
            if "uart" in token:
                buses.add("uart")
            if "can" in token:
                buses.add("can")
            if "gpio" in token:
                buses.add("gpio")
        elif isinstance(value, list):
            for item in value:
                walk_include(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk_include(item)

    walk_include(data.get("include"))

    file_name = path.name.lower()
    for bus in ("i2c", "spi", "uart", "can", "gpio"):
        if f"-{bus}" in file_name or f"_{bus}" in file_name:
            buses.add(bus)
    return sorted(buses)


def _binding_properties(data: dict) -> list[dict]:
    props = []
    properties = data.get("properties") if isinstance(data.get("properties"), dict) else {}
    for key, meta in properties.items():
        if not isinstance(meta, dict):
            continue
        props.append({
            "name": str(key),
            "type": str(meta.get("type") or meta.get("specifier-space") or "mixed"),
            "required": bool(meta.get("required", False)),
            "default": meta.get("default"),
            "enum": meta.get("enum") if isinstance(meta.get("enum"), list) else [],
            "description": str(meta.get("description") or "").strip(),
        })
    return sorted(props, key=lambda item: item["name"])


def _property_int(meta: dict) -> int | None:
    if not isinstance(meta, dict):
        return None

    for key in ("const", "default"):
        value = meta.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and int(value) > 0:
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            parsed = int(value.strip())
            if parsed > 0:
                return parsed

    enum_values = meta.get("enum") if isinstance(meta.get("enum"), list) else []
    if len(enum_values) == 1:
        value = enum_values[0]
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)) and int(value) > 0:
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            parsed = int(value.strip())
            if parsed > 0:
                return parsed

    return None


def _binding_resolution(data: dict, path: pathlib.Path) -> dict[str, int] | None:
    properties = data.get("properties") if isinstance(data.get("properties"), dict) else {}
    width = None
    height = None

    for key in ("x-resolution", "width", "horizontal-resolution"):
        if key in properties:
            width = _property_int(properties.get(key))
            if width:
                break

    for key in ("y-resolution", "height", "vertical-resolution"):
        if key in properties:
            height = _property_int(properties.get(key))
            if height:
                break

    if not width or not height:
        search_text = " ".join([
            str(data.get("title") or ""),
            str(data.get("description") or ""),
            str(data.get("compatible") or ""),
            path.stem,
        ])
        match = re.search(r"(\d{2,5})\s*(?:x|×|by)\s*(\d{2,5})", search_text, re.IGNORECASE)
        if match:
            width = width or int(match.group(1))
            height = height or int(match.group(2))

    if width and height:
        return {"width": width, "height": height}
    return None


def build_mcu_catalog(zephyr_root: pathlib.Path) -> list[dict]:
    boards_root = zephyr_root / "boards"
    items = []
    for board_file in boards_root.rglob("board.yml"):
        data = _load_yaml(board_file)
        board = data.get("board") if isinstance(data.get("board"), dict) else {}
        name = str(board.get("name") or "").strip()
        if not name:
            continue
        items.append({
            "key": f"mcu:{name}",
            "kind": "mcu",
            "name": name,
            "label": str(board.get("full_name") or name),
            "vendor": str(board.get("vendor") or ""),
            "socs": _flatten_soc_variants(board.get("socs") or []),
            "board_path": str(board_file.relative_to(zephyr_root).as_posix()),
            "directory": str(board_file.parent.relative_to(zephyr_root).as_posix()),
            "parameters": {
                "vendor": str(board.get("vendor") or ""),
                "full_name": str(board.get("full_name") or name),
                "socs": _flatten_soc_variants(board.get("socs") or []),
            },
        })
    return sorted(items, key=lambda item: (item["vendor"], item["label"], item["name"]))


def build_sensor_catalog(zephyr_root: pathlib.Path) -> list[dict]:
    sensors_root = zephyr_root / "dts" / "bindings" / "sensor"
    merged: dict[str, dict] = {}

    for binding_file in sensors_root.rglob("*.yaml"):
        data = _load_yaml(binding_file)
        compatible = str(data.get("compatible") or "").strip()
        if not compatible:
            continue

        item = merged.setdefault(compatible, {
            "key": f"sensor:{compatible}",
            "kind": "sensor",
            "name": compatible.split(",", 1)[-1].upper(),
            "label": str(data.get("title") or compatible),
            "vendor": compatible.split(",", 1)[0],
            "compatible": compatible,
            "buses": [],
            "properties": [],
            "binding_paths": [],
            "description": "",
            "parameters": {},
        })

        for bus in _binding_buses(data, binding_file):
            if bus not in item["buses"]:
                item["buses"].append(bus)

        existing_props = {entry["name"]: entry for entry in item["properties"]}
        for prop in _binding_properties(data):
            existing_props.setdefault(prop["name"], prop)
        item["properties"] = sorted(existing_props.values(), key=lambda entry: entry["name"])

        rel_path = str(binding_file.relative_to(zephyr_root).as_posix())
        if rel_path not in item["binding_paths"]:
            item["binding_paths"].append(rel_path)

        if not item["description"]:
            item["description"] = str(data.get("description") or "").strip()

        item["parameters"] = {
            "compatible": compatible,
            "buses": sorted(item["buses"]),
            "properties": item["properties"],
        }

    return sorted(merged.values(), key=lambda item: (item["vendor"], item["label"], item["compatible"]))


def build_display_catalog(zephyr_root: pathlib.Path) -> list[dict]:
    displays_root = zephyr_root / "dts" / "bindings" / "display"
    if not displays_root.is_dir():
        return []

    merged: dict[str, dict] = {}
    for binding_file in displays_root.rglob("*.yaml"):
        data = _load_yaml(binding_file)
        compatible = str(data.get("compatible") or "").strip()
        if not compatible:
            continue

        item = merged.setdefault(compatible, {
            "key": f"display:{compatible}",
            "kind": "display",
            "name": compatible.split(",", 1)[-1].upper(),
            "label": str(data.get("title") or compatible),
            "vendor": compatible.split(",", 1)[0],
            "compatible": compatible,
            "buses": [],
            "properties": [],
            "binding_paths": [],
            "description": "",
            "display": {},
            "parameters": {},
        })

        for bus in _binding_buses(data, binding_file):
            if bus not in item["buses"]:
                item["buses"].append(bus)

        existing_props = {entry["name"]: entry for entry in item["properties"]}
        for prop in _binding_properties(data):
            existing_props.setdefault(prop["name"], prop)
        item["properties"] = sorted(existing_props.values(), key=lambda entry: entry["name"])

        rel_path = str(binding_file.relative_to(zephyr_root).as_posix())
        if rel_path not in item["binding_paths"]:
            item["binding_paths"].append(rel_path)

        if not item["description"]:
            item["description"] = str(data.get("description") or "").strip()

        resolution = _binding_resolution(data, binding_file)
        if resolution and not item["display"]:
            item["display"] = {
                "label": str(data.get("title") or compatible),
                "width": resolution["width"],
                "height": resolution["height"],
            }

        item["parameters"] = {
            "compatible": compatible,
            "buses": sorted(item["buses"]),
            "properties": item["properties"],
            "display": item["display"],
        }

    return sorted(merged.values(), key=lambda item: (item["vendor"], item["label"], item["compatible"]))


def load_zephyr_catalog(preferred_root: str | os.PathLike[str] | None = None, refresh: bool = False) -> dict:
    """Load the Zephyr catalog from a local tree, with a packaged 4.4 fallback.

    Passing ``preferred_root`` is strict and still reports an error when the
    requested tree is missing. Omitting it now returns the packaged Zephyr 4.4
    MCU/sensor/display database when no local tree is discoverable, so the UI
    remains useful immediately after unpacking the project.
    """
    try:
        zephyr_root = detect_zephyr_root(preferred_root)
    except FileNotFoundError:
        if preferred_root:
            raise
        from .zephyr44_database import load_packaged_database

        cache_key = "packaged:zephyr-4.4"
        if not refresh and cache_key in _CATALOG_CACHE:
            return _CATALOG_CACHE[cache_key]
        catalog = load_packaged_database()
        _CATALOG_CACHE[cache_key] = catalog
        return catalog

    cache_key = str(zephyr_root)
    if not refresh and cache_key in _CATALOG_CACHE:
        return _CATALOG_CACHE[cache_key]

    mcus = build_mcu_catalog(zephyr_root)
    sensors = build_sensor_catalog(zephyr_root)
    displays = build_display_catalog(zephyr_root)
    try:
        from .zephyr44_database import attach_board_usage_to_socs, build_soc_catalog

        socs = attach_board_usage_to_socs(build_soc_catalog(zephyr_root), mcus)
    except Exception:
        socs = []
    catalog = {
        "schema_version": 1,
        "zephyr_version": "4.4.0",
        "root": cache_key,
        "summary": {
            "mcu_count": len(mcus),
            "sensor_count": len(sensors),
            "display_count": len(displays),
            "soc_count": len(socs),
            "datasheet_enrichment_count": 0,
            "total_device_count": len(mcus) + len(sensors) + len(displays) + len(socs),
        },
        "mcus": mcus,
        "socs": socs,
        "sensors": sensors,
        "displays": displays,
        "datasheet_enrichments": [],
        "provenance": {
            "mode": "local-zephyr-tree",
            "redistribution_note": "Manufacturer datasheet PDFs are not redistributed by Pin Configurator.",
        },
    }
    _CATALOG_CACHE[cache_key] = catalog
    return catalog
