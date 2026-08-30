# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the packaged Zephyr 4.4 MCU/sensor database."""

from __future__ import annotations

import pathlib

from src.zephyr44_database import (
    build_database_from_zephyr_tree,
    build_packaged_seed_database,
    load_packaged_database,
)
from src.zephyr_catalog import load_zephyr_catalog


def _write_mini_zephyr(root: pathlib.Path) -> pathlib.Path:
    (root / "boards" / "demo" / "demo_board").mkdir(parents=True, exist_ok=True)
    (root / "soc" / "demo" / "demo_family").mkdir(parents=True, exist_ok=True)
    (root / "dts" / "bindings" / "sensor").mkdir(parents=True, exist_ok=True)
    (root / "dts" / "bindings" / "display").mkdir(parents=True, exist_ok=True)
    (root / "boards" / "demo" / "demo_board" / "board.yml").write_text(
        """
board:
  name: demo_board
  full_name: Demo Board
  vendor: demo
  socs:
    - name: DEMO_SOC
""".strip(),
        encoding="utf-8",
    )
    (root / "soc" / "demo" / "demo_family" / "soc.yml").write_text(
        """
vendor: demo
family:
  name: DEMO_FAMILY
socs:
  - name: DEMO_SOC
""".strip(),
        encoding="utf-8",
    )
    (root / "dts" / "bindings" / "sensor" / "demo,temp-i2c.yaml").write_text(
        """
title: Demo temperature sensor
compatible: demo,temp
include: [sensor-device.yaml, i2c-device.yaml]
properties:
  reg:
    type: int
    required: true
  odr:
    type: string
""".strip(),
        encoding="utf-8",
    )
    (root / "dts" / "bindings" / "display" / "demo,panel-spi.yaml").write_text(
        """
title: Demo Panel
compatible: demo,panel
include: [spi-device.yaml]
properties:
  x-resolution:
    type: int
    default: 128
  y-resolution:
    type: int
    default: 64
""".strip(),
        encoding="utf-8",
    )
    return root


def test_packaged_seed_database_is_large_and_provenanced():
    db = build_packaged_seed_database(generated_at="2026-08-28T00:00:00Z")

    assert db["zephyr_version"] == "4.4.0"
    assert db["summary"]["mcu_count"] >= 50
    assert db["summary"]["sensor_count"] >= 150
    assert db["summary"]["soc_count"] >= 50
    assert db["provenance"]["mode"] == "packaged-seed"
    assert "not redistributed" in db["provenance"]["redistribution_note"].lower()
    assert any(item["name"] == "nrf52840dk_nrf52840" for item in db["mcus"])
    assert any(item["compatible"] == "bosch,bme280" for item in db["sensors"])
    assert any(item["compatible"] == "invensense,icm42688" for item in db["sensors"])


def test_load_packaged_database_reads_snapshot_file():
    db = load_packaged_database()
    assert db["summary"]["total_device_count"] >= 250
    assert db["root"].startswith("packaged:")


def test_load_zephyr_catalog_without_root_uses_packaged_snapshot(monkeypatch):
    monkeypatch.delenv("ZEPHYR_BASE", raising=False)
    db = load_zephyr_catalog(refresh=True)
    assert db["root"].startswith("packaged:")
    assert db["summary"]["sensor_count"] >= 150


def test_build_database_from_local_zephyr_tree_and_datasheet_cache(tmp_path):
    zephyr = _write_mini_zephyr(tmp_path / "zephyr")
    pdf_cache = tmp_path / "datasheets"
    pdf_cache.mkdir()
    fake_pdf = pdf_cache / "DEMO_SOC_reference_manual.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n% fake datasheet for hashing only\n")

    db = build_database_from_zephyr_tree(zephyr, datasheet_dir=pdf_cache, generated_at="2026-08-28T00:00:00Z")

    assert db["root"] == str(zephyr)
    assert db["summary"]["mcu_count"] == 1
    assert db["summary"]["sensor_count"] == 1
    assert db["summary"]["display_count"] == 1
    assert db["summary"]["soc_count"] >= 2
    assert db["summary"]["datasheet_enrichment_count"] == 1
    assert db["datasheet_enrichments"][0]["path"] == "DEMO_SOC_reference_manual.pdf"
    assert db["sensors"][0]["compatible"] == "demo,temp"
