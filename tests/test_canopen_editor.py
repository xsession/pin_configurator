from __future__ import annotations

import json
import zipfile

import pytest

from src import canopen_editor as canopen


def base_project(**updates):
    project = {
        "name": "Drive Adapter",
        "device": {
            "device_name": "Drive Adapter",
            "profile": "drive-402",
            "node_id": 7,
            "bitrate": 500000,
            "vendor_name": "CodeLayer",
            "vendor_number": "0x00001234",
            "product_number": "0x00000042",
            "revision_number": "0x00000002",
            "serial_number": "0x00000099",
            "heartbeat_ms": 750,
        },
        "entries": [
            {"index": "0x2000", "subindex": 0, "name": "Control command", "data_type": "UNSIGNED16", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": "0x2001", "subindex": 0, "name": "Status word", "data_type": "UNSIGNED16", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
            {"index": "0x2002", "subindex": 0, "name": "Target value", "data_type": "INTEGER32", "access": "rw", "default": "0", "pdo_mapping": "rpdo"},
            {"index": "0x2003", "subindex": 0, "name": "Actual value", "data_type": "INTEGER32", "access": "ro", "default": "0", "pdo_mapping": "tpdo"},
        ],
        "pdos": [
            {"direction": "rx", "number": 1, "name": "RPDO1 commands", "cob_id": "0x207", "mappings": [{"index": "0x2000", "subindex": 0, "bit_length": 16}, {"index": "0x2002", "subindex": 0, "bit_length": 32}]},
            {"direction": "tx", "number": 1, "name": "TPDO1 status", "cob_id": "0x187", "event_timer_ms": 100, "mappings": [{"index": "0x2001", "subindex": 0, "bit_length": 16}, {"index": "0x2003", "subindex": 0, "bit_length": 32}]},
        ],
    }
    project.update(updates)
    return project


def test_normalize_adds_mandatory_identity_and_layout_model():
    project = canopen.normalize_project(base_project())
    keys = {entry["key"] for entry in project["entries"]}
    assert "1000:00" in keys
    assert "1018:04" in keys
    assert project["device"]["node_id"] == 7
    assert project["layout"]["panes"][0]["id"] == "left"
    assert project["validation"]["ok"] is True


def test_eds_and_dcf_exports_include_pdo_and_commissioning_sections():
    eds = canopen.export_eds(base_project())
    dcf = canopen.export_dcf(base_project())
    assert "[DeviceInfo]" in eds
    assert "[2000]" in eds
    assert "[1600sub1]" in eds
    assert "DefaultValue=0x20000010" in eds
    assert "[DeviceComissioning]" in dcf
    assert "NodeID=7" in dcf
    assert "Baudrate=500000" in dcf


def test_eds_import_round_trips_basic_objects():
    eds = canopen.export_eds(base_project())
    imported = canopen.import_eds_text(eds)
    names = {entry["name"] for entry in imported["entries"]}
    assert "Control command" in names
    assert imported["device"]["node_id"] == 1  # EDS lacks commissioning; DCF supplies it.
    imported_dcf = canopen.import_eds_text(canopen.export_dcf(base_project()))
    assert imported_dcf["device"]["node_id"] == 7


def test_xdd_xdc_import_round_trip_and_commissioning():
    xdd = canopen.export_xdd(base_project())
    xdc = canopen.export_xdc(base_project())
    assert "ISO15745ProfileContainer" in xdd
    assert "parameterList" in xdd
    assert "DeviceCommissioning" in xdc
    imported = canopen.import_xdd_text(xdc)
    names = {entry["name"] for entry in imported["entries"]}
    assert "Control command" in names
    assert imported["device"]["node_id"] == 7
    assert imported["validation"]["ok"] is True


def test_profile_templates_and_network_report():
    applied = canopen.apply_profile_template(base_project(), "cia-402-minimal-drive")
    names = {entry["name"] for entry in applied["entries"]}
    assert "Controlword" in names
    assert "Statusword" in names
    report = canopen.network_pdo_report({"network": {"name": "Bench", "devices": [applied, base_project(name="IO Node")]}})
    assert "CANopen network PDO report: Bench" in report
    assert "Node" in report and "TPDOs" in report


def test_validation_blocks_overwide_pdo_and_missing_mapping():
    project = base_project(pdos=[{"direction": "tx", "number": 1, "mappings": [
        {"index": "0x2001", "subindex": 0, "bit_length": 32},
        {"index": "0x2003", "subindex": 0, "bit_length": 32},
        {"index": "0x2003", "subindex": 0, "bit_length": 8},
    ]}])
    normalized = canopen.normalize_project(project)
    assert normalized["validation"]["ok"] is False
    assert any("64 bits" in error for error in normalized["validation"]["errors"])


def test_artifacts_include_eds_dcf_reports_sdo_and_zephyr_files(tmp_path):
    files = canopen.generate_artifacts(base_project())
    assert "eds/device.eds" in files
    assert "dcf/device.dcf" in files
    assert "reports/pdo_report.md" in files
    assert "reports/network_pdo_report.md" in files
    assert "docs/object_dictionary.md" in files
    assert "xdd/device.xdd" in files
    assert "xdc/device.xdc" in files
    assert "scripts/sdo_init.py" in files
    assert "zephyr_canopen/prj_canopen_overlay.conf" in files
    assert any(name.startswith("canopennode/") and name.endswith("_od_snapshot.c") for name in files)
    assert "CONFIG_CANOPEN_NODE_ID=7" in files["zephyr_canopen/prj_canopen_overlay.conf"]
    path = canopen.write_bundle_zip(base_project(), tmp_path / "canopen.zip")
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
    assert "eds/device.eds" in names
    assert "xdd/device.xdd" in names
    assert "scripts/sdo_init.py" in names


def test_control_characters_are_rejected():
    with pytest.raises(ValueError, match="Control characters"):
        canopen.normalize_project(base_project(name="Drive\nAdapter"))
    with pytest.raises(ValueError, match="Control characters"):
        canopen.import_eds_text("[DeviceInfo]\nProductName=Bad\x01Name")


def test_python_job_runtime_canopen_capabilities_is_lightweight():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, str(root / "backend_ts" / "job_runtime.py")],
        input=json.dumps({"operation": "canopen-capabilities"}),
        text=True,
        capture_output=True,
        cwd=str(root),
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == 200
    assert payload["json"]["max_pdo_bits_classic"] == 64
    assert "xdd" in payload["json"]["formats"]


