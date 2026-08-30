from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import fpga_bringup as fpga


def base_config(**updates):
    config = {
        "vendor": "amd",
        "cable": "digilent_hs3",
        "fpga_part": "xc7a35tfgg484",
        "jtag_frequency": 6_000_000,
        "chain_index": 0,
        "verify": True,
        "reset_after": True,
    }
    config.update(updates)
    return config


def test_openfpgaloader_detect_command_is_structured_argv(monkeypatch):
    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "/tools/openFPGALoader")
    argv = fpga.build_openfpgaloader_command(base_config(), "detect")
    assert argv[0] == "/tools/openFPGALoader"
    assert argv[1:3] == ["-c", "digilent_hs3"]
    assert "--fpga-part" in argv
    assert "--detect" in argv
    assert all(";" not in arg for arg in argv)


def test_program_flash_adds_verify_external_flash_and_offset(monkeypatch, tmp_path):
    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "openFPGALoader")
    bitstream = tmp_path / "design.bit"
    bitstream.write_bytes(b"bitstream")
    argv = fpga.build_openfpgaloader_command(base_config(
        bitstream=str(bitstream), external_flash=True, flash_offset="0x100000", target_flash="primary"
    ), "program_flash")
    assert "-f" in argv
    assert "--external-flash" in argv
    assert "--verify" in argv
    assert argv[argv.index("--offset") + 1] == str(0x100000)
    assert argv[argv.index("--target-flash") + 1] == "primary"
    assert argv[-1] == str(bitstream)


def test_bulk_erase_requires_explicit_confirmation(monkeypatch):
    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "openFPGALoader")
    with pytest.raises(ValueError, match="confirm_destructive"):
        fpga.build_openfpgaloader_command(base_config(), "bulk_erase")
    argv = fpga.build_openfpgaloader_command(base_config(confirm_destructive=True), "bulk_erase")
    assert "--bulk-erase" in argv


def test_inspect_bitstream_hash_and_metadata(tmp_path):
    image = tmp_path / "sample.bit"
    image.write_bytes(b"hello fpga")
    info = fpga.inspect_bitstream(str(image))
    assert info["name"] == "sample.bit"
    assert info["size"] == 10
    assert info["format"] == "AMD/Xilinx bitstream"
    assert len(info["sha256"]) == 64


def test_generate_smoke_test_emits_three_hdls_and_cross_vendor_constraints():
    files = fpga.generate_smoke_test(base_config(
        clock_pin="E3", led_pin="H5", reset_pin="D9", clock_hz=100_000_000,
        loopbacks=[{"input_pin": "A1", "output_pin": "B1"}],
    ))
    assert "smoke_test/fpga_bringup_smoke.sv" in files
    assert "smoke_test/fpga_bringup_smoke.v" in files
    assert "smoke_test/fpga_bringup_smoke.vhd" in files
    assert "PACKAGE_PIN E3" in files["smoke_test/constraints/amd_xilinx.xdc"]
    assert "create_clock" in files["smoke_test/constraints/intel.sdc"]
    assert 'LOCATE COMP "led" SITE "H5"' in files["smoke_test/constraints/lattice.lpf"]
    assert 'IO_LOC "clk" E3' in files["smoke_test/constraints/gowin.cst"]
    assert "set_io loop_out_0 B1" in files["smoke_test/constraints/generic.pcf"]


def test_smoke_test_rejects_duplicate_package_pin():
    with pytest.raises(ValueError, match="Duplicate package-pin"):
        fpga.generate_smoke_test(base_config(clock_pin="E3", led_pin="E3"))


def test_bringup_artifacts_keep_flash_programming_out_of_default_script(tmp_path, monkeypatch):
    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "openFPGALoader")
    image = tmp_path / "demo.bit"
    image.write_bytes(b"demo")
    files = fpga.generate_bringup_artifacts(base_config(
        bitstream=str(image), clock_pin="E3", led_pin="H5"
    ))
    script = files["commands/bringup.sh"]
    assert "--scan-usb" in script
    assert "--detect" in script
    assert "-m" in script
    # Nonvolatile programming remains explicit, not an automatic script step.
    assert " --verify" not in script
    assert "program_flash" not in script
    manifest = json.loads(files["bringup_manifest.json"])
    assert manifest["schema_version"] == 1
    assert manifest["config"]["fpga_part"] == "xc7a35tfgg484"


