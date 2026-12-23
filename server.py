"""
Zephyr Pin Configurator – Flask backend.

Serves the web UI and provides REST endpoints for:
  GET  /api/boards              – list available boards
  GET  /api/board/<name>        – full board definition (pins, peripherals)
  POST /api/generate            – generate DTS overlay + prj.conf from state
  POST /api/save-project        – save the pin config state to a project dir
  POST /api/parse-pdf           – parse an MCU datasheet PDF
  POST /api/generate-package    – generate board definition .py from parsed data
  GET  /api/generated-packages  – list previously generated packages
  GET  /api/modules             – list all Zephyr module definitions
  POST /api/generate-module-config – generate prj.conf from module selections
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import datetime as dt
import sys
import threading
import time
import base64
import io
import re
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import shutil
import zipfile
from copy import deepcopy
from flask import Flask, jsonify, request, send_file, send_from_directory, Response
from werkzeug.utils import secure_filename

# Ensure package is importable when run directly
_HERE = pathlib.Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from src.board_schema import board_to_frontend
from src.board_registry_runtime import load_boards, reload_boards

BOARDS = load_boards()
from src.config_merge import merge_prj_conf
from src.demo_app_generator import materialize_demo_app
from src.dts_generator import ExternalDeviceConfig, PinAssignment, PeripheralConfig, generate, pixels, text_map
from src.ti_sysconfig import with_board_options
from src.file_utils import atomic_write_text
from src.runtime_paths import app_version, boards_dir as _boards_dir, data_dir as _data_dir
from src.api_auth import install_token_auth
from src.pdf_parser import parse_datasheet, DatasheetInfo
from src.package_artifacts import (
    artifact_entries,
    build_mcu_framework_outputs,
    build_sensor_framework_outputs,
    generate_kicad_footprint,
    generate_wrl_model,
    normalize_package,
    package_info_from_mcu,
    slugify,
)
from src.package_generator import generate_board_files
from src.overlay_parser import parse_import, import_result_to_json
from src.datasheet_fetcher import identify_vendor, download_datasheet, fetch_and_parse, search_datasheet_candidates
from src.driver_generator import (
    DriverSpec, DRIVER_TYPES, generate_driver, driver_to_json, spec_from_json,
)
from src.project_bridge import export_generated_target, scan_zephyr_project
from src.project_model import build_project_document, normalize_project_document
from src.sensor_parser import (
    parse_sensor_datasheet, SensorDatasheetInfo,
    sensor_info_to_json, sensor_info_from_json,
    identify_sensor, generate_register_header, generate_register_defines,
    generate_sensor_driver_package,
)
from src.zephyr_catalog import load_zephyr_catalog, _load_yaml, _flatten_soc_variants
from src.zephyr44_database import build_database_from_zephyr_tree, load_packaged_database
from src.fpga_bringup import (
    capabilities as fpga_capabilities,
    build_operation_plan as fpga_build_operation_plan,
    execute_openfpgaloader as fpga_execute_openfpgaloader,
    generate_bringup_artifacts as fpga_generate_bringup_artifacts,
    inspect_bitstream as fpga_inspect_bitstream,
    locate_tools as fpga_locate_tools,
    normalize_config as fpga_normalize_config,
    write_bringup_zip as fpga_write_bringup_zip,
)
from src.neopixel_patterns import (
    capabilities as neopixel_capabilities,
    export_wled_state as neopixel_export_wled_state,
    generate_artifacts as neopixel_generate_artifacts,
    generate_preview as neopixel_generate_preview,
    import_wled_state as neopixel_import_wled_state,
    normalize_project as neopixel_normalize_project,
    write_bundle_zip as neopixel_write_bundle_zip,
)
from src.canopen_editor import (
    apply_profile_template as canopen_apply_profile_template,
    capabilities as canopen_capabilities,
    export_dcf as canopen_export_dcf,
    export_eds as canopen_export_eds,
    export_xdc as canopen_export_xdc,
    export_xdd as canopen_export_xdd,
    generate_artifacts as canopen_generate_artifacts,
    import_xdd_payload as canopen_import_xdd_payload,
    import_eds_payload as canopen_import_eds_payload,
    network_pdo_report as canopen_network_pdo_report,
    normalize_project as canopen_normalize_project,
    validate_project as canopen_validate_project,
    write_bundle_zip as canopen_write_bundle_zip,
)


app = Flask(
    __name__,
    static_folder=str(_HERE / "web"),
    static_url_path="",
)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB upload limit
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
install_token_auth(app, os.environ.get("PIN_CONFIGURATOR_API_TOKEN"))

log = logging.getLogger(__name__)

# ── Upload / temp storage ─────────────────────────────────────────────

_UPLOAD_DIR = _data_dir() / ".uploads"
_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
_BOARD_EDITOR_DRAFT_DIR = _data_dir() / ".board-editor-drafts"
_BOARD_EDITOR_DRAFT_DIR.mkdir(parents=True, exist_ok=True)

# In-memory store for parsed PDFs (session-scoped, keyed by job_id)
_PARSED_JOBS: dict[str, dict] = {}

@app.route("/api/health")
def health():
    """Liveness check for installers, containers and service managers."""
    return jsonify({
        "status": "ok",
        "version": app_version(),
        "auth": bool(app.config.get("PIN_CONFIGURATOR_AUTH")),
    })


# ── Board registry ────────────────────────────────────────────────────

_BOARD_CACHE: dict = {}


def _get_board(name: str):
    if name not in _BOARD_CACHE:
        builder = BOARDS.get(name)
        if builder is None:
            return None
        _BOARD_CACHE[name] = builder()
    return _BOARD_CACHE[name]


def _find_board(board_ref: str):
    """Resolve a board by registry id or runtime board name."""
    if not board_ref:
        return None

    board = _get_board(board_ref)
    if board is not None:
        return board

    for board_id, builder in BOARDS.items():
        summary = getattr(builder, "summary", None)
        if summary is not None and summary["board"] != board_ref:
            continue
        candidate = _get_board(board_id)
        if candidate and candidate.board == board_ref:
            return candidate

    return None


def _match_alt_function(board, pin_name: str, peripheral: str, signal: str, function_id: int):
    if board is None:
        return None

    for pin in board.pins:
        if pin.name != pin_name:
            continue
        for alt in pin.alt_functions:
            if (
                alt.peripheral == peripheral
                and alt.signal == signal
                and alt.function_id == function_id
            ):
                return alt
    return None


def _ensure_board_editor_draft_dir() -> pathlib.Path:
    _BOARD_EDITOR_DRAFT_DIR.mkdir(parents=True, exist_ok=True)
    return _BOARD_EDITOR_DRAFT_DIR


def _normalize_draft_filename(filename: str | None, board: dict | None = None) -> str:
    candidate = (filename or "").strip()
    if not candidate and isinstance(board, dict):
        candidate = str(board.get("board") or board.get("soc") or "board_draft").strip()
    candidate = secure_filename(candidate or "board_draft")
    if not candidate.lower().endswith(".json"):
        candidate = f"{candidate}.json"
    return candidate


def _draft_file_path(filename: str) -> pathlib.Path:
    draft_dir = _ensure_board_editor_draft_dir()
    normalized = _normalize_draft_filename(filename)
    path = (draft_dir / normalized).resolve()
    if path.parent != draft_dir.resolve():
        raise ValueError("Invalid draft filename")
    return path


def _draft_metadata(path: pathlib.Path) -> dict:
    stat = path.stat()
    return {
        "filename": path.name,
        "size": stat.st_size,
        "updated_at": dt.datetime.fromtimestamp(stat.st_mtime, tz=dt.timezone.utc).isoformat(),
    }


def _normalize_dialog_filetypes(filetypes: object) -> list[tuple[str, str]]:
    normalized: list[tuple[str, str]] = []
    if not isinstance(filetypes, list):
        return normalized

    for entry in filetypes:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("name") or "Files").strip() or "Files"
        patterns = entry.get("patterns")
        if isinstance(patterns, str):
            pattern_text = patterns.strip()
        elif isinstance(patterns, list):
            parts = [str(pattern).strip() for pattern in patterns if str(pattern).strip()]
            pattern_text = " ".join(parts)
        else:
            pattern_text = ""
        if pattern_text:
            normalized.append((label, pattern_text))

    return normalized


def _resolve_dialog_initial_values(dialog_kind: str, initial_path: str) -> dict[str, str]:
    if not initial_path:
        return {}

    candidate = pathlib.Path(initial_path).expanduser()

    if dialog_kind == "directory":
        directory = candidate if candidate.is_dir() else candidate.parent
        return {"initialdir": str(directory)} if directory.exists() else {}

    if candidate.exists() and candidate.is_dir():
        return {"initialdir": str(candidate)}

    directory = candidate.parent
    values: dict[str, str] = {}
    if directory.exists():
        values["initialdir"] = str(directory)
    if candidate.name:
        values["initialfile"] = candidate.name
    return values


def _open_native_path_dialog(
    dialog_kind: str,
    *,
    title: str = "",
    initial_path: str = "",
    filetypes: object = None,
    default_extension: str = "",
) -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise RuntimeError(f"Native file dialogs are unavailable: {exc}") from exc

    if dialog_kind not in {"open-file", "save-file", "directory"}:
        raise ValueError("Unsupported dialog_kind")

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass

    options: dict[str, object] = {}
    if title:
        options["title"] = title
    options.update(_resolve_dialog_initial_values(dialog_kind, initial_path))

    selection = ""
    try:
        if dialog_kind == "directory":
            selection = filedialog.askdirectory(**options)
        else:
            normalized_filetypes = _normalize_dialog_filetypes(filetypes)
            if normalized_filetypes:
                options["filetypes"] = normalized_filetypes
            if default_extension:
                options["defaultextension"] = default_extension
            if dialog_kind == "open-file":
                selection = filedialog.askopenfilename(**options)
            else:
                selection = filedialog.asksaveasfilename(**options)
    finally:
        root.destroy()

    return str(selection or "")


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/favicon.ico")
def favicon():
    icon = pathlib.Path(app.static_folder) / "favicon.ico"
    if icon.is_file():
        return send_from_directory(app.static_folder, "favicon.ico")
    return Response(status=204)


@app.route("/api/boards")
def list_boards():
    def summary(k):
        known = getattr(BOARDS[k], "summary", None)
        if known is not None:
            return {"id": k, **{key: known[key] for key in ("name", "board", "package", "pin_count")}}
        board = _get_board(k)
        return {"id": k, "name": board.soc, "board": board.board, "package": board.package,
                "pin_count": board.pin_count}

    return jsonify([summary(k) for k in BOARDS])


@app.route("/api/board/<name>")
def get_board(name: str):
    brd = _get_board(name)
    if brd is None:
        return jsonify({"error": f"Board '{name}' not found"}), 404
    return jsonify(board_to_frontend(brd))


@app.route("/api/board-editor/drafts")
def list_board_editor_drafts():
    draft_dir = _ensure_board_editor_draft_dir()
    drafts = [_draft_metadata(path) for path in sorted(draft_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)]
    return jsonify({"drafts": drafts})


@app.route("/api/board-editor/draft/<filename>")
def load_board_editor_draft(filename: str):
    try:
        path = _draft_file_path(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not path.is_file():
        return jsonify({"error": f"Draft '{path.name}' not found."}), 404

    try:
        board = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return jsonify({"error": f"Invalid draft '{path.name}': {exc}"}), 400

    return jsonify({"filename": path.name, "board": board})


def _zephyr_board_descriptor_files(board_dir: pathlib.Path) -> list[dict]:
    patterns = (
        "board.yml",
        "*.dts",
        "*.dtsi",
        "*.overlay",
        "*.conf",
        "*.defconfig",
        "*_defconfig",
        "Kconfig*",
        "CMakeLists.txt",
        "*.cmake",
        "*.yaml",
        "*.yml",
    )
    seen: set[str] = set()
    files: list[dict] = []
    for pattern in patterns:
        for path in sorted(board_dir.glob(pattern)):
            if not path.is_file():
                continue
            rel = path.relative_to(board_dir).as_posix()
            if rel in seen:
                continue
            seen.add(rel)
            files.append({
                "path": rel,
                "size": path.stat().st_size,
                "content": path.read_text(encoding="utf-8", errors="replace"),
            })
    return files


def _board_editor_payload_from_zephyr_folder(folder_path: pathlib.Path) -> dict:
    board_dir = folder_path.expanduser().resolve(strict=False)
    board_yml = board_dir / "board.yml"
    if not board_dir.is_dir():
        raise FileNotFoundError(f"Board directory does not exist: {board_dir}")
    if not board_yml.is_file():
        raise FileNotFoundError(f"No board.yml found in {board_dir}")

    data = _load_yaml(board_yml)
    board = data.get("board") if isinstance(data.get("board"), dict) else {}
    board_name = str(board.get("name") or board_dir.name).strip() or board_dir.name
    socs = _flatten_soc_variants(board.get("socs") or [])
    primary_soc = socs[0] if socs else board_name
    descriptor_files = _zephyr_board_descriptor_files(board_dir)

    return {
        "board": board_name,
        "soc": primary_soc,
        "socs": socs or [primary_soc],
        "vendor": str(board.get("vendor") or "zephyr"),
        "package": str(board.get("full_name") or board_name),
        "pins": [],
        "peripherals": [],
        "external_devices": [],
        "mcu_modules": [
            {
                "id": re.sub(r"[^a-z0-9]+", "_", soc.lower()).strip("_") or f"mcu_{index + 1}",
                "display": soc,
                "category": "mcu",
                "required_signals": ["VCC", "GND", "RESET", "UART_TX", "UART_RX"],
                "pins": ["VCC", "GND", "RESET", "UART_TX", "UART_RX"],
                "notes": f"Imported from Zephyr board descriptor {board_name}.",
            }
            for index, soc in enumerate(socs)
        ],
        "manual_connections": [],
        "zephyr_board_dir": str(board_dir),
        "zephyr_board_descriptor": {
            "board_yml": "board.yml",
            "full_name": str(board.get("full_name") or board_name),
            "directories": [str(board_dir)],
            "files": descriptor_files,
        },
    }


@app.route("/api/board-editor/import-zephyr-folder", methods=["POST"])
def import_board_editor_zephyr_folder():
    body = request.get_json(force=True)
    folder_path = str(body.get("path") or "").strip()
    if not folder_path:
        return jsonify({"error": "Provide a Zephyr board directory path."}), 400

    try:
        board = _board_editor_payload_from_zephyr_folder(pathlib.Path(folder_path))
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        log.exception("Failed to import Zephyr board folder: %s", folder_path)
        return jsonify({"error": f"Failed to import Zephyr board folder: {exc}"}), 500

    return jsonify({"board": board})


@app.route("/api/board-editor/save", methods=["POST"])
def save_board_editor_draft():
    body = request.get_json(force=True)
    board = body.get("board")
    if not isinstance(board, dict):
        return jsonify({"error": "Provide a board object to save."}), 400

    filename = _normalize_draft_filename(body.get("filename"), board)
    path = _draft_file_path(filename)
    path.write_text(json.dumps(board, indent=2), encoding="utf-8")
    return jsonify({"filename": path.name})


@app.route("/api/board-editor/delete", methods=["POST"])
def delete_board_editor_draft():
    body = request.get_json(force=True)
    filename = str(body.get("filename") or "").strip()
    if not filename:
        return jsonify({"error": "Provide a draft filename to delete."}), 400

    try:
        path = _draft_file_path(filename)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not path.is_file():
        return jsonify({"error": f"Draft '{path.name}' not found."}), 404

    path.unlink()
    return jsonify({"filename": path.name})


@app.route("/api/generate", methods=["POST"])
def generate_overlay():
    """
    Expects JSON body:
    {
      "board": "mspm0g3507",
      "assignments": [ { pin_name, pincm, function_id, af_name,
                          peripheral, signal, direction,
                          bias_pull_up, bias_pull_down,
                          drive_open_drain, input_enable } ... ],
      "peripherals": [ { name, dts_node, compatible, enabled } ... ]
    }
    """
    body = request.get_json(force=True)
    board = _find_board(body.get("board_id") or body.get("board", ""))
    targets = body.get("targets")
    if targets is None:
        targets = ["zephyr", "arduino", "platformio", "baremetal", "ti-sysconfig"]
    if not isinstance(targets, list):
        return jsonify({"error": "targets must be an array"}), 400
    raw_target_options = body.get("target_options") or {}
    if not isinstance(raw_target_options, dict):
        return jsonify({"error": "target_options must be an object keyed by target name"}), 400
    target_options: dict[str, dict[str, str]] = {}
    for target_name, options in raw_target_options.items():
        if not isinstance(options, dict):
            return jsonify({"error": f"target_options.{target_name} must be an object"}), 400
        target_options[str(target_name).lower()] = {
            str(key): str(value).strip()
            for key, value in options.items()
            if value is not None and str(value).strip()
        }
    # The TI SysConfig export needs the exact device and package.
    target_options = with_board_options(target_options, board)
    if body.get("soc"):         # a board of the user's own is not in the registry
        target_options.setdefault("zephyr", {}).setdefault("soc", str(body["soc"]))

    assignments = [
        PinAssignment(
            pin_name=a["pin_name"],
            pincm=a["pincm"],
            function_id=a["function_id"],
            af_name=a.get("af_name", ""),
            peripheral=a["peripheral"],
            signal=a["signal"],
            direction=a.get("direction", "io"),
            zephyr_pinmux=a.get("zephyr_pinmux", "") or (
                matched.zephyr_pinmux if (matched := _match_alt_function(
                    board,
                    a["pin_name"],
                    a["peripheral"],
                    a["signal"],
                    a["function_id"],
                )) else ""
            ),
            custom_name=a.get("custom_name", ""),
            bias_pull_up=a.get("bias_pull_up", False),
            bias_pull_down=a.get("bias_pull_down", False),
            drive_open_drain=a.get("drive_open_drain", False),
            input_enable=a.get("input_enable", False),
        )
        for a in body.get("assignments", [])
    ]

    periphs = [
        PeripheralConfig(
            name=p["name"],
            dts_node=p.get("dts_node", ""),
            compatible=p.get("compatible", ""),
            enabled=p.get("enabled", False),
            core_id=p.get("core_id", ""),
        )
        for p in body.get("peripherals", [])
    ]

    external_devices = [
        ExternalDeviceConfig(
            id=str(device.get("id", "")).strip(),
            display=str(device.get("display", device.get("id", ""))).strip(),
            category=str(device.get("category", "device")),
            bus=str(device.get("bus", "")),
            compatible=str(device.get("compatible", "")),
            address=str(device.get("address", "")),
            required_signals=[str(signal) for signal in device.get("required_signals", [])],
            frameworks=[str(framework) for framework in device.get("frameworks", [])],
            notes=str(device.get("notes", "")),
            wires=text_map(device.get("wires")),
            gpio_properties=text_map(device.get("gpio_properties")),
            width=pixels(device.get("width")),
            height=pixels(device.get("height")),
        )
        for device in body.get("external_devices", [])
        if isinstance(device, dict) and str(device.get("id", "")).strip()
    ]

    try:
        result = generate(
            assignments,
            periphs,
            board_name=body.get("board", "custom"),
            targets=[str(target) for target in targets],
            external_devices=external_devices,
            target_options=target_options,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "overlay": result.overlay,
        "prj_conf": result.prj_conf,
        "targets": result.targets,
        "target_meta": result.target_meta,
    })


@app.route("/api/save-project", methods=["POST"])
def save_project():
    """
    Write generated files directly into a Zephyr project directory.

    Body:
    {
      "project_path": "C:/path/to/app",
      "overlay": "...",
      "prj_conf": "...",
      "board": "mspm0g3507"
    }
    """
    body = request.get_json(force=True)
    project = pathlib.Path(body["project_path"])

    if not project.is_dir():
        return jsonify({"error": f"Directory does not exist: {project}"}), 400

    board = str(body.get("board", "custom_board")).strip() or "custom_board"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", board) or board in {".", ".."}:
        return jsonify({"error": "board must be a safe file-name component"}), 400

    overlay_path = project / f"{board}.overlay"
    conf_path = project / "prj.conf"

    atomic_write_text(overlay_path, str(body.get("overlay", "")))

    # Merge into existing prj.conf if present
    existing = ""
    if conf_path.exists():
        existing = conf_path.read_text(encoding="utf-8")
    
    merged = merge_prj_conf(existing, str(body.get("prj_conf", "")))
    atomic_write_text(conf_path, merged)

    return jsonify({
        "saved": True,
        "overlay_path": str(overlay_path),
        "conf_path": str(conf_path),
    })


@app.route("/api/save-arduino-project", methods=["POST"])
def save_arduino_project():
    """Write generated Arduino files into a sketch directory."""
    body = request.get_json(force=True)
    output_dir = str(body.get("output_dir", "")).strip()
    files = body.get("files") or {}
    sketch_name = str(body.get("sketch_name", "")).strip()

    if not output_dir:
        return jsonify({"error": "output_dir is required"}), 400
    if not isinstance(files, dict) or not files:
        return jsonify({"error": "files must contain at least one generated Arduino file"}), 400

    try:
        written = export_generated_target(output_dir, {str(name): str(content) for name, content in files.items()}, sketch_name=sketch_name)
    except (OSError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "saved": True,
        "output_dir": str(pathlib.Path(output_dir).resolve()),
        "files": written,
    })


def _save_generated_target_payload(body: dict, *, expected_target: str = ""):
    output_dir = str(body.get("output_dir", "")).strip()
    files = body.get("files") or {}
    target = str(body.get("target", expected_target)).strip().lower() or expected_target
    if expected_target and target != expected_target:
        return jsonify({"error": f"target must be '{expected_target}'"}), 400
    if not output_dir:
        return jsonify({"error": "output_dir is required"}), 400
    if not isinstance(files, dict) or not files:
        return jsonify({"error": "files must contain at least one generated target file"}), 400

    # files the user owns once written (a bare-metal main.c): kept when they exist already
    keep = {str(name) for name in body.get("keep_existing") or []}
    root = pathlib.Path(output_dir).expanduser()
    kept = sorted(name for name in files if str(name) in keep and (root / str(name)).is_file())
    try:
        written = export_generated_target(
            output_dir,
            {str(name): str(content) for name, content in files.items() if str(name) not in kept},
        )
    except (OSError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "saved": True,
        "target": target,
        "output_dir": str(pathlib.Path(output_dir).resolve()),
        "files": written,
        "kept": kept,
    })


@app.route("/api/save-generated-target", methods=["POST"])
def save_generated_target():
    """Write a generated target tree, including nested PlatformIO paths."""
    return _save_generated_target_payload(request.get_json(force=True))


@app.route("/api/save-platformio-project", methods=["POST"])
def save_platformio_project():
    """Write generated PlatformIO project files into an output directory."""
    return _save_generated_target_payload(request.get_json(force=True), expected_target="platformio")


# ── Project File (save / load full editor state) ─────────────────────

PROJECT_FILE_VERSION = 1

@app.route("/api/project-file/save", methods=["POST"])
def project_file_save():
    """
    Save the full editor state (board, pin assignments, peripheral enables)
    to a JSON project file (.zpinproj) so it can be reloaded later.

    Body:
    {
      "file_path": "C:/path/to/my_config.zpinproj",
      "board_id": "lp_mspm0g3507",
      "pin_states": { "1": { "af": { ... }, "props": { ... } }, ... },
      "periph_states": { "uart0": true, "spi0": false, ... },
            "periph_core_states": { "uart0": "core0", "spi0": "core1" },
      "generated_overlay": "...",   // optional
      "generated_conf": "..."       // optional
    }
    """
    body = request.get_json(force=True)
    file_path = body.get("file_path", "").strip()

    if not file_path:
        return jsonify({"error": "Missing file_path"}), 400

    # Ensure .zpinproj extension
    fp = pathlib.Path(file_path)
    if fp.suffix.lower() != ".zpinproj":
        fp = fp.with_suffix(".zpinproj")

    # Ensure parent directory exists
    fp.parent.mkdir(parents=True, exist_ok=True)

    # "expect": the stamp this page read or wrote last. Another program (the embeddyn Lab, git) wrote since: nothing is lost
    if "expect" in body and str(body["expect"]) != _project_stamp(fp):
        return jsonify({"error": "The file was changed by another program.", "changed": True}), 409
    project = build_project_document(body)
    atomic_write_text(fp, json.dumps(project, indent=2) + "\n")

    return jsonify({"saved": True, "file_path": str(fp), "stamp": _project_stamp(fp)})


def _project_stamp(path: pathlib.Path) -> str:
    """Tells one state of a project file from the next; "" when there is none."""
    try:
        state = path.stat()
    except OSError:
        return ""
    return f"{state.st_mtime_ns}-{state.st_size}"


def _embeddyn_home() -> pathlib.Path | None:
    """The embeddyn checkout this configurator belongs to: EMBEDDYN_HOME, or a folder above (it is a submodule there)."""
    named = os.environ.get("EMBEDDYN_HOME")
    for folder in ([pathlib.Path(named).expanduser()] if named else []) + list(pathlib.Path(__file__).resolve().parents):
        if (folder / "embeddyn" / "mechatronics" / "gui" / "boardlink.py").is_file():
            return folder
    return None


@app.route("/api/embeddyn/board", methods=["POST"])
def embeddyn_board():
    """The board builder's drawing as a board of embeddyn, for the page outside the Lab ({document, path})."""
    import subprocess

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload.get("document"), dict):
        return jsonify({"ok": False, "error": "no board was sent"}), 400
    home = _embeddyn_home()
    venv = home / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python") if home else None
    pythons = [os.environ.get("EMBEDDYN_PYTHON"), sys.executable, str(venv) if venv and venv.is_file() else None]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(home) if home else "", os.environ.get("PYTHONPATH")]))}
    body = json.dumps({"document": payload["document"], "path": str(payload.get("path") or "")})
    said = ""
    for python in dict.fromkeys(filter(None, pythons)):
        try:
            run = subprocess.run([python, "-m", "embeddyn.mechatronics.gui.boardlink"], input=body, capture_output=True, text=True,
                                 encoding="utf-8", env=env, timeout=180)
            return jsonify(json.loads(run.stdout))
        except (OSError, subprocess.TimeoutExpired) as error:
            said = str(error)
        except ValueError:                                  # this Python cannot run embeddyn: the next one may
            said = (run.stderr.strip().splitlines() or ["no answer"])[-1]
    log.warning("embeddyn board: %s", said)
    return jsonify({"ok": False, "error": f"embeddyn did not answer ({said}). Set EMBEDDYN_HOME to its folder." if home is None
                    else f"embeddyn did not answer ({said})"}), 502


