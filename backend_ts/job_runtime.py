from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import traceback
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.pdf_parser import _detect_vendor, _extract_all_text, _stm32_find_af_tables, _stm32_find_pindef, _ti_find_packages, _ti_find_pincm  # noqa: E402
from src.pdf_parser import parse_datasheet  # noqa: E402
from src.sensor_parser import _extract_all_text as _extract_sensor_text, _find_register_detail_pages, _find_register_table_pages, parse_sensor_datasheet  # noqa: E402
from src.fpga_bringup import (  # noqa: E402
    capabilities as fpga_capabilities,
    build_operation_plan as fpga_build_operation_plan,
    execute_openfpgaloader as fpga_execute_openfpgaloader,
    generate_bringup_artifacts as fpga_generate_bringup_artifacts,
    inspect_bitstream as fpga_inspect_bitstream,
    locate_tools as fpga_locate_tools,
    normalize_config as fpga_normalize_config,
    write_bringup_zip as fpga_write_bringup_zip,
)
from src.neopixel_patterns import (  # noqa: E402
    capabilities as neopixel_capabilities,
    export_wled_state as neopixel_export_wled_state,
    generate_artifacts as neopixel_generate_artifacts,
    generate_preview as neopixel_generate_preview,
    import_wled_state as neopixel_import_wled_state,
    normalize_project as neopixel_normalize_project,
    write_bundle_zip as neopixel_write_bundle_zip,
)
from src.canopen_editor import (  # noqa: E402
    apply_profile_template as canopen_apply_profile_template,
    capabilities as canopen_capabilities,
    export_dcf as canopen_export_dcf,
    export_eds as canopen_export_eds,
    export_xdc as canopen_export_xdc,
    export_xdd as canopen_export_xdd,
    generate_artifacts as canopen_generate_artifacts,
    import_eds_payload as canopen_import_eds_payload,
    import_xdd_payload as canopen_import_xdd_payload,
    network_pdo_report as canopen_network_pdo_report,
    normalize_project as canopen_normalize_project,
    validate_project as canopen_validate_project,
    write_bundle_zip as canopen_write_bundle_zip,
)
import pdfplumber  # noqa: E402

try:  # noqa: E402
    from werkzeug.utils import secure_filename as _werkzeug_secure_filename
except Exception:  # pragma: no cover - used by lightweight TypeScript-backend smoke jobs
    _werkzeug_secure_filename = None


def secure_filename(value: str) -> str:
    if _werkzeug_secure_filename is not None:
        return _werkzeug_secure_filename(value)
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", pathlib.PurePath(value).name).strip("._") or "upload"


def _server_module():
    import server as server_module  # noqa: WPS433 - intentionally lazy to keep FPGA jobs lightweight
    return server_module


def _restore_server_state() -> None:
    from state_runtime import restore_server_state  # noqa: WPS433 - parse jobs need Flask-backed state only on demand
    restore_server_state()


def _persist_server_state() -> None:
    from state_runtime import persist_server_state  # noqa: WPS433 - parse jobs need Flask-backed state only on demand
    persist_server_state()


UPLOADS_DIR = ROOT / '.uploads'


def _upload_dir(kind: str) -> pathlib.Path:
    suffix = {
        'mcu-jobs': 'mcu_jobs',
        'sensor-jobs': 'sensor_jobs',
    }[kind]
    return UPLOADS_DIR / suffix

_GENERIC_PINMUX_PATTERN = re.compile(
    r'alternate\s+function|pin\s*mux|pin\s*function|signal\s*mux|'
    r'GPIO\s*Mapping|GPIO\s*alternate|'
    r'Pin\s*Name\s.*Function|Port\s*Pin\s*Function|'
    r'IO_MUX|IOMUX|PINMUX|AFR|'
    r'\bAF\d+\b|I/O\s+Multiplex|Pin\s+Multiplexing',
    re.I,
)
_GENERIC_PACKAGE_PATTERN = re.compile(
    r'pin\s*(out|diagram|assignment|description|definition)|'
    r'ball\s*map|signal\s*description|package\s*pin|'
    r'terminal\s*function|pin\s*configuration',
    re.I,
)
_SENSOR_PACKAGE_PATTERN = re.compile(
    r'package\s*(outline|information|dimensions?)|'
    r'pin\s*(configuration|assignment|description|functions?)|'
    r'mechanical\s*data|land\s*pattern|terminal\s*configuration|'
    r'outline\s*drawings?|package\s*option',
    re.I,
)


