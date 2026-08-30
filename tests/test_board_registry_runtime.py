# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import sys
from pathlib import Path

from src.board_registry_runtime import load_boards


def test_board_registry_loads_from_outside_repo(monkeypatch, tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    original_path = list(sys.path)
    try:
        monkeypatch.chdir(tmp_path)
        sys.path = [p for p in sys.path if p and Path(p).resolve() != repo_root]
        boards = load_boards(reload=True)
        assert "rpi_pico" in boards
        assert "mspm0g3507" in boards
    finally:
        sys.path = original_path