@app.route("/api/project-file/stamp", methods=["POST"])
def project_file_stamp():
    """Whether a project file changed: {"file_path": ...} -> {"stamp": ...}."""
    body = request.get_json(force=True)
    return jsonify({"stamp": _project_stamp(pathlib.Path(str(body.get("file_path") or "").strip()))})


# KiCad schematics for the board builder: web/kicad.js reads and edits them, here they only come and go as text.
def _kicad_file(path: str) -> pathlib.Path:
    file = pathlib.Path(str(path)).expanduser()
    if file.suffix.lower() != ".kicad_sch" or not file.is_absolute():
        raise ValueError(f"{path}: only KiCad schematics (.kicad_sch) with their whole path")
    return file


def _kicad_open(file: pathlib.Path) -> bool:
    """KiCad 7 and later put a lock beside a file they have open."""
    return (file.parent / f"~{file.name}.lck").exists()


FPGA_DESIGN_FILES = (".ohdl.json", ".qsf", ".sdc", ".xdc", ".pcf", ".lpf", ".ucf", ".cst", ".pdc", ".v", ".sv", ".vhd", ".vhdl")


@app.route("/api/fpga/design/read", methods=["POST"])
def fpga_design_read():
    """The text of a project of openhdl_designer, a constraint file or a source file, for the FPGA pins workspace."""
    file = pathlib.Path(str(request.get_json(force=True).get("path") or "")).expanduser()
    if not file.name.lower().endswith(FPGA_DESIGN_FILES) or not file.is_absolute():
        return jsonify({"error": "Choose a project.ohdl.json, a constraint file or an HDL file"}), 400
    if not file.is_file():
        return jsonify({"error": f"File not found: {file}"}), 404
    return jsonify({"path": str(file), "text": file.read_text(encoding="utf-8", errors="replace"), "stamp": _project_stamp(file)})