def _json_response(status: int, payload: dict) -> int:
    json.dump({'status': status, 'json': payload}, sys.stdout)
    return 0


def _handle_parse_pdf(payload: dict) -> tuple[int, dict]:
    _restore_server_state()
    server_module = _server_module()
    upload_path = pathlib.Path(str(payload.get('uploadPath', '')))
    filename = str(payload.get('filename', ''))
    if not filename.lower().endswith('.pdf'):
        return 400, {'error': 'File must be a .pdf'}
    if not upload_path.exists():
        return 400, {'error': "No 'pdf' file in request"}

    safe_name = secure_filename(filename)
    job_id = uuid.uuid4().hex[:12]
    final_path = _upload_dir('mcu-jobs') / f'{job_id}_{safe_name}'
    final_path.parent.mkdir(parents=True, exist_ok=True)
    upload_path.replace(final_path)

    try:
      info = parse_datasheet(str(final_path), verbose=False)
    except Exception as exc:
      final_path.unlink(missing_ok=True)
      return 500, {'error': f'PDF parsing failed: {exc}'}

    validation_error = server_module._validate_package_manager_parse(info)
    if validation_error:
        final_path.unlink(missing_ok=True)
        return 422, {'error': validation_error}

    server_module._PARSED_JOBS[job_id] = {
        'filename': safe_name,
        'upload_path': str(final_path),
        'info': info,
    }
    _persist_server_state()
    return 200, {
        'job_id': job_id,
        'filename': safe_name,
        'result': server_module._datasheet_to_json(info),
    }


def _handle_parse_sensor_pdf(payload: dict) -> tuple[int, dict]:
    _restore_server_state()
    server_module = _server_module()
    upload_path = pathlib.Path(str(payload.get('uploadPath', '')))
    filename = str(payload.get('filename', ''))
    if not filename.lower().endswith('.pdf'):
        return 400, {'error': 'File must be a .pdf'}
    if not upload_path.exists():
        return 400, {'error': "No 'pdf' file in request"}

    safe_name = secure_filename(filename)
    job_id = uuid.uuid4().hex[:12]
    final_path = _upload_dir('sensor-jobs') / f'{job_id}_{safe_name}'
    final_path.parent.mkdir(parents=True, exist_ok=True)
    upload_path.replace(final_path)

    try:
      info = parse_sensor_datasheet(str(final_path), verbose=False)
    except Exception as exc:
      final_path.unlink(missing_ok=True)
      return 500, {'error': f'Sensor PDF parsing failed: {exc}'}

    server_module._SENSOR_JOBS[job_id] = {
        'filename': safe_name,
        'upload_path': str(final_path),
        'info': info,
    }
    _persist_server_state()
    return 200, {
        'job_id': job_id,
        'filename': safe_name,
        'result': server_module.sensor_info_to_json(info),
    }


def _handle_extract_mcu_pdf_snapshot(payload: dict) -> tuple[int, dict]:
    upload_path = pathlib.Path(str(payload.get('uploadPath', '')))
    if not upload_path.exists():
        return 400, {'error': "No 'pdf' file in request"}

    try:
        with pdfplumber.open(str(upload_path)) as pdf:
            texts = _extract_all_text(pdf, pdf_path=str(upload_path))
            vendor = _detect_vendor(texts)
            pincm_tables = _ti_find_pincm(pdf, texts)
            package_rows = _ti_find_packages(pdf, texts)
            # only the TI parser reads a TI data sheet: no need to look for the other vendors' tables
            stm32_af_tables = [] if vendor == 'ti' else _stm32_find_af_tables(pdf, texts)
            stm32_pindef_tables = [] if vendor == 'ti' else _stm32_find_pindef(pdf, texts)
            generic_pinmux_tables: list[list[list[str]]] = []
            generic_package_pages: list[dict[str, object]] = []

            for idx, text in enumerate(texts):
                if vendor == 'ti' or not (_GENERIC_PINMUX_PATTERN.search(text) or
                                          _GENERIC_PACKAGE_PATTERN.search(text)):
                    continue
                try:
                    page_tables = pdf.pages[idx].extract_tables()
                except Exception:
                    continue
                if _GENERIC_PINMUX_PATTERN.search(text):
                    generic_pinmux_tables.extend(page_tables)
                if _GENERIC_PACKAGE_PATTERN.search(text):
                    generic_package_pages.append({
                        'text': text,
                        'tables': page_tables,
                    })
    except Exception as exc:
        return 500, {'error': f'PDF extraction failed: {exc}'}

    return 200, {
        'vendor': vendor,
        'texts': texts,
        'pincm_tables': pincm_tables,
        'package_rows': package_rows,
        'stm32_af_tables': stm32_af_tables,
        'stm32_pindef_tables': stm32_pindef_tables,
        'generic_pinmux_tables': generic_pinmux_tables,
        'generic_package_pages': generic_package_pages,
    }


