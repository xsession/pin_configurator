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
    assert "window.SystemViews = { memory, clock, parseNum, formatLike, memoryRegions, flashLayout }" in views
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


def _flash_layout(files):
    """The flash map of linker files: {file: {region: (origin, length)}}."""
    items = [{"id": f"linker:{file}:{name}.{field}", "value": value, "source": {"kind": "linker"}}
             for file, regions in files.items() for name, pair in regions.items()
             for field, value in zip(("origin", "length"), pair)]
    script = """
      globalThis.window = {};
      require(%s);
      const { memoryRegions, flashLayout } = window.SystemViews;
      const layout = flashLayout(memoryRegions({ items: %s }));
      console.log(JSON.stringify(layout && [layout.list.map((r) => [r.role, r.name, r.start, r.size]), layout.problems]));
    """ % (json.dumps(str(ROOT / "web" / "system-views.js")), json.dumps(items))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_bootloader_and_application_share_one_flash_map():
    ram = ("0x20000000", "0x400")
    listed, problems = _flash_layout({
        "fw/boot.ld": {"BOOT": ("0x00000000", "0x800"), "RAM": ram},
        "fw/app.ld": {"APP": ("0x00000800", "0x13f0"), "RECORD": ("0x1bf0", "16"), "PARAMS": ("0x1c00", "1K"), "RAM": ram}})
    assert listed == [["boot", "BOOT", 0, 0x800], ["app", "APP", 0x800, 0x13F0],
                      ["record", "RECORD", 0x1BF0, 16], ["params", "PARAMS", 0x1C00, 1024]]
    assert problems == []

    # an application still linked at the start of the flash
    listed, problems = _flash_layout({
        "boot.ld": {"FLASH": ("0x0", "2K"), "RAM": ram}, "main.ld": {"FLASH": ("0x0", "8K"), "RAM": ram}})
    assert sorted(row[0] for row in listed) == ["app", "boot"]
    assert len(problems) == 1 and "share 2 KiB from 0x0" in problems[0]

    # no word about it: the image at the lowest address starts first
    listed, _ = _flash_layout({
        "first.ld": {"FLASH": ("0x08000000", "32K")}, "second.ld": {"FLASH": ("0x08008000", "96K")}})
    assert [row[0] for row in listed] == ["boot", "app"]

    # both in one file; and a project with a single image has no such map
    listed, _ = _flash_layout({"chip.ld": {"BOOTLOADER": ("0", "16K"), "SLOT0": ("16K", "64K"), "NVS": ("80K", "8K"), "RAM": ram}})
    assert [row[0] for row in listed] == ["boot", "app", "params"]
    assert _flash_layout({"chip.ld": {"FLASH": ("0", "128K"), "RAM": ram}}) is None


@pytest.mark.parametrize("web", ["web", "vscode-extension/runtime/web"])
def test_right_click_menus_are_wired(web):
    html = (ROOT / web / "index.html").read_text(encoding="utf-8")
    assert html.index('src="context-menu.js') < html.index('src="main.js')
    for name in ("context-menu.js", "main.js", "styles.css"):
        assert (ROOT / web / name).read_bytes() == (ROOT / "web" / name).read_bytes(), name
    main = (ROOT / web / "main.js").read_text(encoding="utf-8")
    assert "pinMenu(event, parseInt(el.dataset.pin))" in main and "peripheralMenu(event, p, row)" in main
