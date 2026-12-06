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
import pdfplumber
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
from src.dts_generator import ExternalDeviceConfig, PinAssignment, PeripheralConfig, generate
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
from src.chsm_unified import generate_artifacts as chsm_generate_artifacts, normalize_machine as chsm_normalize_machine, validate_machine as chsm_validate_machine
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


LVGL_LAYOUT_FILE_VERSION = 1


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

_EXTERNAL_WIDGET_TYPE_MAP = {
    "button": "button",
    "btn": "button",
    "textbutton": "button",
    "iconbutton": "button",
    "imagebutton": "image-button",
    "imagebtn": "image-button",
    "label": "label",
    "text": "label",
    "textlabel": "label",
    "statictext": "label",
    "container": "container",
    "group": "container",
    "flexcontainer": "container",
    "panel": "panel",
    "rectangle": "panel",
    "rect": "panel",
    "card": "panel",
    "slider": "slider",
    "scale": "slider",
    "bar": "bar",
    "progress": "bar",
    "progressbar": "bar",
    "checkbox": "checkbox",
    "check": "checkbox",
    "checkbutton": "checkbox",
    "switch": "switch",
    "toggle": "switch",
    "dropdown": "dropdown",
    "combobox": "dropdown",
    "select": "dropdown",
    "textarea": "textarea",
    "textfield": "textarea",
    "textinput": "textarea",
    "lineedit": "textarea",
    "input": "textarea",
    "arc": "arc",
    "gauge": "arc",
    "meter": "arc",
    "chart": "chart",
    "graph": "chart",
    "roller": "roller",
    "list": "list",
    "led": "led",
    "keyboard": "keyboard",
    "image": "image",
    "img": "image",
    "bitmap": "image",
    "picture": "image",
}


def _slugify_identifier(value: object, fallback: str) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        raw = fallback
    cleaned = [ch if ch.isalnum() else "_" for ch in raw]
    collapsed = "".join(cleaned).strip("_") or fallback
    while "__" in collapsed:
        collapsed = collapsed.replace("__", "_")
    return collapsed