def _handle_extract_sensor_pdf_snapshot(payload: dict) -> tuple[int, dict]:
    upload_path = pathlib.Path(str(payload.get('uploadPath', '')))
    if not upload_path.exists():
        return 400, {'error': "No 'pdf' file in request"}

    try:
        with pdfplumber.open(str(upload_path)) as pdf:
            texts = _extract_sensor_text(pdf)
            register_pages: list[dict[str, object]] = []
            detail_pages: list[dict[str, object]] = []
            package_pages: list[dict[str, object]] = []
            for idx in _find_register_table_pages(texts):
                try:
                    page_tables = pdf.pages[idx].extract_tables()
                except Exception:
                    continue
                register_pages.append({
                    'text': texts[idx],
                    'tables': page_tables,
                })
            for idx in _find_register_detail_pages(texts):
                try:
                    page_tables = pdf.pages[idx].extract_tables()
                except Exception:
                    continue
                detail_pages.append({
                    'text': texts[idx],
                    'tables': page_tables,
                })
            for idx, text in enumerate(texts):
                if not _SENSOR_PACKAGE_PATTERN.search(text):
                    continue
                try:
                    page_tables = pdf.pages[idx].extract_tables()
                except Exception:
                    page_tables = []
                package_pages.append({
                    'text': text,
                    'tables': page_tables,
                })
    except Exception as exc:
        return 500, {'error': f'Sensor PDF extraction failed: {exc}'}

    return 200, {
        'texts': texts,
        'register_pages': register_pages,
        'detail_pages': detail_pages,
        'package_pages': package_pages,
    }


def _handle_fetch_datasheet_parse(payload: dict) -> tuple[int, dict]:
    _restore_server_state()
    server_module = _server_module()
    part_number = str(payload.get('partNumber', '')).strip()
    upload_path = pathlib.Path(str(payload.get('uploadPath', '')))
    filename = str(payload.get('filename', '')).strip()
    message = str(payload.get('message', '')).strip()
    if not part_number:
        return 400, {'error': 'No part_number provided'}
    if not upload_path.exists():
        return 400, {'error': 'Downloaded datasheet file is missing'}

    try:
        info = parse_datasheet(str(upload_path), verbose=False)
    except Exception as exc:
        return 500, {'error': f'Failed: Downloaded PDF but parsing failed: {exc}'}

    job_id = uuid.uuid4().hex[:12]
    server_module._PARSED_JOBS[job_id] = {
        'filename': filename or f'{part_number}_datasheet.pdf',
        'upload_path': str(upload_path),
        'info': info,
    }
    _persist_server_state()
    return 200, {
        'job_id': job_id,
        'message': message,
        'part_number': part_number,
        'result': server_module._datasheet_to_json(info),
    }


def _handle_canopen_job(payload: dict) -> tuple[int, dict]:
    operation = str(payload.get('operation', ''))
    config = payload.get('config') if isinstance(payload.get('config'), dict) else {}
    if operation == 'canopen-capabilities':
        return 200, canopen_capabilities()
    if operation == 'canopen-validate':
        project = canopen_normalize_project(config)
        return 200, {'project': project, 'validation': canopen_validate_project(project)}
    if operation == 'canopen-import-eds':
        return 200, canopen_import_eds_payload({'text': payload.get('text') or config.get('text') or ''})
    if operation == 'canopen-import-xdd':
        return 200, canopen_import_xdd_payload({'text': payload.get('text') or config.get('text') or ''})
    if operation == 'canopen-export-eds':
        return 200, {'project': canopen_normalize_project(config), 'text': canopen_export_eds(config)}
    if operation == 'canopen-export-dcf':
        return 200, {'project': canopen_normalize_project(config), 'text': canopen_export_dcf(config)}
    if operation == 'canopen-export-xdd':
        return 200, {'project': canopen_normalize_project(config), 'text': canopen_export_xdd(config)}
    if operation == 'canopen-export-xdc':
        return 200, {'project': canopen_normalize_project(config), 'text': canopen_export_xdc(config)}
    if operation == 'canopen-apply-profile':
        return 200, canopen_apply_profile_template(config, payload.get('profileTemplate') or config.get('profile_template'))
    if operation == 'canopen-network-report':
        return 200, {'text': canopen_network_pdo_report(config)}
    if operation == 'canopen-artifacts':
        return 200, {'project': canopen_normalize_project(config), 'files': canopen_generate_artifacts(config)}
    if operation == 'canopen-bundle':
        path = canopen_write_bundle_zip(config)
        return 200, {'path': str(path), 'filename': 'canopen-editor-bundle.zip'}
    return 400, {'error': f'Unknown CANopen operation: {operation}'}


