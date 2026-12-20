from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_canopen_tab_and_frontend_assets_are_wired():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    main = (ROOT / "web" / "main.js").read_text(encoding="utf-8")
    frontend = (ROOT / "web" / "canopen-editor.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "canopen-editor.css").read_text(encoding="utf-8")

    assert 'value="canopen-editor"' in html
    assert 'data-app-content=\"canopen-editor\"' in html
    assert 'src="canopen-editor.js' in html
    assert 'href="canopen-editor.css' in html
    assert '"canopen-editor": ["CANopen Editor"' in main
    assert 'window.CanopenEditor?.render?.();' in main
    assert 'Object Dictionary' in html
    assert '.canopen-editor' in css

    for endpoint in [
        "/api/canopen/capabilities",
        "/api/canopen/validate",
        "/api/canopen/import-eds",
        "/api/canopen/import-xdd",
        "/api/canopen/export-eds",
        "/api/canopen/export-dcf",
        "/api/canopen/export-xdd",
        "/api/canopen/export-xdc",
        "/api/canopen/apply-profile",
        "/api/canopen/network-report",
        "/api/canopen/artifacts",
        "/api/canopen/bundle",
    ]:
        assert endpoint in frontend


def test_canopen_backend_contract_is_wired_to_flask_and_typescript_runtime():
    server = (ROOT / "server.py").read_text(encoding="utf-8")
    job_runtime = (ROOT / "backend_ts" / "job_runtime.py").read_text(encoding="utf-8")
    ts_server = (ROOT / "backend_ts" / "src" / "server.ts").read_text(encoding="utf-8")
    dist_file = ROOT / "backend_ts" / "dist" / "server.js"
    # the built server only when backend_ts is built here (CI builds it in the extension job)
    dist_server = dist_file.read_text(encoding="utf-8") if dist_file.is_file() else None
    py_jobs = (ROOT / "backend_ts" / "src" / "python_jobs.ts").read_text(encoding="utf-8")

    assert "from src.canopen_editor import" in server
    assert '@app.route("/api/canopen/validate"' in server
    assert "def _handle_canopen_job" in job_runtime
    assert "elif str(operation).startswith('canopen-')" in job_runtime
    assert "CanopenPythonJobRequest" in py_jobs
    assert "operation: 'canopen-capabilities'" in ts_server
    assert dist_server is None or "operation: 'canopen-capabilities'" in dist_server
    assert "operation: 'canopen-export-xdd'" in ts_server
    assert dist_server is None or "operation: 'canopen-export-xdd'" in dist_server
