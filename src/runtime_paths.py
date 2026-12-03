# SPDX-License-Identifier: Apache-2.0
"""Where the application reads its bundled files and writes user data.

Run from a checkout, everything lives next to ``server.py`` as before.  The
installed desktop app, the frozen server and the Docker image keep the bundled
files read-only and point these environment variables at a writable folder:

``PIN_CONFIGURATOR_DATA_DIR``
    uploads and board-editor drafts (default: the application folder).
``PIN_CONFIGURATOR_BOARDS_DIR``
    the board catalog package, including boards generated from datasheets
    (default: ``<application folder>/boards``).
"""

from __future__ import annotations

import os
from pathlib import Path

# In a PyInstaller build this file is <bundle>/src/runtime_paths.pyc, so the
# bundle root is found the same way as the checkout root.
APP_ROOT = Path(__file__).resolve().parents[1]


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser().resolve() if value else None


def data_dir() -> Path:
    return _env_path("PIN_CONFIGURATOR_DATA_DIR") or APP_ROOT


def boards_dir() -> Path:
    return _env_path("PIN_CONFIGURATOR_BOARDS_DIR") or APP_ROOT / "boards"


def boards_dir_overridden() -> bool:
    return _env_path("PIN_CONFIGURATOR_BOARDS_DIR") is not None


def app_version() -> str:
    try:
        return (APP_ROOT / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"