@app.route("/api/fpga/design/write", methods=["POST"])
def fpga_design_write():
    """Puts the constraints into a project of openhdl_designer; the rest of the project stays as it is."""
    body = request.get_json(force=True)
    file, constraints = pathlib.Path(str(body.get("path") or "")).expanduser(), body.get("constraints")
    if not file.name.lower().endswith(".ohdl.json") or not file.is_absolute() or not isinstance(constraints, dict):
        return jsonify({"error": "Only a project.ohdl.json is written"}), 400
    if not file.is_file() or _project_stamp(file) != body.get("stamp"):
        return jsonify({"error": f"{file.name} was changed since it was opened here.", "changed": True}), 409
    try:
        project = json.loads(file.read_text(encoding="utf-8"))
        project.update(constraints=constraints, revision=int(project.get("revision") or 0) + 1)
        fresh = file.with_name(file.name + ".new")
        fresh.write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(fresh, file)
    except (OSError, ValueError) as error:
        return jsonify({"error": f"Not written: {error}"}), 500
    return jsonify({"stamp": _project_stamp(file)})


@app.route("/api/kicad/read", methods=["POST"])
def kicad_read():
    files, missing = {}, []
    try:
        for path in (request.get_json(force=True).get("paths") or [])[:200]:
            file = _kicad_file(path)
            if file.is_file():
                files[path] = {"text": file.read_bytes().decode("utf-8"), "stamp": _project_stamp(file), "open": _kicad_open(file)}
            else:
                missing.append(path)
    except (ValueError, OSError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"files": files, "missing": missing})


