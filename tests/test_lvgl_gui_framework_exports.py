# SPDX-License-Identifier: Apache-2.0
"""Regression tests for LVGL editor embedded GUI framework exports."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT / "web" / "index.html"
MAIN_JS = ROOT / "web" / "main.js"
MAIN_LIVE_JS = ROOT / "web" / "main-live.js"
STUDIO_JS = ROOT / "web" / "lvgl-studio.js"
FRAMEWORK_EXPORT_JS = ROOT / "web" / "lvgl-framework-export.js"
VALIDATOR = ROOT / "scripts" / "validate_lvgl_framework_exports.js"


def test_lvgl_framework_export_script_is_loaded_after_studio() -> None:
    html = INDEX_HTML.read_text(encoding="utf-8")
    assert 'src="lvgl-studio.js' in html
    assert 'src="lvgl-framework-export.js' in html
    assert html.index('src="lvgl-studio.js') < html.index('src="lvgl-framework-export.js')


def test_lvgl_framework_target_options_are_visible() -> None:
    studio_js = STUDIO_JS.read_text(encoding="utf-8")
    framework_js = FRAMEWORK_EXPORT_JS.read_text(encoding="utf-8")
    combined = studio_js + framework_js

    for target in [
        "arduino-lvgl",
        "platformio-lvgl",
        "arduino-gfx",
        "tft-espi",
        "u8g2",
        "slint",
        "qt-for-mcus",
        "touchgfx",
        "emwin",
        "embedded-wizard",
    ]:
        assert target in combined

    assert "Arduino_GFX draw sketch" in combined
    assert "TFT_eSPI draw sketch" in combined
    assert "U8g2 monochrome sketch" in combined
    assert "Slint .slint + C++" in combined


def test_lvgl_framework_exports_are_collected_as_files() -> None:
    for script in [MAIN_JS, MAIN_LIVE_JS]:
        content = script.read_text(encoding="utf-8")
        assert "lvglFrameworkExports" in content
        assert "generatedFragments.lvgl?.frameworkExports" in content
        assert "normalized.startsWith(\"frameworks/\")" in content
        assert "Embedded GUI Frameworks" in content
        assert ".qml" in content
        assert ".slint" in content


def test_lvgl_framework_export_generator_contract() -> None:
    source = FRAMEWORK_EXPORT_JS.read_text(encoding="utf-8")
    for output_path in [
        "frameworks/README_GUI_EXPORTS.md",
        "frameworks/common/ui_model.gui.json",
        "frameworks/arduino-lvgl/arduino_lvgl/arduino_lvgl.ino",
        "frameworks/platformio-lvgl/platformio.ini",
        "frameworks/arduino-gfx/arduino_gfx_ui/arduino_gfx_ui.ino",
        "frameworks/tft-espi/tft_espi_ui/tft_espi_ui.ino",
        "frameworks/u8g2/u8g2_ui/u8g2_ui.ino",
        "frameworks/slint/ui.slint",
        "frameworks/qt-for-mcus/Main.qml",
        "frameworks/touchgfx/README_TOUCHGFX.md",
        "frameworks/emwin/ui_layout_emwin.c",
        "frameworks/embedded-wizard/ui_model.embedded_wizard.json",
    ]:
        assert output_path in source

    for marker in [
        "Arduino_GFX_Library.h",
        "TFT_eSPI.h",
        "U8g2lib.h",
        "std-widgets.slint",
        "GUI_FillRoundedRect",
        "lvgl/lvgl@^9.0.0",
        "buildFrameworkExports",
        "patchBuildArtifacts",
    ]:
        assert marker in source


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_lvgl_framework_export_validator_runs() -> None:
    result = subprocess.run(
        ["node", str(VALIDATOR)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    assert "Generated" in result.stdout
    assert "GUI framework export files" in result.stdout
