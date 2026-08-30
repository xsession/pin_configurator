from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_fpga_tab_and_frontend_assets_are_wired():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    main = (ROOT / "web" / "main.js").read_text(encoding="utf-8")
    frontend = (ROOT / "web" / "fpga-bringup.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "fpga-bringup.css").read_text(encoding="utf-8")

    assert 'value="fpga-bringup"' in html
    assert 'data-app-content="fpga-bringup"' in html
    assert 'src="fpga-bringup.js' in html
    assert 'href="fpga-bringup.css' in html
    assert '"fpga-bringup": ["FPGA Bring-up"' in main
    for endpoint in (
        "/api/fpga/tools",
        "/api/fpga/plan",
        "/api/fpga/upload-bitstream",
        "/api/fpga/execute",
        "/api/fpga/artifacts",
        "/api/fpga/bundle",
    ):
        assert endpoint in frontend
    assert "data-fpga-operation=\"program_sram\"" in html
    assert "data-fpga-operation=\"program_flash\"" in html
    assert "fpga-loopback" in css
