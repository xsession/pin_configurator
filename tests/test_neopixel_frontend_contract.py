from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_neopixel_tab_and_frontend_assets_are_wired():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    main = (ROOT / "web" / "main.js").read_text(encoding="utf-8")
    frontend = (ROOT / "web" / "neopixel-editor.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "neopixel-editor.css").read_text(encoding="utf-8")

    assert 'value="neopixel-patterns"' in html
    assert 'data-app-content="neopixel-patterns"' in html
    assert 'src="neopixel-editor.js' in html
    assert 'href="neopixel-editor.css' in html
    assert '"neopixel-patterns": ["NeoPixel Patterns"' in main
    assert 'window.NeopixelEditor?.render?.()' in main
    for endpoint in (
        "/api/neopixel/capabilities",
        "/api/neopixel/preview",
        "/api/neopixel/wled-state",
        "/api/neopixel/import-wled",
        "/api/neopixel/artifacts",
        "/api/neopixel/bundle",
    ):
        assert endpoint in frontend
    assert "neo-led-strip" in css
    assert "neo-matrix-preview" in css
    assert "neoMatrixWidth" in html
    assert "neoMatrixPreview" in html
    assert "startY" in frontend
    assert "matrix_presets" in frontend


def test_cleanroom_spec_is_documented():
    spec = (ROOT / "docs" / "NEOPIXEL_PATTERN_EDITOR_CLEANROOM_SPEC.md").read_text(encoding="utf-8")
    assert "clean-room" in spec.lower()
    assert "WLED JSON API" in spec
    assert "startY" in spec
    assert "ledmap.json" in spec
    assert "No copied WLED source" in spec