@app.route("/api/kicad/stamps", methods=["POST"])
def kicad_stamps():
    try:
        return jsonify({"stamps": {path: _project_stamp(_kicad_file(path)) for path in request.get_json(force=True).get("paths") or []}})
    except ValueError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/kicad/write", methods=["POST"])
def kicad_write():
    """{files: {path: {text, stamp}}, force}: all or none; the files as they were are kept in embeddyn-backups beside them."""
    body = request.get_json(force=True)
    try:
        files = {path: (_kicad_file(path), entry) for path, entry in (body.get("files") or {}).items()}
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    for file, entry in files.values():
        if not file.is_file() or _project_stamp(file) != entry.get("stamp"):
            return jsonify({"error": f"{file.name} was changed since it was read here.", "changed": True}), 409
        if not str(entry.get("text") or "").startswith("(kicad_sch"):
            return jsonify({"error": f"{file.name}: this is no schematic"}), 400
    held = [file.name for file, _ in files.values() if _kicad_open(file)]
    if held and not body.get("force"):
        return jsonify({"error": f"{', '.join(held)} is open in KiCad.", "open": True}), 409
    when, stamps, backup = time.strftime("%Y-%m-%d_%H-%M-%S"), {}, ""
    try:
        for file, _ in files.values():
            keep = file.parent / "embeddyn-backups" / when
            keep.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, keep / file.name)
            backup = str(keep)
        for path, (file, entry) in files.items():
            fresh = file.with_name(file.name + ".new")
            fresh.write_bytes(entry["text"].encode("utf-8"))
            os.replace(fresh, file)
            stamps[path] = _project_stamp(file)
    except OSError as error:
        return jsonify({"error": f"Not written: {error}"}), 500
    return jsonify({"stamps": stamps, "backup": backup})


@app.route("/api/project-file/load", methods=["POST"])
def project_file_load():
    """
    Load a previously saved .zpinproj project file.

    Body:
        { "file_path": "C:/path/to/my_config.zpinproj" }

    Returns the full project state for the frontend to restore.
    """
    body = request.get_json(force=True)
    file_path = body.get("file_path", "").strip()

    if not file_path:
        return jsonify({"error": "Missing file_path"}), 400

    fp = pathlib.Path(file_path)
    if not fp.is_file():
        return jsonify({"error": f"File not found: {fp}"}), 404

    stamp = _project_stamp(fp)
    try:
        project = normalize_project_document(json.loads(fp.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return jsonify({"error": f"Invalid project file: {exc}"}), 400

    return jsonify({**project, "stamp": stamp})


@app.route("/api/demo-app/export", methods=["POST"])
def export_demo_app():
    body = request.get_json(force=True)
    output_dir = pathlib.Path(str(body.get("output_dir") or "").strip())
    if not str(output_dir):
        return jsonify({"error": "Missing output_dir"}), 400

    overwrite = bool(body.get("overwrite"))
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        return jsonify({"error": f"Output directory is not empty: {output_dir}"}), 400

    if output_dir.exists() and overwrite:
        shutil.rmtree(output_dir)

    project_payload = body.get("project") if isinstance(body.get("project"), dict) else body
    project = normalize_project_document(project_payload)
    testbench_cmake = (_HERE / "testbench" / "CMakeLists.txt").read_text(encoding="utf-8")
    result = materialize_demo_app(project, output_dir, testbench_cmake=testbench_cmake)
    return jsonify({"saved": True, **result})


@app.route("/api/demo-app/real-blinky-sample", methods=["GET"])
def demo_app_real_blinky_sample():
    sample_dir = _HERE / "demo" / "real_blinky_import"
    return jsonify({
        "name": "real_blinky_import",
        "board_id": "lp_mspm0g3507",
        "project_path": str(sample_dir),
        "exists": sample_dir.is_dir(),
    })


@app.route("/api/path-dialog", methods=["POST"])
def path_dialog():
    body = request.get_json(force=True)
    dialog_kind = str(body.get("dialog_kind") or "").strip().lower()

    if dialog_kind not in {"open-file", "save-file", "directory"}:
        return jsonify({"error": "Unsupported dialog_kind. Use open-file, save-file, or directory."}), 400

    try:
        path = _open_native_path_dialog(
            dialog_kind,
            title=str(body.get("title") or "").strip(),
            initial_path=str(body.get("initial_path") or "").strip(),
            filetypes=body.get("filetypes"),
            default_extension=str(body.get("default_extension") or "").strip(),
        )
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        log.exception("Native path dialog failed")
        return jsonify({"error": f"Failed to open native path dialog: {exc}"}), 500

    return jsonify({
        "path": path,
        "cancelled": not bool(path),
    })


@app.route("/api/zephyr/catalog", methods=["GET"])
def zephyr_catalog():
    zephyr_root = request.args.get("zephyr_root", "").strip() or None
    datasheet_dir = request.args.get("datasheet_dir", "").strip() or None
    refresh = request.args.get("refresh", "").strip().lower() in {"1", "true", "yes"}

    try:
        if zephyr_root and datasheet_dir:
            catalog = build_database_from_zephyr_tree(zephyr_root, datasheet_dir=datasheet_dir)
        else:
            catalog = load_zephyr_catalog(zephyr_root, refresh=refresh)
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"error": f"Failed to load Zephyr catalog: {exc}"}), 400

    return jsonify(catalog)


