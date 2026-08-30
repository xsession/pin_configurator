# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from pathlib import Path

from src.zephyr_env_assistant import (
    CONFIGURED_STATUS,
    OFFLINE_STATUS,
    bat_quote_value,
    is_zephyr_base,
    is_zephyr_sdk,
    resolve_noninteractive,
    write_batch_env,
)


def make_fake_zephyr(base: Path) -> None:
    (base / "include" / "zephyr").mkdir(parents=True)
    (base / "scripts").mkdir()
    (base / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\n")
    (base / "west.yml").write_text("manifest:\n")


def make_fake_sdk(sdk: Path) -> None:
    (sdk / "cmake" / "zephyr-sdk").mkdir(parents=True)
    (sdk / "sdk_version").write_text("0.17.4\n")


def test_detects_valid_zephyr_base_and_sdk(tmp_path, monkeypatch):
    workspace = tmp_path / "zephyrproject"
    zephyr = workspace / "zephyr"
    sdk = tmp_path / "zephyr-sdk"
    make_fake_zephyr(zephyr)
    make_fake_sdk(sdk)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("ZEPHYR_BASE", str(zephyr))
    monkeypatch.setenv("ZEPHYR_SDK_INSTALL_DIR", str(sdk))

    assert is_zephyr_base(zephyr)
    assert is_zephyr_sdk(sdk)
    plan = resolve_noninteractive()

    assert plan.cache_status == CONFIGURED_STATUS
    assert plan.values["ZEPHYR_BASE"] == str(zephyr)
    assert plan.values["ZEPHYR_SDK_INSTALL_DIR"] == str(sdk)
    assert plan.values["ZEPHYR_TOOLCHAIN_VARIANT"] == "zephyr"
    assert "PIN_CONFIGURATOR_ZEPHYR_WORKSPACE" in plan.values
    assert not plan.missing


def test_missing_tree_returns_offline_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("ZEPHYR_BASE", raising=False)
    monkeypatch.delenv("ZEPHYR_SDK_INSTALL_DIR", raising=False)
    plan = resolve_noninteractive()

    assert plan.cache_status == OFFLINE_STATUS
    assert "ZEPHYR_BASE" in plan.missing
    assert "ZEPHYR_SDK_INSTALL_DIR" in plan.missing
    assert plan.values["ZEPHYR_TOOLCHAIN_VARIANT"] == "zephyr"
    assert plan.install_hints


def test_write_batch_env_escapes_cmd_metacharacters(tmp_path):
    out = tmp_path / "env.bat"
    write_batch_env(
        out,
        {
            "ZEPHYR_BASE": r"C:\zephyr&project\zephyr",
            "ZEPHYR_SDK_INSTALL_DIR": r"C:\sdk^test",
        },
        CONFIGURED_STATUS,
        ["install hint"],
    )
    text = out.read_text(encoding="utf-8")

    assert 'set "PIN_CONFIGURATOR_ZEPHYR_ENV_STATUS=configured"' in text
    assert r'set "ZEPHYR_BASE=C:\zephyr^&project\zephyr"' in text
    assert r'set "ZEPHYR_SDK_INSTALL_DIR=C:\sdk^^test"' in text
    assert "REM - install hint" in text


def test_bat_quote_value_handles_common_metacharacters():
    assert bat_quote_value("A&B|C<D>E^F") == "A^&B^|C^<D^>E^^F"
