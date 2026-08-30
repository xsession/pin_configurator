# SPDX-License-Identifier: Apache-2.0
"""Static contract checks for the CHSM browser workbench."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT / "web" / "index.html"
MAIN_JS = ROOT / "web" / "main.js"
CHSM_JS = ROOT / "web" / "chsm-editor.js"
LVGL_STUDIO_CSS = ROOT / "web" / "lvgl-studio.css"


def test_chsm_editor_tab_is_wired_into_main_shell():
    html = INDEX_HTML.read_text(encoding="utf-8")
    main = MAIN_JS.read_text(encoding="utf-8")

    assert 'value="state-machine"' in html
    assert 'data-app-tab="state-machine"' in html
    assert 'data-app-content="state-machine"' in html
    assert 'id="chsmCanvas"' in html
    assert 'id="chsmInspector"' in html
    assert 'id="chsmBtnGenerate"' in html
    assert 'id="chsmCodeTarget"' in html
    assert 'src="chsm-editor.js' in html
    assert '"state-machine": ["State Machine / CHSM"' in main
    assert 'window.ChsmEditor?.render?.()' in main
    assert 'chsm_workspace' in main
    assert 'generatedFragments.chsm?.files' in main


def test_chsm_editor_exposes_unified_features():
    js = CHSM_JS.read_text(encoding="utf-8")
    css = LVGL_STUDIO_CSS.read_text(encoding="utf-8")

    for token in [
        "normalizeMachine",
        "validateMachine",
        "expandedSources",
        "transitionRecords",
        "buildArtifacts",
        "generateOutputs",
        "parseLooseText",
        "window.ChsmEditor",
        "window.chsmSerializeState",
        "window.chsmRestoreState",
        "cHeader",
        "cSource",
        "arduinoCode",
        "zephyrSmfHeader",
        "zephyrSmfSource",
        "zephyrPrjConf",
        "systemVerilog",
        "verilogCode",
        "vhdlCode",
        "pythonCode",
        "jsCode",
        "javaCode",
        "mermaid",
        "plantuml",
        "dot",
        "TRANSITION_CONFLICT",
        "UNREACHABLE_STATE",
        "transition.sources || [transition.source]",
    ]:
        assert token in js

    for cls in [".chsm-workbench", ".chsm-canvas", ".chsm-state.active", ".chsm-transition.selected", ".chsm-validation-list"]:
        assert cls in css