def test_parse_programmer_output_extracts_devices_and_flash():
    parsed = fpga.parse_programmer_output("""
    Cable USB probe: Digilent serial ABC
    device idcode 0x0362d093 model: xc7a35t
    SPI flash detected JEDEC ef4019
    """)
    assert parsed["devices"][0]["idcode"] == "0x0362d093"
    assert parsed["flashes"]
    assert parsed["probes"]



def test_live_flash_program_requires_confirmation(tmp_path):
    tool = tmp_path / "openFPGALoader"
    tool.write_text("#!/bin/sh\necho programmed\n", encoding="utf-8")
    tool.chmod(0o755)
    image = tmp_path / "demo.bit"
    image.write_bytes(b"demo")
    config = base_config(tool_path=str(tool), bitstream=str(image))
    with pytest.raises(ValueError, match="confirm_destructive"):
        fpga.execute_openfpgaloader(config, "program_flash")
    result = fpga.execute_openfpgaloader({**config, "confirm_destructive": True}, "program_flash")
    assert result["ok"] is True
    assert "programmed" in result["stdout"]


def test_live_detect_executes_fake_programmer_without_shell(tmp_path):
    tool = tmp_path / "openFPGALoader"
    tool.write_text("#!/bin/sh\necho 'device idcode 0x0362d093 model: xc7a35t'\n", encoding="utf-8")
    tool.chmod(0o755)
    result = fpga.execute_openfpgaloader(base_config(tool_path=str(tool)), "detect")
    assert result["ok"] is True
    assert result["parsed"]["devices"][0]["idcode"] == "0x0362d093"


def test_fpga_config_rejects_control_characters_in_script_fields():
    with pytest.raises(ValueError, match="Control characters"):
        fpga.normalize_config(base_config(bitstream="safe.bit\nopenFPGALoader --bulk-erase"))
    with pytest.raises(ValueError, match="Control characters"):
        fpga.normalize_config(base_config(hw_server_url="localhost:3121\nexit"))


def test_vendor_script_generation_quotes_paths_for_shells():
    files = fpga.generate_bringup_artifacts(base_config(
        vendor="intel",
        cable="USB-Blaster",
        bitstream="build outputs/design image.sof",
    ))
    assert "quartus_pgm -c USB-Blaster -m jtag -o 'p;build outputs/design image.sof'" in files["commands/quartus_program.sh"]
    assert "& quartus_pgm -c 'USB-Blaster' -m jtag -o 'p;build outputs/design image.sof'" in files["commands/quartus_program.ps1"]

    amd_files = fpga.generate_bringup_artifacts(base_config(
        vendor="amd",
        bitstream="build outputs/design image.bit",
        hw_server_url="localhost:3121",
    ))
    assert "connect_hw_server -url {localhost:3121}" in amd_files["commands/vivado_program.tcl"]
    assert "set_property PROGRAM.FILE {build outputs/design image.bit}" in amd_files["commands/vivado_program.tcl"]


def test_generated_powershell_plan_uses_literal_arguments(monkeypatch):
    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "openFPGALoader")
    plan = fpga.build_operation_plan(base_config(bitstream="build outputs/demo design.bit"))
    sram = next(item for item in plan["commands"] if item["operation"] == "program_sram")
    assert "'build outputs/demo design.bit'" in sram["display_windows"]

def test_flask_fpga_plan_and_artifacts_endpoints(monkeypatch):
    pytest.importorskip("flask")
    import server

    monkeypatch.setattr(fpga, "_resolve_openfpgaloader", lambda _config: "openFPGALoader")
    client = server.app.test_client()
    plan = client.post("/api/fpga/plan", json=base_config())
    assert plan.status_code == 200
    assert any(item["operation"] == "detect" for item in plan.get_json()["commands"])

    artifacts = client.post("/api/fpga/artifacts", json=base_config(clock_pin="E3", led_pin="H5"))
    assert artifacts.status_code == 200
    files = artifacts.get_json()["files"]
    assert "smoke_test/fpga_bringup_smoke.sv" in files
