# SPDX-License-Identifier: Apache-2.0
"""The LVGL Layout and CHSM workspaces were removed (they live in the embeddyn Lab now).
No script the page loads may still call one of their helpers: one missing function stops
the whole page from starting (the protocol editor once called lvglCodeSymbol)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB_DIRS = [ROOT / "web", ROOT / "vscode-extension" / "runtime" / "web"]
CALL = re.compile(r"(?<![\w$.])((?:lvgl|Lvgl|LVGL|chsm|Chsm|CHSM)\w*)\s*\(")


def _loaded_scripts(web: Path) -> list[Path]:
    html = (web / "index.html").read_text(encoding="utf-8")
    names = re.findall(r'<script[^>]*\bsrc="/?([^"?]+\.js)', html)
    return [web / name for name in names if not name.startswith("http")]


@pytest.mark.parametrize("web", WEB_DIRS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_loaded_scripts_call_no_lvgl_or_chsm_helper(web: Path):
    scripts = _loaded_scripts(web)
    assert scripts, "index.html loads no scripts"
    calls = {
        f"{script.name}: {name}"
        for script in scripts
        if script.exists()
        for name in CALL.findall(script.read_text(encoding="utf-8"))
    }
    assert calls == set()


@pytest.mark.parametrize("web", WEB_DIRS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_index_loads_no_lvgl_or_chsm_asset_and_every_script_exists(web: Path):
    html = (web / "index.html").read_text(encoding="utf-8")
    assert not re.search(r'(src|href)="[^"]*(lvgl|chsm)[^"]*"', html, re.IGNORECASE)
    assert [s.name for s in _loaded_scripts(web) if not s.exists()] == []