def test_flask_canopen_endpoints():
    pytest.importorskip("flask")
    import server

    client = server.app.test_client()
    validate = client.post("/api/canopen/validate", json=base_project())
    assert validate.status_code == 200
    assert validate.get_json()["validation"]["ok"] is True

    eds = client.post("/api/canopen/export-eds", json=base_project())
    assert eds.status_code == 200
    assert "[DeviceInfo]" in eds.get_json()["text"]

    xdd = client.post("/api/canopen/export-xdd", json=base_project())
    assert xdd.status_code == 200
    assert "ISO15745ProfileContainer" in xdd.get_json()["text"]

    profile = client.post("/api/canopen/apply-profile", json={**base_project(), "profile_template": "cia-401-digital-io"})
    assert profile.status_code == 200
    assert any(entry["index"] == 0x6000 for entry in profile.get_json()["entries"])

    artifacts = client.post("/api/canopen/artifacts", json=base_project())
    assert artifacts.status_code == 200
    assert "eds/device.eds" in artifacts.get_json()["files"]


def test_export_accepts_a_project_sent_back_by_the_page_with_hex_text_identity_fields():
    """The page sends normalize_project's output back with schema_version kept but the
    identity fields re-typed as text; EDS/DCF export used to fail on "0x00000000"."""
    from src.canopen_editor import export_dcf, export_eds, normalize_project

    project = normalize_project({"device": {"device_name": "Node"}})
    project["device"].update(
        vendor_number="0x00000000", product_number="0x00000001",
        revision_number="0x00000001", serial_number="0x00000000",
    )
    eds = export_eds(project)
    assert "VendorNumber=0x00000000" in eds
    assert "ProductNumber=0x00000001" in eds
    assert export_dcf(project)


def test_export_rebuilds_a_project_marked_normalized_but_missing_parts():
    from src.canopen_editor import export_eds

    assert "[DeviceInfo]" in export_eds({"schema_version": 1, "entries": []})
