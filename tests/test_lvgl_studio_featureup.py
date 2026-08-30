# SPDX-License-Identifier: Apache-2.0
"""Static regression tests for the EEZ Studio inspired LVGL editor upgrade."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT / "web" / "index.html"
MAIN_JS = ROOT / "web" / "main.js"
STUDIO_JS = ROOT / "web" / "lvgl-studio.js"
STUDIO_CSS = ROOT / "web" / "lvgl-studio.css"
STYLES_CSS = ROOT / "web" / "styles.css"


def test_lvgl_studio_extension_is_loaded():
    html = INDEX_HTML.read_text(encoding="utf-8")
    assert 'href="lvgl-studio.css' in html
    assert 'src="lvgl-studio.js' in html
    assert html.index('src="lvgl-ui.js') < html.index('src="lvgl-studio.js')


def test_lvgl_studio_advanced_widget_contract():
    studio_js = STUDIO_JS.read_text(encoding="utf-8")
    css = STUDIO_CSS.read_text(encoding="utf-8") + STYLES_CSS.read_text(encoding="utf-8")

    for widget_type, ctor in {
        "chart": "lv_chart_create(screen)",
        "roller": "lv_roller_create(screen)",
        "led": "lv_led_create(screen)",
        "keyboard": "lv_keyboard_create(screen)",
        "list": "lv_list_create(screen)",
        "imagebutton": "lv_btn_create(screen)",
    }.items():
        assert f"defs.{widget_type}" in studio_js
        assert ctor in studio_js
        assert f"data-lvgl-studio-add = type" not in studio_js
        assert f"t-{widget_type}" in css

    for generated_call in [
        "lv_chart_set_type",
        "lv_roller_set_options",
        "lv_led_set_color",
        "lv_keyboard_set_mode",
        "lv_list_add_button",
    ]:
        assert generated_call in studio_js


def test_lvgl_studio_project_model_contract():
    studio_js = STUDIO_JS.read_text(encoding="utf-8")
    for state_field in [
        "projectSettings",
        "assets",
        "variables",
        "animations",
        "flows",
        "assetRef",
        "fontRef",
        "bind",
    ]:
        assert state_field in studio_js

    for builder in [
        "buildProjectJson",
        "buildAssetsManifest",
        "buildVariablesHeader",
        "buildAnimationPlan",
        "buildFlowPlan",
        "buildStudioReadme",
        "buildAnimationCodeAppendix",
    ]:
        assert f"function {builder}" in studio_js


def test_lvgl_studio_outputs_are_exported():
    main_js = MAIN_JS.read_text(encoding="utf-8")
    studio_js = STUDIO_JS.read_text(encoding="utf-8")

    for output_path in [
        "lvgl/ui_project.lvgl.json",
        "lvgl/assets_manifest.md",
        "lvgl/ui_state.h",
        "lvgl/animation_plan.md",
        "lvgl/flow_plan.md",
        "lvgl/README_STUDIO.md",
    ]:
        assert output_path in main_js

    for artifact_key in [
        "projectJson",
        "assetsManifest",
        "variablesHeader",
        "animationPlan",
        "flowPlan",
        "studioReadme",
    ]:
        assert artifact_key in studio_js


def test_lvgl_studio_ux_controls_exist_in_extension():
    studio_js = STUDIO_JS.read_text(encoding="utf-8")
    for element_id in [
        "lvglStudioPanel",
        "lvglStudioCommandSearch",
        "lvglStudioBtnRunCommand",
        "lvglStudioBtnAddAsset",
        "lvglStudioBtnAddVariable",
        "lvglStudioBtnAddAnimation",
        "lvglStudioExportTarget",
        "lvglStudioLvglVersion",
        "lvglStudioInspector",
        "lvglStudioInspectorBody",
    ]:
        assert element_id in studio_js

    for template_name in ["dashboard", "settings", "form"]:
        assert f'data-lvgl-template="{template_name}"' in studio_js
