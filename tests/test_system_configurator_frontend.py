"""System Configurator workspace: settings, clock tree and memory map views (web/system-views.js)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("web", ["web", "vscode-extension/runtime/web"])
def test_system_configurator_is_wired(web):
    html = (ROOT / web / "index.html").read_text(encoding="utf-8")
    main = (ROOT / web / "main.js").read_text(encoding="utf-8")
    views = (ROOT / web / "system-views.js").read_text(encoding="utf-8")
    assert '<option value="system">System Configurator</option>' in html
    assert 'data-app-content="system"' in html
    assert 'src="system-views.js' in html
    for view in ("settings", "clock", "memory"):
        assert f'data-sysview="{view}"' in html
    assert "window.SystemViews[systemView](body, settings, updateStatus)" in main
    assert '["ramfunc", "RAM functions"]' in main
    assert "window.SystemViews = { memory, clock, parseNum, formatLike }" in views
    # both copies of the page ship the same views
    assert views == (ROOT / "web" / "system-views.js").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_linker_numbers_keep_their_style():
    script = """
      globalThis.window = {};
      require(%s);
      const { parseNum, formatLike } = window.SystemViews;
      console.log(JSON.stringify([
        parseNum('36K'), parseNum('0x000800'), parseNum('11.111L'), parseNum('RAM'),
        formatLike('36K', 32 * 1024), formatLike('0x000800', 0x400), formatLike('0x15000', 0x16000),
        formatLike('0X0001FF', 0x2AB), formatLike('4096', 2048), formatLike('36K', 1000),
      ]));
    """ % json.dumps(str(ROOT / "web" / "system-views.js"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(out.stdout) == [
        36864, 2048, 11.111, None,
        "32K", "0x000400", "0x16000",
        "0X0002AB", "2048", "0x3e8",
    ]
