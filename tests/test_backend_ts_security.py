# SPDX-License-Identifier: Apache-2.0
"""Static security contract checks for the TypeScript backend."""

from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DIST_SERVER = ROOT / "backend_ts" / "dist" / "server.js"


def _dist_server() -> str:
    """The built server.js, or "" when backend_ts is not built (its source is still checked)."""
    return DIST_SERVER.read_text(encoding="utf-8") if DIST_SERVER.is_file() else ""


def test_typescript_backend_cors_is_loopback_restricted_by_default():
    source = (ROOT / "backend_ts" / "src" / "server.ts").read_text(encoding="utf-8")
    dist = _dist_server()

    assert "app.use(cors());" not in source
    assert "app.use((0, cors_1.default)());" not in dist
    assert "cors(corsOptions())" in source
    assert not dist or "corsOptions()" in dist
    assert "isLoopbackCorsOrigin" in source
    assert "PIN_CONFIGURATOR_CORS_ORIGINS" in source


def test_typescript_backend_upload_size_limit_matches_flask():
    source = (ROOT / "backend_ts" / "src" / "server.ts").read_text(encoding="utf-8")
    dist = _dist_server()

    assert "const MAX_UPLOAD_BYTES = 100 * 1024 * 1024" in source
    assert "limits: { fileSize: MAX_UPLOAD_BYTES }" in source
    assert not dist or "const MAX_UPLOAD_BYTES = 100 * 1024 * 1024" in dist
    assert not dist or "limits: { fileSize: MAX_UPLOAD_BYTES }" in dist


def test_python_job_runtime_does_not_expose_tracebacks_by_default():
    runtime = (ROOT / "backend_ts" / "job_runtime.py").read_text(encoding="utf-8")

    assert "PIN_CONFIGURATOR_DEBUG_JOBS" in runtime
    assert "response = {'error': str(exc), 'traceback': traceback.format_exc()}" not in runtime
    assert "response['traceback'] = traceback.format_exc()" in runtime


def test_python_job_runtime_fpga_capabilities_is_lightweight():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "backend_ts" / "job_runtime.py")],
        input=json.dumps({"operation": "fpga-capabilities"}),
        text=True,
        capture_output=True,
        cwd=str(ROOT),
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == 200
    assert "openfpgaloader" in {item["id"] for item in payload["json"]["backends"]}