@app.route("/api/zephyr/database", methods=["GET"])
def zephyr_database_snapshot():
    """Return the packaged Zephyr 4.4 MCU/sensor database snapshot."""
    try:
        return jsonify(load_packaged_database())
    except Exception as exc:
        return jsonify({"error": f"Failed to load packaged Zephyr database: {exc}"}), 500


# ── Package Generator API ────────────────────────────────────────────

def _datasheet_to_json(info: DatasheetInfo) -> dict:
    """Serialise DatasheetInfo to a JSON-friendly dict for the frontend."""
    return {
        "device": {
            "soc": info.device.soc,
            "vendor": info.device.vendor,
            "flash_size_kb": info.device.flash_size_kb,
            "sram_size_kb": info.device.sram_size_kb,
            "clock_hz": info.device.clock_hz,
        },
        "packages": [
            {
                "name": pkg.name,
                "pin_count": pkg.pin_count,
                "pins": [
                    {
                        "number": p.number,
                        "name": p.name,
                        "port": p.port,
                        "gpio_num": p.gpio_num,
                        "kind": p.kind,
                    }
                    for p in pkg.pins
                ],
            }
            for pkg in info.packages
        ],
        "pin_mux_count": len(info.pin_mux),
        "pin_mux_total_funcs": sum(len(v) for v in info.pin_mux.values()),
        "pin_mux_sample": {
            k: [
                {
                    "function_id": e.function_id,
                    "function_name": e.function_name,
                    "peripheral": e.peripheral,
                    "signal": e.signal,
                    "direction": e.direction,
                }
                for e in entries
            ]
            for k, entries in list(info.pin_mux.items())[:5]
        },
    }


def _validate_package_manager_parse(info: DatasheetInfo) -> str | None:
    """Return an error message when an MCU datasheet parse is not usable for package generation."""
    if info.packages:
        return None
    if info.pin_mux:
        return "Parsed the datasheet but could not identify any MCU packages. Use a datasheet PDF that includes the package pinout tables."
    return "Could not extract MCU package or pin-mux data from this PDF. Use an MCU datasheet PDF with package and pin-mux tables."




@app.route("/api/canopen/capabilities", methods=["GET"])
def api_canopen_capabilities():
    return jsonify(canopen_capabilities())


