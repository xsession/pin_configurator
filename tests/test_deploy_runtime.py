# SPDX-License-Identifier: Apache-2.0
"""Runtime pieces the installers and the headless server rely on:
the health check, the optional access token and the writable data folders."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

flask = pytest.importorskip("flask")

from src.api_auth import COOKIE_NAME, LOGIN_PATH, install_token_auth  # noqa: E402
from src import runtime_paths  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _app(token: str | None) -> "flask.Flask":
    app = flask.Flask(__name__)

    @app.route("/api/health")
    def health():
        return {"status": "ok"}

    @app.route("/api/thing", methods=["GET", "POST"])
    def thing():
        return {"ok": True}

    @app.route("/")
    def index():
        return "index"

    install_token_auth(app, token)
    return app


def test_health_route_reports_version(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert body["version"] == (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_without_token_everything_is_open():
    client = _app(None).test_client()
    assert client.get("/api/thing").status_code == 200
    assert client.get("/").status_code == 200


def test_token_is_required_except_for_health():
    client = _app("s3cret").test_client()
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/thing").status_code == 401
    assert client.post("/api/thing", json={}).status_code == 401
    page = client.get("/")
    assert page.status_code == 401
    assert b"access token" in page.data


def test_bearer_header_and_wrong_token():
    client = _app("s3cret").test_client()
    assert client.get("/api/thing", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/api/thing", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_sign_in_sets_cookie_and_redirects_only_on_site():
    client = _app("s3cret").test_client()
    bad = client.post(LOGIN_PATH, data={"token": "nope", "next": "/"})
    assert bad.status_code == 401
    good = client.post(LOGIN_PATH, data={"token": "s3cret", "next": "//evil.example/"})
    assert good.status_code == 303
    assert good.headers["Location"].endswith("/")
    assert "evil" not in good.headers["Location"]
    cookie = good.headers["Set-Cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert client.get("/api/thing").status_code == 200


def test_data_and_boards_dirs_follow_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("PIN_CONFIGURATOR_DATA_DIR", raising=False)
    monkeypatch.delenv("PIN_CONFIGURATOR_BOARDS_DIR", raising=False)
    assert runtime_paths.data_dir() == runtime_paths.APP_ROOT
    assert runtime_paths.boards_dir() == runtime_paths.APP_ROOT / "boards"
    assert not runtime_paths.boards_dir_overridden()
    monkeypatch.setenv("PIN_CONFIGURATOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PIN_CONFIGURATOR_BOARDS_DIR", str(tmp_path / "boards"))
    assert runtime_paths.data_dir() == (tmp_path / "data").resolve()
    assert runtime_paths.boards_dir() == (tmp_path / "boards").resolve()
    assert runtime_paths.boards_dir_overridden()


def test_run_py_refuses_network_listen_without_token(monkeypatch):
    env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("PIN_CONFIGURATOR_")}
    result = subprocess.run(
        [sys.executable, str(ROOT / "run.py"), "--host", "0.0.0.0", "--port", "1"],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert result.returncode == 2
    assert "PIN_CONFIGURATOR_API_TOKEN" in result.stderr


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_board_sync_keeps_user_boards_across_versions(tmp_path):
    from src.board_sync import sync_boards

    bundle, target = tmp_path / "bundle", tmp_path / "data" / "boards"
    _write(bundle / "a.py", "A = 1\n")
    _write(bundle / "editor_json" / "x.json", "{}\n")
    _write(bundle / "__init__.py", 'from .a import build_a\n\nBOARDS = {\n    "a": build_a,\n}\n')

    assert sync_boards(bundle, target, "1.0") is True
    assert (target / "a.py").read_text() == "A = 1\n"
    assert (target / "editor_json" / "x.json").is_file()
    assert sync_boards(bundle, target, "1.0") is False  # same version: untouched

    # The user generates a board: a new module, registered in __init__.py.
    _write(target / "mine.py", "M = 1\n")
    init = (target / "__init__.py").read_text()
    init = init.replace("\nBOARDS = {", "from .mine import build_mine\n\nBOARDS = {")
    init = init.replace("}\n", '    "mine": build_mine,\n}\n')
    _write(target / "__init__.py", init)

    # A new version ships a changed board and a new one.
    _write(bundle / "a.py", "A = 2\n")
    _write(bundle / "b.py", "B = 1\n")
    _write(bundle / "__init__.py",
           'from .a import build_a\nfrom .b import build_b\n\nBOARDS = {\n    "a": build_a,\n    "b": build_b,\n}\n')

    assert sync_boards(bundle, target, "2.0") is True
    assert (target / "a.py").read_text() == "A = 2\n"
    assert (target / "mine.py").read_text() == "M = 1\n"
    merged = (target / "__init__.py").read_text()
    for needle in ("build_a", "build_b", "from .mine import build_mine", '"mine": build_mine,'):
        assert needle in merged
    assert merged.index("from .mine") < merged.index("BOARDS = {") < merged.index('"mine": build_mine')


def test_board_sync_drops_registration_of_deleted_user_board(tmp_path):
    from src.board_sync import sync_boards

    bundle, target = tmp_path / "bundle", tmp_path / "boards"
    _write(bundle / "__init__.py", "BOARDS = {\n}\n")
    _write(target / "__init__.py", 'from .gone import build_gone\n\nBOARDS = {\n    "gone": build_gone,\n}\n')
    sync_boards(bundle, target, "1.0")
    assert "gone" not in (target / "__init__.py").read_text()