def _handle_neopixel_job(payload: dict) -> tuple[int, dict]:
    operation = str(payload.get('operation', ''))
    config = payload.get('config') if isinstance(payload.get('config'), dict) else {}
    if operation == 'neopixel-capabilities':
        return 200, neopixel_capabilities()
    if operation == 'neopixel-preview':
        frames = int(payload.get('frames', config.pop('frames', 12) if isinstance(config, dict) else 12))
        return 200, neopixel_generate_preview(config, frames=frames)
    if operation == 'neopixel-wled-state':
        return 200, neopixel_export_wled_state(config)
    if operation == 'neopixel-import-wled':
        state = payload.get('state') if isinstance(payload.get('state'), dict) else config
        return 200, neopixel_import_wled_state(state)
    if operation == 'neopixel-artifacts':
        return 200, {'project': neopixel_normalize_project(config), 'files': neopixel_generate_artifacts(config)}
    if operation == 'neopixel-bundle':
        path = neopixel_write_bundle_zip(config)
        return 200, {'path': str(path), 'filename': 'neopixel-pattern-bundle.zip'}
    return 400, {'error': f'Unknown NeoPixel operation: {operation}'}


def _handle_fpga_job(payload: dict) -> tuple[int, dict]:
    operation = str(payload.get('operation', ''))
    config = payload.get('config') if isinstance(payload.get('config'), dict) else {}
    if operation == 'fpga-capabilities':
        return 200, fpga_capabilities()
    if operation == 'fpga-tools':
        return 200, {'tools': fpga_locate_tools(include_versions=True)}
    if operation == 'fpga-plan':
        return 200, fpga_build_operation_plan(config)
    if operation == 'fpga-inspect':
        normalized = fpga_normalize_config(config)
        if not normalized.get('bitstream'):
            return 400, {'error': 'A bitstream path is required'}
        return 200, fpga_inspect_bitstream(normalized['bitstream'])
    if operation == 'fpga-execute':
        live_operation = str(payload.get('liveOperation', '')).strip()
        timeout = int(payload.get('timeout', 600))
        return 200, fpga_execute_openfpgaloader(config, live_operation, timeout)
    if operation == 'fpga-artifacts':
        return 200, {'config': fpga_normalize_config(config), 'files': fpga_generate_bringup_artifacts(config)}
    if operation == 'fpga-bundle':
        path = fpga_write_bringup_zip(config)
        return 200, {'path': str(path), 'filename': 'fpga-bringup-bundle.zip'}
    return 400, {'error': f'Unknown FPGA operation: {operation}'}


def main() -> int:
    payload = json.load(sys.stdin)
    operation = payload.get('operation')

    try:
        if operation == 'parse-pdf':
            status, response = _handle_parse_pdf(payload)
        elif operation == 'parse-sensor-pdf':
            status, response = _handle_parse_sensor_pdf(payload)
        elif operation == 'extract-mcu-pdf-snapshot':
            status, response = _handle_extract_mcu_pdf_snapshot(payload)
        elif operation == 'extract-sensor-pdf-snapshot':
            status, response = _handle_extract_sensor_pdf_snapshot(payload)
        elif operation == 'fetch-datasheet-parse':
            status, response = _handle_fetch_datasheet_parse(payload)
        elif str(operation).startswith('fpga-'):
            status, response = _handle_fpga_job(payload)
        elif str(operation).startswith('canopen-'):
            status, response = _handle_canopen_job(payload)
        elif str(operation).startswith('neopixel-'):
            status, response = _handle_neopixel_job(payload)
        else:
            status, response = 400, {'error': f'Unknown operation: {operation}'}
    except Exception as exc:
        response = {'error': str(exc)}
        if os.environ.get('PIN_CONFIGURATOR_DEBUG_JOBS') == '1':
            response['traceback'] = traceback.format_exc()
        status = 500

    json.dump({'status': status, 'json': response}, sys.stdout)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())