@app.route("/api/canopen/validate", methods=["POST"])
def api_canopen_validate():
    payload = request.get_json(silent=True) or {}
    try:
        project = canopen_normalize_project(payload)
        return jsonify({"project": project, "validation": canopen_validate_project(project)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/import-eds", methods=["POST"])
def api_canopen_import_eds():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(canopen_import_eds_payload(payload))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/import-xdd", methods=["POST"])
def api_canopen_import_xdd():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(canopen_import_xdd_payload(payload))
    except (ValueError, ET.ParseError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/export-eds", methods=["POST"])
def api_canopen_export_eds():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"project": canopen_normalize_project(payload), "text": canopen_export_eds(payload)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/export-dcf", methods=["POST"])
def api_canopen_export_dcf():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"project": canopen_normalize_project(payload), "text": canopen_export_dcf(payload)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/export-xdd", methods=["POST"])
def api_canopen_export_xdd():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"project": canopen_normalize_project(payload), "text": canopen_export_xdd(payload)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/export-xdc", methods=["POST"])
def api_canopen_export_xdc():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"project": canopen_normalize_project(payload), "text": canopen_export_xdc(payload)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/apply-profile", methods=["POST"])
def api_canopen_apply_profile():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(canopen_apply_profile_template(payload, payload.get("profile_template")))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/network-report", methods=["POST"])
def api_canopen_network_report():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"text": canopen_network_pdo_report(payload)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/artifacts", methods=["POST"])
def api_canopen_artifacts():
    payload = request.get_json(silent=True) or {}
    try:
        files = canopen_generate_artifacts(payload)
        return jsonify({"project": canopen_normalize_project(payload), "files": files})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/canopen/bundle", methods=["POST"])
def api_canopen_bundle():
    payload = request.get_json(silent=True) or {}
    try:
        path = canopen_write_bundle_zip(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return send_file(path, as_attachment=True, download_name="canopen-editor-bundle.zip", mimetype="application/zip")


@app.route("/api/neopixel/capabilities", methods=["GET"])
def api_neopixel_capabilities():
    return jsonify(neopixel_capabilities())


@app.route("/api/neopixel/preview", methods=["POST"])
def api_neopixel_preview():
    payload = request.get_json(silent=True) or {}
    try:
        frames = payload.pop("frames", 12) if isinstance(payload, dict) else 12
        return jsonify(neopixel_generate_preview(payload, frames=frames))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/neopixel/wled-state", methods=["POST"])
def api_neopixel_wled_state():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(neopixel_export_wled_state(payload))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/neopixel/import-wled", methods=["POST"])
def api_neopixel_import_wled():
    payload = request.get_json(silent=True) or {}
    state = payload.get("state") if isinstance(payload, dict) else payload
    try:
        return jsonify(neopixel_import_wled_state(state if isinstance(state, dict) else {}))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/neopixel/artifacts", methods=["POST"])
def api_neopixel_artifacts():
    payload = request.get_json(silent=True) or {}
    try:
        files = neopixel_generate_artifacts(payload)
        return jsonify({"project": neopixel_normalize_project(payload), "files": files})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/neopixel/bundle", methods=["POST"])
def api_neopixel_bundle():
    payload = request.get_json(silent=True) or {}
    try:
        path = neopixel_write_bundle_zip(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return send_file(path, as_attachment=True, download_name="neopixel-pattern-bundle.zip", mimetype="application/zip")


@app.route("/api/fpga/capabilities", methods=["GET"])
def api_fpga_capabilities():
    return jsonify(fpga_capabilities())


@app.route("/api/fpga/tools", methods=["GET"])
def api_fpga_tools():
    return jsonify({"tools": fpga_locate_tools(include_versions=True)})


@app.route("/api/fpga/plan", methods=["POST"])
def api_fpga_plan():
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify(fpga_build_operation_plan(payload))
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/fpga/upload-bitstream", methods=["POST"])
def api_fpga_upload_bitstream():
    uploaded = request.files.get("bitstream")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No bitstream file in request"}), 400
    safe_name = secure_filename(uploaded.filename)
    suffix = pathlib.Path(safe_name).suffix.lower()
    allowed = set(fpga_capabilities()["image_extensions"])
    if suffix not in allowed:
        return jsonify({"error": f"Unsupported FPGA image extension: {suffix or '(none)'}"}), 400
    target_dir = _UPLOAD_DIR / "fpga"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid.uuid4().hex[:12]}_{safe_name}"
    uploaded.save(target)
    try:
        info = fpga_inspect_bitstream(str(target))
    except Exception as exc:
        target.unlink(missing_ok=True)
        return jsonify({"error": f"Could not inspect uploaded image: {exc}"}), 400
    return jsonify({"path": str(target), "name": safe_name, "inspection": info})


@app.route("/api/fpga/inspect", methods=["POST"])
def api_fpga_inspect():
    payload = request.get_json(silent=True) or {}
    try:
        config = fpga_normalize_config(payload)
        if not config.get("bitstream"):
            raise ValueError("A bitstream path is required")
        return jsonify(fpga_inspect_bitstream(config["bitstream"]))
    except (ValueError, FileNotFoundError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/fpga/execute", methods=["POST"])
def api_fpga_execute():
    payload = request.get_json(silent=True) or {}
    operation = str(payload.pop("operation", "")).strip()
    timeout = payload.pop("timeout", 600)
    try:
        return jsonify(fpga_execute_openfpgaloader(payload, operation, int(timeout)))
    except (ValueError, FileNotFoundError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/fpga/artifacts", methods=["POST"])
def api_fpga_artifacts():
    payload = request.get_json(silent=True) or {}
    try:
        artifacts = fpga_generate_bringup_artifacts(payload)
        return jsonify({"config": fpga_normalize_config(payload), "files": artifacts})
    except (ValueError, FileNotFoundError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/fpga/bundle", methods=["POST"])
def api_fpga_bundle():
    payload = request.get_json(silent=True) or {}
    try:
        path = fpga_write_bringup_zip(payload)
    except (ValueError, FileNotFoundError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    return send_file(path, as_attachment=True, download_name="fpga-bringup-bundle.zip", mimetype="application/zip")


@app.route("/api/parse-pdf", methods=["POST"])
def parse_pdf():
    """
    Upload and parse an MCU datasheet PDF.

    Accepts multipart/form-data with field 'pdf'.
    Returns a job_id and the parsed summary.
    """
    if "pdf" not in request.files:
        return jsonify({"error": "No 'pdf' file in request"}), 400

    f = request.files["pdf"]
    if not f.filename or not f.filename.lower().endswith(".pdf"):
        return jsonify({"error": "File must be a .pdf"}), 400

    # Save to temp
    safe_name = secure_filename(f.filename)
    job_id = uuid.uuid4().hex[:12]
    upload_path = _UPLOAD_DIR / f"{job_id}_{safe_name}"
    f.save(str(upload_path))

    try:
        info = parse_datasheet(str(upload_path), verbose=False)
    except Exception as exc:
        upload_path.unlink(missing_ok=True)
        log.exception("PDF parsing failed")
        return jsonify({"error": f"PDF parsing failed: {exc}"}), 500

    validation_error = _validate_package_manager_parse(info)
    if validation_error:
        upload_path.unlink(missing_ok=True)
        return jsonify({"error": validation_error}), 422

    # Store parsed result for later generation
    _PARSED_JOBS[job_id] = {
        "filename": safe_name,
        "upload_path": str(upload_path),
        "info": info,
    }

    return jsonify({
        "job_id": job_id,
        "filename": safe_name,
        "result": _datasheet_to_json(info),
    })


@app.route("/api/generate-package", methods=["POST"])
def generate_package():
    """
    Generate board definition .py file(s) from a previously parsed PDF.

    JSON body:
    {
      "job_id": "abc123...",
      "packages": ["QFP-48"],          // optional filter; omit for all
      "board_name": "lp_mspm0g3507",   // optional
      "dts_soc_include": "...",         // optional
      "dts_pinctrl_include": "...",     // optional
      "pinctrl_header": "...",          // optional
            "external_devices": [{...}],       // optional external Zephyr/Arduino devices
      "register": true                  // update boards/__init__.py
    }
    """
    body = request.get_json(force=True)
    job_id = body.get("job_id", "")
    external_devices = body.get("external_devices")
    if not isinstance(external_devices, list):
        external_devices = []
    package_overrides = body.get("package_overrides") if isinstance(body.get("package_overrides"), dict) else {}

    if job_id not in _PARSED_JOBS and job_id in _SENSOR_JOBS:
        return _generate_sensor_package(_SENSOR_JOBS[job_id]["info"], body, package_overrides)
    if job_id not in _PARSED_JOBS:
        return jsonify({"error": f"Job '{job_id}' not found. Parse an MCU or sensor PDF first."}), 404

    job = _PARSED_JOBS[job_id]
    original_info: DatasheetInfo = job["info"]

    selected_packages = list(original_info.packages)
    pkg_filter = body.get("packages")
    if pkg_filter:
        pkg_set = {p.upper().replace("-", "") for p in pkg_filter}
        selected_packages = [
            p for p in original_info.packages
            if p.name.upper().replace("-", "") in pkg_set
        ]
        if not selected_packages:
            return jsonify({"error": f"No matching packages. Available: "
                            f"{[p.name for p in original_info.packages]}"}), 400

    info = DatasheetInfo(
        device=original_info.device,
        packages=selected_packages,
        pin_mux=original_info.pin_mux,
    )

    boards_dir = _boards_dir()
    try:
        files = generate_board_files(
            info,
            output_dir=boards_dir,
            board_name=body.get("board_name"),
            dts_soc_include=body.get("dts_soc_include"),
            dts_pinctrl_include=body.get("dts_pinctrl_include"),
            pinctrl_header=body.get("pinctrl_header"),
            external_devices=external_devices,
            register_in_init=body.get("register", True),
        )
    except Exception as exc:
        log.exception("Package generation failed")
        return jsonify({"error": f"Generation failed: {exc}"}), 500

    _reload_boards()

    generated = []
    artifacts = []
    file_map = {pathlib.Path(path).stem: pathlib.Path(path) for path in files}
    base_board_name = str(body.get("board_name") or f"lp_{original_info.device.soc.lower()}").strip() or f"lp_{original_info.device.soc.lower()}"

    for package in selected_packages:
        package_slug = package.name.replace("-", "").lower()
        board_stem = f"{original_info.device.soc.lower()}_{package_slug}"
        board_path = file_map.get(board_stem)
        if board_path and board_path.exists():
            generated.append({
                "filename": board_path.name,
                "path": str(board_path),
            })
            artifacts.append({
                "id": f"boards/{board_path.name}",
                "label": board_path.name,
                "path": f"boards/{board_path.name}",
                "group": "Package Manager",
                "content": board_path.read_text(encoding="utf-8"),
            })

        board_name = base_board_name if len(selected_packages) == 1 else f"{base_board_name}_{package_slug}"
        framework_outputs = build_mcu_framework_outputs(
            original_info,
            package,
            board_name=board_name,
            external_devices=external_devices,
        )
        artifacts.extend(artifact_entries(framework_outputs, "Package Manager"))

        package_info = normalize_package(package_info_from_mcu(package), package_overrides)
        component_name = f"{original_info.device.soc}_{package_info['name']}"
        cad_outputs = {
            f"cad/{package_slug}/{package_slug}.kicad_mod": generate_kicad_footprint(package_info, component_name),
            f"cad/{package_slug}/{package_slug}.wrl": generate_wrl_model(package_info, component_name),
        }
        artifacts.extend(artifact_entries(cad_outputs, "Package Manager"))

    return jsonify({
        "success": True,
        "job_kind": "mcu",
        "files": generated,
        "artifacts": artifacts,
    })


def _generate_sensor_package(sensor: SensorDatasheetInfo, body: dict, package_overrides: dict):
    """Package Manager output for a parsed sensor: the Zephyr + Arduino driver files and,
    when the data sheet gave a package, its KiCad footprint and 3-D model. Nothing is written
    to boards/ (a sensor is not a board), so "files" stays empty."""
    try:
        outputs = build_sensor_framework_outputs(
            sensor,
            driver_name=body.get("driver_name"),
            compatible=body.get("compatible"),
            bus=body.get("bus"),
            custom_template=body.get("custom_template") or "",
            custom_template_path=body.get("custom_template_path") or "",
        )
    except Exception as exc:
        log.exception("Sensor package generation failed")
        return jsonify({"error": f"Generation failed: {exc}"}), 500

    artifacts = artifact_entries(outputs, "Package Manager")
    if isinstance(sensor.package, dict) and sensor.package.get("pins"):
        package_info = normalize_package(sensor.package, package_overrides)
        package_slug = str(package_info.get("name") or "package").replace("-", "").lower()
        component_name = f"{sensor.summary.part_number or 'sensor'}_{package_info.get('name') or 'package'}"
        artifacts.extend(artifact_entries({
            f"cad/{package_slug}/{package_slug}.kicad_mod": generate_kicad_footprint(package_info, component_name),
            f"cad/{package_slug}/{package_slug}.wrl": generate_wrl_model(package_info, component_name),
        }, "Package Manager"))

    return jsonify({"success": True, "job_kind": "sensor", "files": [], "artifacts": artifacts})


@app.route("/api/generated-packages")
def list_generated_packages():
    """List all .py board definition files in the boards/ directory."""
    boards_dir = _boards_dir()
    files = []
    for p in sorted(boards_dir.glob("*.py")):
        if p.name.startswith("_"):
            continue
        files.append({
            "filename": p.name,
            "module": p.stem,
            "size": p.stat().st_size,
        })
    return jsonify(files)


@app.route("/api/parse-jobs")
def list_parse_jobs():
    """List active parse jobs (PDF files that have been parsed)."""
    jobs = []
    for jid, job in _PARSED_JOBS.items():
        info = job["info"]
        jobs.append({
            "job_id": jid,
            "kind": "mcu",
            "filename": job["filename"],
            "soc": info.device.soc,
            "packages": [p.name for p in info.packages],
            "pin_count": len(info.pin_mux),
            "result": _datasheet_to_json(info),
        })
    return jsonify(jobs)


def _reload_boards():
    """Reload the board catalog to pick up newly generated definitions."""
    global BOARDS
    BOARDS = reload_boards()
    _BOARD_CACHE.clear()


# ── Module Configurator API ──────────────────────────────────────────

from src.module_registry import get_all_modules, get_module, build_module_config
from src.peripheral_registry import (
    get_all_peripheral_templates,
    get_peripheral_template,
    build_peripheral_instances,
    generate_peripheral_config,
)
from src.clock_registry import (
    clock_warnings,
    get_all_clock_trees,
    get_clock_tree,
    compute_frequencies,
    generate_clock_config,
)


@app.route("/api/modules", methods=["GET"])
def api_get_modules():
    """Return all available Zephyr module definitions."""
    return jsonify(get_all_modules())


@app.route("/api/generate-module-config", methods=["POST"])
def generate_module_config():
    """Generate prj.conf / Kconfig fragments from Module Configurator selections."""
    data = request.get_json(force=True)
    if "module" in data and "values" in data:
        modules_map = {data["module"]: data["values"]}
    else:
        modules_map = data.get("modules", {})
    try:
        return jsonify(build_module_config(modules_map))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


# ── Peripheral Configurator API ──────────────────────────────────────


@app.route("/api/peripheral-templates", methods=["GET"])
def api_get_peripheral_templates():
    """Return all available peripheral configuration templates."""
    return jsonify(get_all_peripheral_templates())


@app.route("/api/peripheral-instances/<board_name>", methods=["GET"])
def api_get_peripheral_instances(board_name: str):
    """Return board peripherals enriched with configuration templates.

    Merges board-specific peripheral instances (UART 0, SPI 1, etc.) with
    the generic configuration templates to produce a full list of
    configurable instances.
    """
    brd = _get_board(board_name)
    if brd is None:
        return jsonify({"error": f"Board '{board_name}' not found"}), 404

    frontend = board_to_frontend(brd)
    instances = build_peripheral_instances(frontend["peripherals"])
    return jsonify({
        "board": board_name,
        "soc": frontend["soc"],
        "package": frontend.get("package", ""),
        "instances": instances,
    })


@app.route("/api/generate-peripheral-config", methods=["POST"])
def api_generate_peripheral_config():
    """Generate DTS overlay + prj.conf from peripheral instance values.

    Expects JSON body:
    {
        "board": "mspm0g3507_48qfp",
        "instances": {
            "uart0": { "current-speed": 115200, "status": "okay", ... },
            "spi0":  { "clock-frequency": 4000000, ... },
            ...
        }
    }
    Returns: { "overlay": "...", "prj_conf": "..." }
    """
    data = request.get_json(force=True)
    board_name = data.get("board")
    inst_values = data.get("instances", {})

    if not board_name:
        return jsonify({"error": "Missing 'board' field"}), 400
    if not inst_values:
        return jsonify({"error": "No peripheral instances provided"}), 400

    brd = _get_board(board_name)
    if brd is None:
        return jsonify({"error": f"Board '{board_name}' not found"}), 404

    frontend = board_to_frontend(brd)
    result = generate_peripheral_config(inst_values, frontend["peripherals"])
    return jsonify(result)


# ── Clock System Configurator API ────────────────────────────────────


@app.route("/api/clock-trees", methods=["GET"])
def api_get_clock_trees():
    """Return summary list of all available clock trees."""
    return jsonify(get_all_clock_trees())


@app.route("/api/clock-tree/<tree_id>", methods=["GET"])
def api_get_clock_tree(tree_id: str):
    """Return the full clock tree definition for a given SoC."""
    tree = get_clock_tree(tree_id)
    if tree is None:
        return jsonify({"error": f"Clock tree '{tree_id}' not found"}), 404
    return jsonify(tree)


@app.route("/api/clock-frequencies", methods=["POST"])
def api_compute_clock_frequencies():
    """Compute resulting frequencies for a clock tree given user values.

    Expects JSON body:
        { "tree": "mspm0g3507", "values": { "sysosc-freq": 32000000, ... } }
    Returns: { "frequencies": { "node_id": freq_hz, ... } }
    """
    data = request.get_json(force=True)
    tree_id = data.get("tree")
    values = data.get("values", {})

    if not tree_id:
        return jsonify({"error": "Missing 'tree' field"}), 400

    freqs = compute_frequencies(tree_id, values)
    if not freqs:
        return jsonify({"error": f"Clock tree '{tree_id}' not found"}), 404
    return jsonify({"frequencies": freqs, "warnings": clock_warnings(tree_id, values)})


@app.route("/api/generate-clock-config", methods=["POST"])
def api_generate_clock_config():
    """Generate DTS overlay + prj.conf for clock configuration.

    Expects JSON body:
        { "tree": "mspm0g3507", "values": { "sysosc-freq": 32000000, ... } }
    Returns: { "overlay": "...", "prj_conf": "...", "frequencies": {...} }
    """
    data = request.get_json(force=True)
    tree_id = data.get("tree")
    values = data.get("values", {})

    if not tree_id:
        return jsonify({"error": "Missing 'tree' field"}), 400

    result = generate_clock_config(tree_id, values)
    if not result["overlay"] and not result["prj_conf"]:
        return jsonify({"error": f"Clock tree '{tree_id}' not found"}), 404
    return jsonify(result)


# ── Import / Parse existing overlay + conf ────────────────────────────

@app.route("/api/import-config", methods=["POST"])
def import_config():
    """
    Parse existing .overlay and prj.conf files back into pin configurator state.

    Accepts either JSON body:
        { "overlay": "...", "conf": "...", "board_name": "lp_mspm0g3507" }
    or multipart/form-data with files named 'overlay' and/or 'conf'.

    Returns the parsed pin assignments, peripherals, and Kconfig entries.
    """
    overlay_text = ""
    conf_text = ""
    board_name = ""

    if request.is_json:
        body = request.get_json(force=True)
        overlay_text = body.get("overlay", "")
        conf_text = body.get("conf", "")
        board_name = body.get("board_name", "")
    else:
        # Multipart file upload
        if "overlay" in request.files:
            overlay_text = request.files["overlay"].read().decode("utf-8", errors="replace")
            if not board_name:
                fname = request.files["overlay"].filename or ""
                board_name = fname.replace(".overlay", "").split("/")[-1].split("\\")[-1]
        if "conf" in request.files:
            conf_text = request.files["conf"].read().decode("utf-8", errors="replace")
        board_name = request.form.get("board_name", board_name)

    if not overlay_text and not conf_text:
        return jsonify({"error": "No overlay or conf content provided"}), 400

    result = parse_import(overlay_text, conf_text, board_name)
    return jsonify(import_result_to_json(result))


@app.route("/api/scan-project", methods=["POST"])
def scan_project():
    """
    Scan a Zephyr project directory for existing overlay and conf files.

    JSON body:
        { "project_path": "C:/path/to/app" }

    Finds all .overlay and .conf files in the project and its boards/ subdir.
    Returns a list of discovered files that can be imported.
    """
    body = request.get_json(force=True)
    project = pathlib.Path(body.get("project_path", ""))

    try:
        found = scan_zephyr_project(project)
    except FileNotFoundError:
        return jsonify({"error": f"Directory does not exist: {project}"}), 400

    return jsonify({"files": found})


# ── Datasheet auto-fetch for unknown MCUs ─────────────────────────────

@app.route("/api/identify-mcu", methods=["POST"])
def api_identify_mcu():
    """
    Identify vendor and get datasheet URLs for an MCU part number.

    JSON body:
        { "part_number": "MSPM0G3507" }

    Returns vendor info and candidate datasheet URLs without downloading.
    """
    body = request.get_json(force=True)
    pn = body.get("part_number", "").strip()

    if not pn:
        return jsonify({"error": "No part_number provided"}), 400

    # First check if we already have this board
    pn_lower = pn.lower().replace("-", "").replace("_", "")
    existing = None
    for bid in BOARDS:
        if bid.lower().replace("-", "").replace("_", "") == pn_lower:
            existing = bid
            break

    result = identify_vendor(pn)
    try:
        search_candidates = search_datasheet_candidates(pn, result, max_results=5)
    except Exception as exc:
        log.warning("Datasheet search preview failed for %s: %s", pn, exc)
        search_candidates = []

    return jsonify({
        "part_number": pn,
        "known": result is not None,
        "existing_board": existing,
        "vendor": result.vendor if result else None,
        "vendor_name": result.vendor_name if result else None,
        "family": result.family if result else None,
        "datasheet_urls": result.datasheet_urls if result else [],
        "search_candidates": search_candidates,
    })


@app.route("/api/fetch-datasheet", methods=["POST"])
def api_fetch_datasheet():
    """
    Download and parse a datasheet PDF for an MCU part number.

    JSON body:
        { "part_number": "MSPM0G3507", "url": "..."/optional }

    If url is provided, downloads from that URL directly.
    Otherwise auto-detects vendor and tries known URL patterns.
    After download, parses the PDF and stores the result as a parse job.
    """
    body = request.get_json(force=True)
    pn = body.get("part_number", "").strip()
    url = body.get("url", "").strip() or None

    if not pn:
        return jsonify({"error": "No part_number provided"}), 400

    upload_dir = _UPLOAD_DIR

    try:
        info, message = fetch_and_parse(pn, output_dir=upload_dir, url=url)
    except Exception as exc:
        log.exception("Datasheet fetch/parse failed for %s", pn)
        return jsonify({"error": f"Failed: {exc}"}), 500

    if info is None:
        return jsonify({"error": message}), 404

    validation_error = _validate_package_manager_parse(info)
    if validation_error:
        return jsonify({"error": validation_error}), 422

    # Store as a parse job so it can be used for package generation
    job_id = uuid.uuid4().hex[:12]
    _PARSED_JOBS[job_id] = {
        "filename": f"{pn}_datasheet.pdf",
        "upload_path": "",
        "info": info,
    }

    return jsonify({
        "job_id": job_id,
        "message": message,
        "part_number": pn,
        "result": _datasheet_to_json(info),
    })


# ── Driver Generator ─────────────────────────────────────────────────

@app.route("/api/driver-templates", methods=["GET"])
def api_driver_templates():
    """List available driver scaffolding templates."""
    templates = []
    for dt in DRIVER_TYPES:
        templates.append({
            "type": dt,
            "description": {
                "sensor": "Sensor API (sample_fetch / channel_get)",
                "gpio": "GPIO controller driver",
                "i2c": "I2C bus device driver",
                "spi": "SPI bus device driver",
                "uart": "UART serial driver",
                "pwm": "PWM output driver",
                "adc": "ADC channel driver",
                "custom": "Bare DEVICE_DT_INST_DEFINE skeleton",
            }.get(dt, dt),
        })
    return jsonify(templates)


@app.route("/api/generate-driver", methods=["POST"])
def api_generate_driver():
    """Generate Zephyr driver boilerplate from a specification.

    Request JSON:
        name:          str   driver name (e.g. "my_sensor")
        driver_type:   str   one of DRIVER_TYPES
        compatible:    str   DT compatible (e.g. "vendor,my-sensor")
        bus:           str   "i2c" | "spi" | "none"
        description:   str   human-readable description
        has_interrupt: bool  include IRQ boilerplate
        registers:     list  [{name, address, size, rw}, ...]
    """
    data = request.get_json(force=True)
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    try:
        spec = spec_from_json(data)
        drv = generate_driver(spec)
        return jsonify(driver_to_json(drv))
    except Exception as exc:
        log.exception("Driver generation failed")
        return jsonify({"error": str(exc)}), 500


# ── Sensor datasheet parsing ─────────────────────────────────────────

_SENSOR_JOBS: dict[str, dict] = {}


@app.route("/api/parse-sensor-pdf", methods=["POST"])
def parse_sensor_pdf():
    """Upload and parse a sensor/IC datasheet PDF for register map extraction.

    Accepts multipart/form-data with field 'pdf'.
    Returns the sensor info including register map, addresses, and device summary.
    """
    if "pdf" not in request.files:
        return jsonify({"error": "No 'pdf' file in request"}), 400

    f = request.files["pdf"]
    if not f.filename or not f.filename.lower().endswith(".pdf"):
        return jsonify({"error": "File must be a .pdf"}), 400

    safe_name = secure_filename(f.filename)
    job_id = uuid.uuid4().hex[:12]
    upload_path = _UPLOAD_DIR / f"{job_id}_{safe_name}"
    f.save(str(upload_path))

    try:
        info = parse_sensor_datasheet(str(upload_path), verbose=False)
    except Exception as exc:
        upload_path.unlink(missing_ok=True)
        log.exception("Sensor PDF parsing failed")
        return jsonify({"error": f"Sensor PDF parsing failed: {exc}"}), 500

    _SENSOR_JOBS[job_id] = {
        "filename": safe_name,
        "upload_path": str(upload_path),
        "info": info,
    }

    return jsonify({
        "job_id": job_id,
        "filename": safe_name,
        "result": sensor_info_to_json(info),
    })


@app.route("/api/sensor-jobs")
def list_sensor_jobs():
    """List all parsed sensor datasheet jobs."""
    jobs = []
    for jid, jdata in _SENSOR_JOBS.items():
        info: SensorDatasheetInfo = jdata["info"]
        jobs.append({
            "job_id": jid,
            "kind": "sensor",
            "filename": jdata["filename"],
            "part_number": info.summary.part_number,
            "vendor": info.summary.vendor_name,
            "sensor_type": info.summary.sensor_type,
            "register_count": len(info.register_map.registers),
            "i2c_addresses": [f"0x{a:02X}" for a in info.address.i2c_addresses],
            "protocol": info.address.protocol,
        })
    return jsonify(jobs)


@app.route("/api/sensor-job/<job_id>")
def get_sensor_job(job_id: str):
    """Get full parsed result for a sensor datasheet job."""
    if job_id not in _SENSOR_JOBS:
        return jsonify({"error": "Job not found"}), 404
    info = _SENSOR_JOBS[job_id]["info"]
    return jsonify({
        "job_id": job_id,
        "filename": _SENSOR_JOBS[job_id]["filename"],
        "result": sensor_info_to_json(info),
    })


@app.route("/api/sensor-job/<job_id>/header")
def get_sensor_header(job_id: str):
    """Generate C register-map header for a parsed sensor."""
    if job_id not in _SENSOR_JOBS:
        return jsonify({"error": "Job not found"}), 404
    info: SensorDatasheetInfo = _SENSOR_JOBS[job_id]["info"]
    prefix = request.args.get("prefix", "").strip()
    header_code = generate_register_header(info, prefix)
    return jsonify({
        "job_id": job_id,
        "filename": f"{(info.summary.part_number or 'sensor').lower()}_regs.h",
        "code": header_code,
    })


@app.route("/api/sensor-job/<job_id>/driver", methods=["POST"])
def generate_sensor_driver_from_job(job_id: str):
    """Generate a complete Zephyr driver from a parsed sensor datasheet.

    Merges the extracted register map into a driver_generator DriverSpec
    and returns the full generated driver.

    JSON body (all optional, overrides auto-detected values):
        name:          str  driver name (default: part_number)
        compatible:    str  DT compatible (default: "vendor,part")
        bus:           str  "i2c" | "spi" (default: auto-detected)
        has_interrupt:  bool  include IRQ boilerplate
        custom_template: str  optional template rendered with [[driver_name]]-style tokens
        custom_template_path: str  optional output path for the rendered custom template
    """
    if job_id not in _SENSOR_JOBS:
        return jsonify({"error": "Job not found"}), 404

    sensor: SensorDatasheetInfo = _SENSOR_JOBS[job_id]["info"]
    data = request.get_json(force=True) or {}

    # Auto-derive from sensor info
    part = sensor.summary.part_number or "sensor"
    vendor = sensor.summary.vendor or "vendor"
    drv_name = data.get("name", part.lower().replace("-", "_"))
    compat = data.get("compatible", f"{vendor},{part.lower()}")

    # Bus auto-detection
    bus = data.get("bus", "")
    if not bus:
        proto = sensor.address.protocol
        if "i2c" in proto:
            bus = "i2c"
        elif "spi" in proto:
            bus = "spi"
        else:
            bus = "i2c"  # safe default

    custom_template = str(data.get("custom_template", ""))
    custom_template_path = str(data.get("custom_template_path", ""))

    try:
        result = generate_sensor_driver_package(
            sensor,
            name=drv_name,
            compatible=compat,
            bus=bus,
            has_interrupt=data.get("has_interrupt", False),
            custom_template=custom_template,
            custom_template_path=custom_template_path,
        )
        if custom_template.strip() and "custom_template_output" not in result:
            from src.sensor_parser import _render_custom_driver_template

            result.update(_render_custom_driver_template(
                custom_template,
                info=sensor,
                driver_name=drv_name,
                compatible_name=compat,
                bus_name=bus,
                package=result,
                template_path=custom_template_path,
            ))

        package_info = sensor.package if isinstance(sensor.package, dict) and sensor.package else {
            "name": sensor.summary.part_number or "sensor-package",
            "pin_count": 0,
            "pins": [],
        }
        normalized_package = normalize_package(package_info)
        component_name = sensor.summary.part_number or sensor.summary.vendor_name or "sensor"
        package_slug = slugify(normalized_package["name"])
        component_slug = slugify(component_name)
        result.update({
            "kicad_footprint": generate_kicad_footprint(normalized_package, component_name),
            "kicad_footprint_path": f"cad/{package_slug}/{component_slug}.kicad_mod",
            "wrl_model": generate_wrl_model(normalized_package, component_name),
            "wrl_model_path": f"cad/{package_slug}/{component_slug}.wrl",
        })
        return jsonify(result)
    except Exception as exc:
        log.exception("Driver generation from sensor job failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/identify-sensor", methods=["POST"])
def api_identify_sensor():
    """Identify sensor vendor from a part number.

    JSON body: { "part_number": "BME280" }
    """
    body = request.get_json(force=True)
    pn = body.get("part_number", "").strip()
    if not pn:
        return jsonify({"error": "No part_number provided"}), 400

    result = identify_sensor(pn)
    return jsonify({
        "part_number": pn,
        "known": result is not None,
        "vendor": result[0] if result else None,
        "vendor_name": result[1] if result else None,
    })


# ── Entry point ──────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Zephyr Pin Configurator")
    parser.add_argument("--port", type=int, default=5100)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    print(f"\n  Zephyr Pin Configurator")
    print(f"  http://{args.host}:{args.port}\n")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