def _int_value(value: object, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _color_value(value: object, default: str) -> str:
    text = str(value or "").strip()
    if not text:
        return default
    if text.startswith("#"):
        return text
    if text.startswith("0x") and len(text) in (8, 10):
        return f"#{text[2:8]}"
    return default


def _extract_external_text(widget: dict[str, object], fallback: str) -> str:
    for key in ("text", "label", "caption", "title", "asset", "src", "source"):
        value = widget.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _extract_external_style_values(style_like: object) -> tuple[dict[str, object], list[str]]:
    values = {}
    refs = []
    if isinstance(style_like, dict):
        values["bg"] = _color_value(style_like.get("background") or style_like.get("bg") or style_like.get("fillColor"), "")
        values["color"] = _color_value(style_like.get("color") or style_like.get("textColor") or style_like.get("fg"), "")
        radius_raw = style_like.get("radius") or style_like.get("borderRadius")
        if radius_raw is not None:
            values["radius"] = _int_value(radius_raw, 0)
        ref = style_like.get("id") or style_like.get("name") or style_like.get("style")
        if ref:
            refs.append(_slugify_identifier(ref, "style"))
    elif isinstance(style_like, str) and style_like.strip():
        refs.append(_slugify_identifier(style_like, "style"))
    cleaned = {key: value for key, value in values.items() if value not in ("", None)}
    return cleaned, refs


def _convert_external_shared_styles(payload: dict[str, object]) -> list[dict[str, object]]:
    shared_styles = []
    for index, style in enumerate(payload.get("styles") or [], start=1):
        if not isinstance(style, dict):
            continue
        style_id = _slugify_identifier(style.get("id") or style.get("name"), f"style_{index}")
        values, _ = _extract_external_style_values(style)
        shared_styles.append({
            "id": style_id,
            "name": str(style.get("name") or style.get("id") or style_id),
            "part": str(style.get("part") or "LV_PART_MAIN"),
            "state": str(style.get("state") or "default"),
            "values": values,
        })
    return shared_styles


def _map_external_widget_type(raw_type: object) -> str:
    normalized = _slugify_identifier(raw_type, "panel").replace("_", "")
    return _EXTERNAL_WIDGET_TYPE_MAP.get(normalized, "panel")


def _convert_external_widget(widget: dict[str, object], screen_index: int, widget_index: int) -> list[dict[str, object]]:
    widget_type = _map_external_widget_type(widget.get("type") or widget.get("kind") or widget.get("widgetType"))
    base_name = _slugify_identifier(widget.get("name") or widget.get("id") or widget.get("label"), f"{widget_type}_{widget_index}")
    style_values, inline_refs = _extract_external_style_values(widget.get("style"))
    explicit_values, explicit_refs = _extract_external_style_values(widget.get("styles"))
    style_refs = []
    for ref in [*(inline_refs or []), *(explicit_refs or []), *[_slugify_identifier(value, "style") for value in (widget.get("styleId"), widget.get("styleName")) if value]]:
        if ref and ref not in style_refs:
            style_refs.append(ref)

    node = {
        "id": f"{widget_type}_{screen_index}_{widget_index}",
        "type": widget_type,
        "name": base_name,
        "text": _extract_external_text(widget, base_name.replace("_", " ").title()),
        "x": _int_value(widget.get("x") or widget.get("left"), 16),
        "y": _int_value(widget.get("y") or widget.get("top"), 16),
        "w": _int_value(widget.get("width") or widget.get("w"), 160 if widget_type != "label" else 180),
        "h": _int_value(widget.get("height") or widget.get("h"), 56 if widget_type == "button" else 44),
        "bg": _color_value(widget.get("background") or widget.get("bg") or style_values.get("bg") or explicit_values.get("bg"), "#334155" if widget_type != "button" else "#2563eb"),
        "color": _color_value(widget.get("color") or widget.get("textColor") or style_values.get("color") or explicit_values.get("color"), "#f8fafc"),
        "radius": _int_value(widget.get("radius") or widget.get("borderRadius") or style_values.get("radius") or explicit_values.get("radius"), 14),
        "action": "none",
        "targetScreenId": "",
        "transition": "move_left",
        "transitionDuration": 220,
        "styleMode": "shared" if style_refs else "local",
        "styleRefs": style_refs,
        "styles": {},
    }

    navigation = widget.get("navigation") if isinstance(widget.get("navigation"), dict) else {}
    target = widget.get("targetScreenId") or widget.get("targetPage") or navigation.get("target") or navigation.get("page")
    if target:
        node["action"] = "goto"
        node["targetScreenId"] = _slugify_identifier(target, "screen_root")
        transition = widget.get("transition") or navigation.get("transition")
        if transition:
            node["transition"] = _slugify_identifier(transition, "move_left")
        duration = widget.get("transitionDuration") or navigation.get("duration")
        if duration is not None:
            node["transitionDuration"] = _int_value(duration, 220)

    children = []
    for child_index, child in enumerate(widget.get("children") or widget.get("widgets") or [], start=1):
        if isinstance(child, dict):
            children.extend(_convert_external_widget(child, screen_index, widget_index * 100 + child_index))

    return [node, *children]


def _convert_external_pages_schema(payload: dict[str, object]) -> dict[str, object]:
    pages = payload.get("pages") or payload.get("screens")
    if not isinstance(pages, list) or not pages:
        raise ValueError("External GUI schema must contain a non-empty pages array")

    default_width = _int_value(payload.get("width") or payload.get("displayWidth"), 480)
    default_height = _int_value(payload.get("height") or payload.get("displayHeight"), 272)
    screens = []
    for index, page in enumerate(pages, start=1):
        if not isinstance(page, dict):
            continue
        screen_id = _slugify_identifier(page.get("id") or page.get("name"), f"screen_{index}")
        widgets = []
        for widget_index, widget in enumerate(page.get("widgets") or page.get("children") or [], start=1):
            if isinstance(widget, dict):
                widgets.extend(_convert_external_widget(widget, index, widget_index))
        screens.append({
            "id": screen_id,
            "type": "screen",
            "name": screen_id,
            "text": str(page.get("title") or page.get("name") or f"Screen {index}"),
            "x": 0,
            "y": 0,
            "w": _int_value(page.get("width") or page.get("w"), default_width),
            "h": _int_value(page.get("height") or page.get("h"), default_height),
            "bg": _color_value(page.get("background") or page.get("bg"), "#0f172a"),
            "color": _color_value(page.get("color") or page.get("textColor"), "#f8fafc"),
            "radius": _int_value(page.get("radius") or page.get("borderRadius"), 24),
            "entryActionName": str(page.get("entryActionName") or ""),
            "styleRefs": [],
            "styles": {},
            "nodes": widgets,
        })

    if not screens:
        raise ValueError("External GUI schema did not produce any importable pages")

    startup = payload.get("startupPage") or payload.get("startupScreenId") or payload.get("initialPage") or screens[0]["id"]
    startup_id = _slugify_identifier(startup, screens[0]["id"])
    if not any(screen["id"] == startup_id for screen in screens):
        startup_id = screens[0]["id"]

    preset = "dashboard"
    if default_width <= 260 and default_height <= 260:
        preset = "watch"
    elif default_width >= 760:
        preset = "panel"
    elif default_width <= 380 and default_height >= 500:
        preset = "phone"

    return {
        "preset": preset,
        "currentScreenId": startup_id,
        "startupScreenId": startup_id,
        "selectedId": startup_id,
        "selectedStyleId": "",
        "styleSchemaVersion": 1,
        "sharedStyles": _convert_external_shared_styles(payload),
        "simulation": {
            "running": False,
            "activeScreenId": startup_id,
            "log": ["Simulation is idle."],
        },
        "screens": screens,
    }


def _extract_lvgl_layout(payload):
    """Extract an LVGL layout from supported wrapper formats."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object containing an LVGL layout")

    if isinstance(payload.get("lvgl_layout"), dict):
        return _extract_lvgl_layout(payload["lvgl_layout"])

    if isinstance(payload.get("layout"), dict):
        return _extract_lvgl_layout(payload["layout"])

    if isinstance(payload.get("state"), dict):
        return _extract_lvgl_layout(payload["state"])

    if isinstance(payload.get("pages"), list):
        return _convert_external_pages_schema(payload)

    if isinstance(payload.get("screens"), list) or isinstance(payload.get("nodes"), list):
        return payload

    raise ValueError("JSON does not contain an LVGL layout. Expected lvgl_layout, layout, state, screens, or nodes.")



_GUI_PROJECT_TEXT_SUFFIXES = {
    ".json", ".lvgl", ".zpinproj", ".eez-project", ".slint", ".qml", ".ui",
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".ino", ".txt", ".xml",
}
_GUI_PROJECT_SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "build", "dist", "out", ".pio", ".vscode",
    "__pycache__", ".pytest_cache", "CMakeFiles", "Generated", "generated_assets",
}
_GUI_PROJECT_MAX_FILES = 240
_GUI_PROJECT_MAX_TEXT_BYTES = 2_000_000


def _decode_gui_project_text(data: bytes, source: str) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _gui_project_file_supported(name: str) -> bool:
    suffix = pathlib.Path(name).suffix.lower()
    return suffix in _GUI_PROJECT_TEXT_SUFFIXES or suffix == ".zip"


def _scan_gui_project_zip_bytes(data: bytes, source: str) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in sorted(archive.infolist(), key=lambda entry: entry.filename.lower()):
            if info.is_dir() or len(files) >= _GUI_PROJECT_MAX_FILES:
                continue
            parts = pathlib.PurePosixPath(info.filename).parts
            if any(part in _GUI_PROJECT_SKIP_DIRS for part in parts):
                continue
            if not _gui_project_file_supported(info.filename) or pathlib.Path(info.filename).suffix.lower() == ".zip":
                continue
            if info.file_size > _GUI_PROJECT_MAX_TEXT_BYTES:
                continue
            content = _decode_gui_project_text(archive.read(info), f"{source}:{info.filename}")
            files.append({"relative": info.filename, "path": f"{source}:{info.filename}", "content": content})
    return files


def _scan_gui_project_directory(project: pathlib.Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for file_path in sorted(project.rglob("*")):
        if len(files) >= _GUI_PROJECT_MAX_FILES:
            break
        if not file_path.is_file():
            continue
        try:
            relative_path = file_path.relative_to(project)
        except ValueError:
            relative_path = pathlib.Path(file_path.name)
        if any(part in _GUI_PROJECT_SKIP_DIRS for part in relative_path.parts):
            continue
        if not _gui_project_file_supported(file_path.name) or file_path.suffix.lower() == ".zip":
            continue
        try:
            if file_path.stat().st_size > _GUI_PROJECT_MAX_TEXT_BYTES:
                continue
            content = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files.append({"relative": str(relative_path).replace(os.sep, "/"), "path": str(file_path), "content": content})
    return files


def _read_gui_project_sources(body: dict[str, object]) -> tuple[list[dict[str, str]], str]:
    files: list[dict[str, str]] = []

    uploaded_files = body.get("files")
    if isinstance(uploaded_files, list) and uploaded_files:
        source_name = str(body.get("source") or "uploaded GUI project files")
        for index, item in enumerate(uploaded_files, start=1):
            if not isinstance(item, dict):
                continue
            name = str(item.get("relative") or item.get("webkitRelativePath") or item.get("name") or f"uploaded_{index}")
            encoded = str(item.get("binary_base64") or "").strip()
            if encoded and pathlib.Path(name).suffix.lower() == ".zip":
                try:
                    files.extend(_scan_gui_project_zip_bytes(base64.b64decode(encoded, validate=True), name))
                except (ValueError, zipfile.BadZipFile) as exc:
                    raise ValueError(f"Invalid ZIP GUI project upload {name}: {exc}") from exc
                continue
            if "content" in item:
                content = str(item.get("content") or "")
            elif encoded:
                try:
                    content = _decode_gui_project_text(base64.b64decode(encoded, validate=True), name)
                except ValueError as exc:
                    raise ValueError(f"Invalid base64 GUI project upload {name}") from exc
            else:
                continue
            if _gui_project_file_supported(name) and len(content.encode("utf-8", errors="ignore")) <= _GUI_PROJECT_MAX_TEXT_BYTES:
                files.append({"relative": name.replace("\\", "/"), "path": name, "content": content})
        if files:
            return files[:_GUI_PROJECT_MAX_FILES], source_name

    text = str(body.get("text", "") or "")
    if text.strip():
        filename = str(body.get("filename") or "pasted_gui_project.txt")
        return [{"relative": filename, "path": filename, "content": text}], "pasted GUI project"

    file_path = str(body.get("file_path", "") or body.get("project_path", "") or "").strip()
    if file_path:
        path = pathlib.Path(file_path)
        if path.is_dir():
            files = _scan_gui_project_directory(path)
            if not files:
                raise ValueError(f"No supported GUI project files found in: {path}")
            return files, f"GUI project {path}"
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        if path.suffix.lower() == ".zip":
            return _scan_gui_project_zip_bytes(path.read_bytes(), str(path)), f"GUI project archive {path}"
        if path.stat().st_size > _GUI_PROJECT_MAX_TEXT_BYTES:
            raise ValueError(f"GUI project file is too large for text import: {path}")
        return [{"relative": path.name, "path": str(path), "content": path.read_text(encoding="utf-8", errors="replace")}], str(path)

    url = str(body.get("url", "") or "").strip()
    if url:
        with urllib.request.urlopen(url, timeout=12) as response:
            data = response.read()
            if url.lower().split("?", 1)[0].endswith(".zip"):
                return _scan_gui_project_zip_bytes(data, url), url
            charset = response.headers.get_content_charset() or "utf-8"
            return [{"relative": pathlib.PurePosixPath(url.split("?", 1)[0]).name or "remote_gui_project.txt", "path": url, "content": data.decode(charset, errors="replace")}], url

    raise ValueError("Provide GUI project text, files, file_path/project_path, or url")


def _layout_screen(width: int, height: int, name: str = "screen_main", *, bg: str = "#0f172a") -> dict[str, object]:
    screen_id = _slugify_identifier(name, "screen_main")
    return {
        "id": screen_id,
        "type": "screen",
        "name": screen_id,
        "text": name.replace("_", " ").title(),
        "x": 0,
        "y": 0,
        "w": max(1, _int_value(width, 320)),
        "h": max(1, _int_value(height, 240)),
        "bg": _color_value(bg, "#0f172a"),
        "color": "#f8fafc",
        "radius": 0,
        "entryActionName": "",
        "styleRefs": [],
        "styles": {},
        "nodes": [],
    }


def _make_import_layout(screens: list[dict[str, object]], *, source: str, detected_format: str, files: list[str] | None = None, warnings: list[str] | None = None, extras: dict[str, object] | None = None) -> dict[str, object]:
    if not screens:
        screens = [_layout_screen(320, 240)]
    startup_id = str(screens[0].get("id") or "screen_main")
    max_width = max((_int_value(screen.get("w"), 0) for screen in screens), default=320)
    max_height = max((_int_value(screen.get("h"), 0) for screen in screens), default=240)
    layout: dict[str, object] = {
        "preset": _lvgl_preset_for_resolution(max_width, max_height),
        "currentScreenId": startup_id,
        "startupScreenId": startup_id,
        "selectedId": startup_id,
        "selectedStyleId": "",
        "styleSchemaVersion": 1,
        "sharedStyles": [],
        "simulation": {
            "running": False,
            "activeScreenId": startup_id,
            "log": [f"Imported GUI project from {source}."],
        },
        "importMeta": {
            "kind": "gui-project",
            "source": source,
            "detectedFormat": detected_format,
            "files": files or [],
            "warnings": warnings or [],
        },
        "screens": screens,
    }
    if extras:
        layout.update(extras)
    return layout


def _attach_gui_import_meta(layout: dict[str, object], *, source: str, detected_format: str, files: list[str], warnings: list[str] | None = None) -> dict[str, object]:
    result = deepcopy(layout)
    if not isinstance(result.get("screens"), list) and isinstance(result.get("nodes"), list):
        result = _extract_lvgl_layout(result)
    screens = result.get("screens") if isinstance(result.get("screens"), list) else []
    startup = str(result.get("startupScreenId") or result.get("currentScreenId") or (screens[0].get("id") if screens and isinstance(screens[0], dict) else "screen_root"))
    result.setdefault("preset", _lvgl_preset_for_resolution(_int_value(screens[0].get("w"), 320) if screens else 320, _int_value(screens[0].get("h"), 240) if screens else 240))
    result.setdefault("currentScreenId", startup)
    result.setdefault("startupScreenId", startup)
    result.setdefault("selectedId", startup)
    result.setdefault("selectedStyleId", "")
    result.setdefault("styleSchemaVersion", 1)
    result.setdefault("sharedStyles", [])
    result.setdefault("simulation", {"running": False, "activeScreenId": startup, "log": [f"Imported GUI project from {source}."]})
    result["importMeta"] = {
        "kind": "gui-project",
        "source": source,
        "detectedFormat": detected_format,
        "files": files,
        "warnings": warnings or [],
    }
    return result


def _parse_json_gui_file(content: str, source: str, file_name: str) -> dict[str, object] | None:
    try:
        payload = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        layout = _extract_lvgl_layout(payload)
    except ValueError:
        return None
    return _attach_gui_import_meta(layout, source=source, detected_format="json", files=[file_name])


def _extract_string_literal(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text[0] in {'\"', "'"}:
        try:
            return json.loads(text.replace("'", '"') if text[0] == "'" else text)
        except Exception:
            return text.strip('"\'')
    return text


def _lvgl_widget_type_from_ctor(ctor: str) -> str:
    raw = ctor.replace("lv_", "", 1).replace("_create", "")
    return _EXTERNAL_WIDGET_TYPE_MAP.get(raw.replace("_", ""), "container")


def _parse_lvgl_c_sources(files: list[dict[str, str]], source: str) -> dict[str, object] | None:
    c_files = [item for item in files if pathlib.Path(item["relative"]).suffix.lower() in {".c", ".cc", ".cpp", ".cxx", ".ino", ".h", ".hpp"}]
    combined = "\n".join(item["content"] for item in c_files if "lv_" in item.get("content", ""))
    if "lv_" not in combined:
        return None

    objects: dict[str, dict[str, object]] = {}
    parents: dict[str, str] = {}
    screens: dict[str, dict[str, object]] = {}
    order: list[str] = []

    create_pattern = re.compile(r'(?:lv_obj_t\s*\*\s*)?(\w+)\s*=\s*(lv_\w+_create|lv_obj_create)\s*\(([^)]*)\)')
    for match in create_pattern.finditer(combined):
        var_name, ctor, parent = match.group(1), match.group(2), match.group(3).strip()
        if var_name in objects or var_name in screens:
            continue
        is_screen = parent in {"NULL", "0"} or parent.startswith("lv_scr_act") or var_name.lower() in {"screen", "scr", "ui_screen"}
        if is_screen:
            screen = _layout_screen(320, 240, var_name)
            screens[var_name] = screen
            order.append(var_name)
        else:
            widget_type = _lvgl_widget_type_from_ctor(ctor)
            node = {
                "id": _slugify_identifier(var_name, f"{widget_type}_{len(objects) + 1}"),
                "type": widget_type,
                "name": _slugify_identifier(var_name, f"{widget_type}_{len(objects) + 1}"),
                "text": var_name.replace("_", " ").title(),
                "x": 16,
                "y": 16 + len(objects) * 16,
                "w": 160 if widget_type != "label" else 180,
                "h": 56 if widget_type == "button" else 44,
                "bg": "#334155" if widget_type != "button" else "#2563eb",
                "color": "#f8fafc",
                "radius": 14,
                "action": "none",
                "targetScreenId": "",
                "transition": "move_left",
                "transitionDuration": 220,
                "styleMode": "local",
                "styleRefs": [],
                "styles": {},
            }
            objects[var_name] = node
            parents[var_name] = parent.split(",", 1)[0].strip()

    if not screens:
        screens["screen_main"] = _layout_screen(320, 240, "screen_main")
        order.append("screen_main")

    def set_node_attr(var: str, key: str, value: object) -> None:
        if var in screens:
            screens[var][key] = value
        elif var in objects:
            objects[var][key] = value

    for var, x, y in re.findall(r'lv_obj_set_pos\s*\(\s*(\w+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)', combined):
        set_node_attr(var, "x", _int_value(x, 0))
        set_node_attr(var, "y", _int_value(y, 0))
    for var, x, y in re.findall(r'lv_obj_align\s*\(\s*(\w+)\s*,\s*LV_ALIGN_[A-Z0-9_]+\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)', combined):
        set_node_attr(var, "x", max(0, _int_value(x, 0)))
        set_node_attr(var, "y", max(0, _int_value(y, 0)))
    for var, w, h in re.findall(r'lv_obj_set_size\s*\(\s*(\w+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', combined):
        set_node_attr(var, "w", _int_value(w, 160))
        set_node_attr(var, "h", _int_value(h, 44))
    for var, w in re.findall(r'lv_obj_set_width\s*\(\s*(\w+)\s*,\s*(\d+)\s*\)', combined):
        set_node_attr(var, "w", _int_value(w, 160))
    for var, h in re.findall(r'lv_obj_set_height\s*\(\s*(\w+)\s*,\s*(\d+)\s*\)', combined):
        set_node_attr(var, "h", _int_value(h, 44))
    for var, color in re.findall(r'lv_obj_set_style_bg_color\s*\(\s*(\w+)\s*,\s*lv_color_hex\s*\(\s*0x([0-9A-Fa-f]{6})\s*\)', combined):
        set_node_attr(var, "bg", f"#{color.upper()}")
    for var, color in re.findall(r'lv_obj_set_style_text_color\s*\(\s*(\w+)\s*,\s*lv_color_hex\s*\(\s*0x([0-9A-Fa-f]{6})\s*\)', combined):
        set_node_attr(var, "color", f"#{color.upper()}")
    for var, radius in re.findall(r'lv_obj_set_style_radius\s*\(\s*(\w+)\s*,\s*(\d+)\s*,', combined):
        set_node_attr(var, "radius", _int_value(radius, 0))

    text_setters = [
        r'lv_label_set_text\s*\(\s*(\w+)\s*,\s*((?:"(?:\\.|[^"])*")|(?:\'[^\']*\'))\s*\)',
        r'lv_checkbox_set_text\s*\(\s*(\w+)\s*,\s*((?:"(?:\\.|[^"])*")|(?:\'[^\']*\'))\s*\)',
        r'lv_textarea_set_text\s*\(\s*(\w+)\s*,\s*((?:"(?:\\.|[^"])*")|(?:\'[^\']*\'))\s*\)',
    ]
    for pattern in text_setters:
        for var, literal in re.findall(pattern, combined):
            text_value = _extract_string_literal(literal)
            if var in objects and objects[var].get("type") == "label":
                parent = parents.get(var, "")
                if parent in objects and objects[parent].get("type") in {"button", "panel", "container"}:
                    objects[parent]["text"] = text_value
                    objects[var]["_skip"] = True
                    continue
            set_node_attr(var, "text", text_value)
    for var, literal in re.findall(r'lv_dropdown_set_options\s*\(\s*(\w+)\s*,\s*((?:"(?:\\.|[^"])*")|(?:\'[^\']*\'))\s*\)', combined):
        set_node_attr(var, "options", _extract_string_literal(literal))
    for var, literal in re.findall(r'lv_textarea_set_placeholder_text\s*\(\s*(\w+)\s*,\s*((?:"(?:\\.|[^"])*")|(?:\'[^\']*\'))\s*\)', combined):
        set_node_attr(var, "placeholder", _extract_string_literal(literal))
    for var, min_value, max_value in re.findall(r'lv_(?:slider|bar|arc)_set_range\s*\(\s*(\w+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)', combined):
        set_node_attr(var, "min", _int_value(min_value, 0))
        set_node_attr(var, "max", _int_value(max_value, 100))
    for var, value in re.findall(r'lv_(?:slider|bar|arc)_set_value\s*\(\s*(\w+)\s*,\s*(-?\d+)\s*,', combined):
        set_node_attr(var, "value", _int_value(value, 0))
    for var in re.findall(r'lv_obj_add_state\s*\(\s*(\w+)\s*,\s*LV_STATE_CHECKED\s*\)', combined):
        set_node_attr(var, "checked", True)

    first_screen_key = order[0]
    for var, node in objects.items():
        if node.get("_skip"):
            continue
        parent = parents.get(var, "")
        screen_key = parent if parent in screens else first_screen_key
        screens[screen_key].setdefault("nodes", []).append({k: v for k, v in node.items() if not str(k).startswith("_")})

    # Grow inferred screen bounds to contain imported widgets when no explicit display size was present.
    for screen in screens.values():
        max_x = max((_int_value(node.get("x"), 0) + _int_value(node.get("w"), 0) for node in screen.get("nodes", [])), default=_int_value(screen.get("w"), 320))
        max_y = max((_int_value(node.get("y"), 0) + _int_value(node.get("h"), 0) for node in screen.get("nodes", [])), default=_int_value(screen.get("h"), 240))
        screen["w"] = max(_int_value(screen.get("w"), 320), min(4096, max_x + 16))
        screen["h"] = max(_int_value(screen.get("h"), 240), min(4096, max_y + 16))

    if not any(screen.get("nodes") for screen in screens.values()):
        return None
    return _make_import_layout(list(screens.values()), source=source, detected_format="lvgl-c", files=[item["relative"] for item in c_files if "lv_" in item.get("content", "")][:12])


def _parse_css_color(token: str, default: str = "#334155") -> str:
    text = str(token or "").strip().strip('"\'')
    return _color_value(text, default)


def _parse_key_value_block(block: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for match in re.finditer(r'([A-Za-z][A-Za-z0-9_-]*)\s*:\s*("(?:\\.|[^"])*"|#[0-9A-Fa-f]{6}|-?\d+(?:\.\d+)?(?:px)?|true|false)', block):
        values[match.group(1)] = match.group(2)
    return values


def _parse_slint_sources(files: list[dict[str, str]], source: str) -> dict[str, object] | None:
    slint_files = [item for item in files if pathlib.Path(item["relative"]).suffix.lower() == ".slint"]
    if not slint_files:
        return None
    text = "\n".join(item["content"] for item in slint_files)
    if "inherits Window" not in text and "component" not in text:
        return None
    width = _first_resolution_value(text, [r'\bwidth\s*:\s*(\d+)px', r'\bwidth\s*:\s*(\d+)']) or 320
    height = _first_resolution_value(text, [r'\bheight\s*:\s*(\d+)px', r'\bheight\s*:\s*(\d+)']) or 240
    bg_match = re.search(r'\bbackground\s*:\s*(#[0-9A-Fa-f]{6})', text)
    screen = _layout_screen(width, height, "slint_screen", bg=bg_match.group(1) if bg_match else "#0f172a")
    nodes: list[dict[str, object]] = []
    widget_pattern = re.compile(r'\b(Button|CheckBox|LineEdit|ProgressIndicator|Text|Rectangle)\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}', re.DOTALL)
    for index, match in enumerate(widget_pattern.finditer(text), start=1):
        kind, block = match.group(1), match.group(2)
        if index == 1 and kind == "Rectangle" and "inherits Window" in text[:match.start()]:
            continue
        values = _parse_key_value_block(block)
        node_type = {
            "Button": "button",
            "CheckBox": "checkbox",
            "LineEdit": "textarea",
            "ProgressIndicator": "bar",
            "Text": "label",
            "Rectangle": "panel",
        }.get(kind, "panel")
        text_match = re.search(r'\btext\s*:\s*("(?:\\.|[^"])*")', block)
        nested_text = re.search(r'Text\s*\{[^{}]*\btext\s*:\s*("(?:\\.|[^"])*")', block, re.DOTALL)
        label = _extract_string_literal((text_match or nested_text).group(1)) if (text_match or nested_text) else kind
        node = {
            "id": f"{node_type}_{index}",
            "type": node_type,
            "name": f"{node_type}_{index}",
            "text": label,
            "x": _int_value(str(values.get("x", "16")).replace("px", ""), 16),
            "y": _int_value(str(values.get("y", str(16 + index * 8))).replace("px", ""), 16 + index * 8),
            "w": _int_value(str(values.get("width", "160")).replace("px", ""), 160),
            "h": _int_value(str(values.get("height", "44")).replace("px", ""), 44),
            "bg": _parse_css_color(values.get("background", "#334155")),
            "color": _parse_css_color(values.get("color", "#f8fafc"), "#f8fafc"),
            "radius": _int_value(str(values.get("border-radius", "8")).replace("px", ""), 8),
            "styleMode": "local",
            "styleRefs": [],
            "styles": {},
        }
        if node_type == "checkbox":
            node["checked"] = str(values.get("checked", "false")).lower() == "true"
        if node_type == "bar":
            node["value"] = int(round(float(str(values.get("progress", "0")).replace("px", "") or 0) * 100))
            node["min"] = 0
            node["max"] = 100
        if node_type == "textarea":
            placeholder = re.search(r'placeholder-text\s*:\s*("(?:\\.|[^"])*")', block)
            if placeholder:
                node["placeholder"] = _extract_string_literal(placeholder.group(1))
        nodes.append(node)
    if not nodes:
        return None
    screen["nodes"] = nodes
    return _make_import_layout([screen], source=source, detected_format="slint", files=[item["relative"] for item in slint_files])


def _parse_qml_sources(files: list[dict[str, str]], source: str) -> dict[str, object] | None:
    qml_files = [item for item in files if pathlib.Path(item["relative"]).suffix.lower() == ".qml"]
    if not qml_files:
        return None
    text = "\n".join(item["content"] for item in qml_files)
    if "import QtQuick" not in text and "Rectangle" not in text:
        return None
    width = _first_resolution_value(text, [r'\bwidth\s*:\s*(\d+)']) or 320
    height = _first_resolution_value(text, [r'\bheight\s*:\s*(\d+)']) or 240
    root_bg = re.search(r'\bcolor\s*:\s*"(#[0-9A-Fa-f]{6})"', text)
    screen = _layout_screen(width, height, "qml_screen", bg=root_bg.group(1) if root_bg else "#0f172a")
    nodes: list[dict[str, object]] = []

    def append_node(kind: str, block: str) -> None:
        values = _parse_key_value_block(block)
        node_type = {
            "Rectangle": "panel",
            "Button": "button",
            "Switch": "switch",
            "CheckBox": "checkbox",
            "TextInput": "textarea",
            "TextField": "textarea",
            "Slider": "slider",
            "ProgressBar": "bar",
            "Text": "label",
        }.get(kind, "panel")
        if kind == "Rectangle" and "x" not in values and "y" not in values:
            # Root container, not a recoverable child widget.
            return
        text_match = re.search(r'\btext\s*:\s*"((?:\\.|[^"])*)"', block)
        nested_text = re.search(r'Text\s*\{[^{}]*\btext\s*:\s*"((?:\\.|[^"])*)"', block, re.DOTALL)
        label = (text_match or nested_text).group(1) if (text_match or nested_text) else kind
        index = len(nodes) + 1
        node = {
            "id": f"{node_type}_{index}",
            "type": node_type,
            "name": f"{node_type}_{index}",
            "text": label,
            "x": _int_value(values.get("x"), 16),
            "y": _int_value(values.get("y"), 16 + index * 8),
            "w": _int_value(values.get("width"), 160),
            "h": _int_value(values.get("height"), 44),
            "bg": _parse_css_color(values.get("color", "#334155")),
            "color": "#f8fafc",
            "radius": _int_value(values.get("radius"), 8),
            "styleMode": "local",
            "styleRefs": [],
            "styles": {},
        }
        if node_type in {"switch", "checkbox"}:
            node["checked"] = str(values.get("checked", "false")).strip().lower() == "true"
        if node_type in {"slider", "bar"}:
            node["value"] = _int_value(values.get("value"), 0)
            node["min"] = _int_value(values.get("from"), 0)
            node["max"] = _int_value(values.get("to"), 100)
        nodes.append(node)

    for match in re.finditer(r'\b(Button|Switch|CheckBox|TextInput|TextField|Slider|ProgressBar|Text)\s*\{([^{}]*)\}', text, re.DOTALL):
        append_node(match.group(1), match.group(2))
    for match in re.finditer(r'\bRectangle\s*\{([^{}]*(?:Text\s*\{[^{}]*\}[^{}]*)?)\}', text, re.DOTALL):
        append_node("Rectangle", match.group(1))

    if not nodes:
        return None
    screen["nodes"] = nodes
    return _make_import_layout([screen], source=source, detected_format="qml", files=[item["relative"] for item in qml_files])

def _rgb565_to_hex(token: str) -> str:
    try:
        value = int(str(token).strip(), 16)
    except ValueError:
        return "#334155"
    red = int(round(((value >> 11) & 0x1F) * 255 / 31))
    green = int(round(((value >> 5) & 0x3F) * 255 / 63))
    blue = int(round((value & 0x1F) * 255 / 31))
    return f"#{red:02X}{green:02X}{blue:02X}"


def _parse_draw_code_sources(files: list[dict[str, str]], source: str) -> dict[str, object] | None:
    code_files = [item for item in files if pathlib.Path(item["relative"]).suffix.lower() in {".ino", ".c", ".cpp", ".cc", ".cxx"}]
    text = "\n".join(item["content"] for item in code_files)
    if "fillRoundRect" not in text and "drawRFrame" not in text and "GUI_FillRoundedRect" not in text:
        return None
    nodes = []
    patterns = [
        re.compile(r'(?:tft\.|gfx->)fillRoundRect\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(0x[0-9A-Fa-f]+)', re.DOTALL),
        re.compile(r'GUI_FillRoundedRect\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', re.DOTALL),
        re.compile(r'u8g2\.drawRFrame\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', re.DOTALL),
    ]
    for pattern in patterns:
        for match in pattern.finditer(text):
            groups = match.groups()
            x, y, w, h, radius = map(lambda value: _int_value(value, 0), groups[:5])
            color = _rgb565_to_hex(groups[5]) if len(groups) > 5 else "#334155"
            tail = text[match.end(): match.end() + 320]
            text_match = re.search(r'(?:drawString|print|drawStr|GUI_DispStringAt)\s*\(\s*"((?:\\.|[^"])*)"', tail)
            label = text_match.group(1) if text_match else f"Widget {len(nodes) + 1}"
            node_type = "button" if 32 <= h <= 72 and w <= 220 and any(word in label.lower() for word in ("ok", "start", "stop", "apply", "back", "next")) else "panel"
            if ": on" in label.lower() or ": off" in label.lower():
                node_type = "switch"
            if ": " in label and node_type == "panel" and any(ch.isdigit() for ch in label):
                node_type = "bar"
            nodes.append({
                "id": f"{node_type}_{len(nodes) + 1}",
                "type": node_type,
                "name": f"{node_type}_{len(nodes) + 1}",
                "text": label,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "bg": color,
                "color": "#f8fafc",
                "radius": radius,
                "styleMode": "local",
                "styleRefs": [],
                "styles": {},
            })
    if not nodes:
        return None
    max_x = max(_int_value(node.get("x"), 0) + _int_value(node.get("w"), 0) for node in nodes)
    max_y = max(_int_value(node.get("y"), 0) + _int_value(node.get("h"), 0) for node in nodes)
    screen = _layout_screen(max(320, max_x + 16), max(240, max_y + 16), "draw_code_screen")
    screen["nodes"] = nodes
    return _make_import_layout([screen], source=source, detected_format="draw-code", files=[item["relative"] for item in code_files[:12]], warnings=["Draw-code import reconstructs approximate widgets from drawing commands."])


def _parse_touchgfx_sources(files: list[dict[str, str]], source: str) -> dict[str, object] | None:
    touch_files = [item for item in files if "touchgfx" in item["relative"].lower() or "view.cpp" in item["relative"].lower() or "view.hpp" in item["relative"].lower()]
    if not touch_files:
        return None
    text = "\n".join(item["content"] for item in touch_files)
    class_match = re.search(r'class\s+(\w+View)\b|#include\s+"(\w+View)\.hpp"', text)
    screen_name = (class_match.group(1) or class_match.group(2)) if class_match else "touchgfx_screen"
    screen = _layout_screen(480, 272, screen_name.replace("View", ""))
    names = sorted(set(re.findall(r'\b(\w+)\.(?:setXY|setPosition|setWidthHeight|setVisible|setTypedText|invalidate)\s*\(', text)))
    for index, name in enumerate(names, start=1):
        screen["nodes"].append({
            "id": _slugify_identifier(name, f"widget_{index}"),
            "type": "panel",
            "name": _slugify_identifier(name, f"widget_{index}"),
            "text": name,
            "x": 16,
            "y": 16 + (index - 1) * 52,
            "w": 180,
            "h": 44,
            "bg": "#334155",
            "color": "#f8fafc",
            "radius": 8,
            "styleMode": "local",
            "styleRefs": [],
            "styles": {},
        })
    return _make_import_layout([screen], source=source, detected_format="touchgfx", files=[item["relative"] for item in touch_files[:12]], warnings=["TouchGFX import can recover screen names and control references, but Designer assets remain external."])


def _extract_lvgl_layout_from_gui_project(body: dict[str, object]) -> tuple[dict[str, object], str]:
    files, source = _read_gui_project_sources(body)
    if not files:
        raise ValueError("No supported GUI project files were provided")

    candidates: list[tuple[int, int, str, dict[str, object]]] = []
    # Prefer exact JSON/native exchange files before heuristic source parsers.
    json_priority_names = ("ui_project.lvgl.json", "ui_model.gui.json", ".lvgl.json", ".zpinproj", ".eez-project", ".json")
    for item in files:
        relative = item["relative"].lower()
        if pathlib.Path(relative).suffix.lower() not in {".json", ".lvgl", ".zpinproj", ".eez-project"}:
            continue
        layout = _parse_json_gui_file(item["content"], source, item["relative"])
        if layout:
            priority = 100
            if any(relative.endswith(name) for name in json_priority_names[:2]):
                priority = 140
            elif relative.endswith(".zpinproj") or relative.endswith(".lvgl.json"):
                priority = 130
            widgets = sum(len(screen.get("nodes", [])) for screen in layout.get("screens", []) if isinstance(screen, dict))
            candidates.append((priority, widgets, f"json:{item['relative']}", layout))

    for priority, parser in (
        (90, _parse_lvgl_c_sources),
        (80, _parse_slint_sources),
        (78, _parse_qml_sources),
        (70, _parse_draw_code_sources),
        (50, _parse_touchgfx_sources),
    ):
        try:
            layout = parser(files, source)
        except ValueError:
            raise
        except Exception as exc:
            log.debug("GUI project parser %s failed: %s", getattr(parser, "__name__", parser), exc)
            continue
        if layout:
            widgets = sum(len(screen.get("nodes", [])) for screen in layout.get("screens", []) if isinstance(screen, dict))
            candidates.append((priority, widgets, str(layout.get("importMeta", {}).get("detectedFormat") or parser.__name__), layout))

    if not candidates:
        supported = ", ".join(sorted({pathlib.Path(item["relative"]).suffix.lower() or item["relative"] for item in files})[:12])
        raise ValueError(f"Could not recognize an importable GUI project. Supported inputs include Pin Configurator/EEZ-style JSON, LVGL C, Slint, Qt/QML, Arduino/TFT draw code, and TouchGFX skeletons. Scanned suffixes: {supported}")

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best = candidates[0][3]
    import_meta = best.setdefault("importMeta", {})
    import_meta["candidateCount"] = len(candidates)
    import_meta["scannedFileCount"] = len(files)
    return best, source

def _read_lvgl_import_text(body: dict[str, object]) -> tuple[str, str]:
    text = str(body.get("text", "") or "").strip()
    if text:
        return text, "pasted JSON"

    file_path = str(body.get("file_path", "") or "").strip()
    if file_path:
        path = pathlib.Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return path.read_text(encoding="utf-8"), str(path)

    url = str(body.get("url", "") or "").strip()
    if url:
        with urllib.request.urlopen(url, timeout=8) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset), url

    raise ValueError("Provide text, file_path, or url")


def _scan_zephyr_project_files(project: pathlib.Path) -> list[dict[str, str]]:
    found = []
    search_dirs = [project]
    boards_dir = project / "boards"
    if boards_dir.is_dir():
        search_dirs.append(boards_dir)

    for directory in search_dirs:
        for file_path in sorted(directory.iterdir()):
            if file_path.is_file() and file_path.suffix.lower() in (".overlay", ".conf", ".dts", ".dtsi"):
                found.append({
                    "path": str(file_path),
                    "relative": str(file_path.relative_to(project)),
                    "content": file_path.read_text(encoding="utf-8", errors="replace"),
                })

    prj_conf = project / "prj.conf"
    if prj_conf.is_file() and not any(item["relative"] == "prj.conf" for item in found):
        found.insert(0, {
            "path": str(prj_conf),
            "relative": "prj.conf",
            "content": prj_conf.read_text(encoding="utf-8", errors="replace"),
        })

    return found


def _read_zephyr_import_text(body: dict[str, object]) -> tuple[str, str]:
    text = str(body.get("text", "") or "").strip()
    if text:
        return text, "pasted Zephyr text"

    file_path = str(body.get("file_path", "") or body.get("project_path", "") or "").strip()
    if file_path:
        path = pathlib.Path(file_path)
        if path.is_dir():
            files = _scan_zephyr_project_files(path)
            if not files:
                raise ValueError(f"No Zephyr config files found in project: {path}")
            combined = []
            for item in files:
                combined.append(f"# FILE: {item['relative']}")
                combined.append(item["content"])
                combined.append("")
            return "\n".join(combined).strip(), f"Zephyr project {path}"
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return path.read_text(encoding="utf-8"), str(path)

    url = str(body.get("url", "") or "").strip()
    if url:
        with urllib.request.urlopen(url, timeout=8) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset), url

    raise ValueError("Provide Zephyr text, a file path, a project path, or a URL")


def _read_lvgl_import_bytes(body: dict[str, object]) -> tuple[bytes, str]:
    encoded = str(body.get("binary_base64", "") or "").strip()
    if encoded:
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise ValueError("Invalid base64 payload") from exc
        source = str(body.get("filename", "") or "uploaded PDF").strip() or "uploaded PDF"
        return data, source

    file_path = str(body.get("file_path", "") or "").strip()
    if file_path:
        path = pathlib.Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return path.read_bytes(), str(path)

    url = str(body.get("url", "") or "").strip()
    if url:
        with urllib.request.urlopen(url, timeout=8) as response:
            return response.read(), url

    raise ValueError("Provide binary_base64, file_path, or url")


def _lvgl_preset_for_resolution(width: int, height: int) -> str:
    if width <= 260 and height <= 260:
        return "watch"
    if width >= 760:
        return "panel"
    if width <= 380 and height >= 500:
        return "phone"
    return "dashboard"


def _build_display_seed_layout(width: int, height: int, source: str, title: str = "Imported Display", details: dict | None = None) -> dict[str, object]:
    preset = _lvgl_preset_for_resolution(width, height)
    return {
        "preset": preset,
        "currentScreenId": "screen_root",
        "startupScreenId": "screen_root",
        "selectedId": "screen_root",
        "selectedStyleId": "",
        "styleSchemaVersion": 1,
        "sharedStyles": [],
        "simulation": {
            "running": False,
            "activeScreenId": "screen_root",
            "log": [f"Imported display seed from {source}."],
        },
        "importMeta": {
            "source": source,
            "kind": "display-seed",
            **(details or {}),
        },
        "screens": [
            {
                "id": "screen_root",
                "type": "screen",
                "name": "screen_main",
                "text": title,
                "x": 0,
                "y": 0,
                "w": width,
                "h": height,
                "bg": "#0f172a",
                "color": "#f8fafc",
                "radius": 24,
                "entryActionName": "",
                "styleRefs": [],
                "styles": {},
                "nodes": [],
            }
        ],
    }


def _first_resolution_value(text: str, patterns: list[str]) -> int | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return _int_value(match.group(1), 0) or None
    return None


def _extract_zephyr_display_label(text: str, source: str) -> str:
    compatible = re.search(r'compatible\s*=\s*"([^"]+)"', text, re.IGNORECASE)
    if compatible:
        return compatible.group(1)

    enabled_driver = re.search(r'CONFIG_([A-Z0-9_]*(?:ILI|ST|SSD|GC9|RM6|HX|JD)[A-Z0-9_]*)\s*=\s*y', text, re.IGNORECASE)
    if enabled_driver:
        return enabled_driver.group(1)

    return pathlib.Path(source).stem if source and source != "pasted JSON" else "Zephyr display"


def _extract_lvgl_layout_from_zephyr(text: str, source: str) -> dict[str, object]:
    width = _first_resolution_value(text, [
        r'CONFIG_LV_HOR_RES_MAX\s*=\s*(\d+)',
        r'CONFIG_LV_HOR_RES\s*=\s*(\d+)',
        r'\bx-resolution\s*=\s*<(\d+)>',
        r'\bwidth\s*=\s*<(\d+)>',
        r'\bhorizontal[-_ ]resolution\s*=\s*<(\d+)>',
    ])
    height = _first_resolution_value(text, [
        r'CONFIG_LV_VER_RES_MAX\s*=\s*(\d+)',
        r'CONFIG_LV_VER_RES\s*=\s*(\d+)',
        r'\by-resolution\s*=\s*<(\d+)>',
        r'\bheight\s*=\s*<(\d+)>',
        r'\bvertical[-_ ]resolution\s*=\s*<(\d+)>',
    ])

    if not width or not height:
        pair = re.search(r'(?:resolution|display|panel|screen)[^\n\r]{0,48}?(\d{2,5})\s*[x×]\s*(\d{2,5})', text, re.IGNORECASE)
        if pair:
            width = width or _int_value(pair.group(1), 0)
            height = height or _int_value(pair.group(2), 0)

    if not width or not height:
        raise ValueError("Could not infer display resolution from Zephyr text. Include LVGL resolution Kconfig or display width/height properties.")

    label = _extract_zephyr_display_label(text, source)
    return _build_display_seed_layout(width, height, source, title=f"{label} display", details={
        "kind": "zephyr-display",
        "display": {
            "label": label,
            "width": width,
            "height": height,
        },
    })


def _extract_display_pdf_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = []
        for page in pdf.pages[:12]:
            pages.append(page.extract_text() or "")
    return "\n".join(pages)


def _score_resolution_context(context: str) -> int:
    score = 0
    lowered = context.lower()
    for keyword in ("resolution", "pixel", "pixels", "dot", "dots", "display", "lcd", "tft", "panel", "rgb"):
        if keyword in lowered:
            score += 3
    for keyword in ("active area", "graphic", "screen"):
        if keyword in lowered:
            score += 1
    return score


def _extract_display_resolution_from_text(text: str) -> tuple[int, int]:
    candidates: list[tuple[int, int, int]] = []
    patterns = [
        r'(\d{2,5})\s*(?:RGB)?\s*[x×]\s*(\d{2,5})',
        r'(\d{2,5})\s*(?:\([A-Z]+\))?\s*[x×]\s*(\d{2,5})',
    ]
    seen_matches: set[tuple[int, int, int]] = set()
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            width = _int_value(match.group(1), 0)
            height = _int_value(match.group(2), 0)
            match_key = (match.start(), width, height)
            if match_key in seen_matches:
                continue
            seen_matches.add(match_key)
            if min(width, height) < 32 or max(width, height) > 4096:
                continue
            start = max(0, match.start() - 64)
            end = min(len(text), match.end() + 64)
            context = text[start:end]
            score = _score_resolution_context(context)
            candidates.append((score, width * height, candidates.__len__()))
            candidates[-1] = (score, width * height, candidates[-1][2], width, height)

    if not candidates:
        raise ValueError("Could not infer display resolution from the PDF. Use a datasheet page that contains the panel resolution.")

    best = max(candidates, key=lambda item: (item[0], item[1]))
    return best[3], best[4]


def _extract_display_pdf_label(text: str, source: str) -> str:
    for pattern in (
        r'\b((?:ILI|ST|SSD|GC9|RM6|HX|JD)\d{2,5}[A-Z]*)\b',
        r'\b([A-Z]{2,6}\d{2,5}[A-Z0-9-]*)\b',
    ):
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return pathlib.Path(source).stem or "Display PDF"


def _extract_lvgl_layout_from_display_pdf(pdf_bytes: bytes, source: str) -> dict[str, object]:
    text = _extract_display_pdf_text(pdf_bytes)
    width, height = _extract_display_resolution_from_text(text)
    label = _extract_display_pdf_label(text, source)
    return _build_display_seed_layout(width, height, source, title=f"{label} display", details={
        "kind": "display-pdf",
        "display": {
            "label": label,
            "width": width,
            "height": height,
        },
    })


# ── Routes ────────────────────────────────────────────────────────────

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

    project = build_project_document(body)

    fp.write_text(json.dumps(project, indent=2), encoding="utf-8")

    return jsonify({"saved": True, "file_path": str(fp)})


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

    try:
        project = normalize_project_document(json.loads(fp.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return jsonify({"error": f"Invalid project file: {exc}"}), 400

    return jsonify(project)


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


@app.route("/api/lvgl/import", methods=["POST"])
def lvgl_import_layout():
    """Import an LVGL layout from JSON, Zephyr display config, or a display datasheet PDF."""
    body = request.get_json(force=True)
    source_kind = str(body.get("source_kind") or "json").strip().lower().replace("_", "-")

    try:
        if source_kind == "json":
            raw_text, source = _read_lvgl_import_text(body)
            payload = json.loads(raw_text)
            layout = _extract_lvgl_layout(payload)
        elif source_kind == "zephyr":
            raw_text, source = _read_zephyr_import_text(body)
            layout = _extract_lvgl_layout_from_zephyr(raw_text, source)
        elif source_kind in {"pdf", "display-pdf"}:
            pdf_bytes, source = _read_lvgl_import_bytes(body)
            layout = _extract_lvgl_layout_from_display_pdf(pdf_bytes, source)
        elif source_kind in {"gui-project", "framework-project", "existing-project"}:
            layout, source = _extract_lvgl_layout_from_gui_project(body)
        else:
            raise ValueError("Unsupported LVGL import source. Use json, zephyr, display-pdf, or gui-project.")
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except urllib.error.URLError as exc:
        return jsonify({"error": f"Unable to fetch source: {exc}"}), 400
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "source": source,
        "layout": layout,
    })


@app.route("/api/lvgl/export", methods=["POST"])
def lvgl_export_layout():
    """Save the current LVGL layout to a reusable JSON file."""
    body = request.get_json(force=True)
    file_path = str(body.get("file_path", "") or "").strip()
    layout = body.get("layout")

    if not file_path:
        return jsonify({"error": "Missing file_path"}), 400
    if not isinstance(layout, dict):
        return jsonify({"error": "Missing layout"}), 400

    fp = pathlib.Path(file_path)
    if not fp.suffix:
        fp = pathlib.Path(f"{fp}.lvgl.json")
    fp.parent.mkdir(parents=True, exist_ok=True)

    document = {
        "version": LVGL_LAYOUT_FILE_VERSION,
        "kind": "lvgl-layout",
        "lvgl_layout": layout,
    }
    fp.write_text(json.dumps(document, indent=2), encoding="utf-8")

    return jsonify({"saved": True, "file_path": str(fp)})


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


@app.route("/api/chsm/generate", methods=["POST"])
def api_chsm_generate():
    """Validate and generate artifacts from the unified CHSM model."""
    payload = request.get_json(silent=True) or {}
    model = payload.get("machine") or payload.get("state_machine") or payload
    try:
        result = chsm_generate_artifacts(model)
        return jsonify(result)
    except Exception as exc:  # pragma: no cover - defensive API guard
        log.exception("CHSM generation failed")
        return jsonify({"error": str(exc)}), 400


@app.route("/api/chsm/validate", methods=["POST"])
def api_chsm_validate():
    """Validate a CHSM model without generating all outputs."""
    payload = request.get_json(silent=True) or {}
    model = payload.get("machine") or payload.get("state_machine") or payload
    try:
        normalized = chsm_normalize_machine(model)
        return jsonify({"model": normalized, "findings": chsm_validate_machine(normalized)})
    except Exception as exc:  # pragma: no cover - defensive API guard
        log.exception("CHSM validation failed")
        return jsonify({"error": str(exc)}), 400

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

    if job_id not in _PARSED_JOBS:
        return jsonify({"error": f"Job '{job_id}' not found. Parse an MCU PDF first."}), 404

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
    return jsonify({"frequencies": freqs})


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
