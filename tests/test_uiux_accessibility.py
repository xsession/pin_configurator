# SPDX-License-Identifier: Apache-2.0
"""Static contracts for the UI/UX remediation pass."""

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "web" / "main.js").read_text(encoding="utf-8")
LVGL_JS = (ROOT / "web" / "lvgl-ui.js").read_text(encoding="utf-8")
LVGL_TS = (ROOT / "web" / "ts" / "lvgl-ui.ts").read_text(encoding="utf-8")


def test_application_has_semantic_navigation_and_main_landmark():
    assert '<nav class="app-tab-selector" aria-label="Application sections">' in INDEX
    assert '<main id="appMain" class="app-main" tabindex="-1">' in INDEX
    assert '<optgroup label="Configure">' in INDEX
    assert '<optgroup label="Design">' in INDEX
    assert '<optgroup label="Import and assets">' in INDEX
    assert 'id="appSectionTitle"' in INDEX
    assert 'id="appSectionDescription"' in INDEX
    assert 'const APP_SECTION_META = {' in MAIN


def test_focus_contrast_and_motion_preferences_are_explicit():
    assert '--fg-dim: #a6adc8;' in INDEX
    assert '--focus-ring: #f9e2af;' in INDEX
    assert ':where(button, input, select, textarea, [tabindex]):focus-visible' in INDEX
    assert '@media (prefers-reduced-motion: reduce)' in INDEX
    assert 'font-family: system-ui' in INDEX


def test_module_configurator_opens_useful_content_and_supports_keyboard_navigation():
    assert 'modActiveId = modModules[0]?.id || null;' in MAIN
    assert 'if (modActiveId) modSelectModule(modActiveId);' in MAIN
    assert 'role="listbox" aria-label="Zephyr modules"' in INDEX
    assert 'data-mod-id="${m.id}" role="option"' in MAIN
    assert 'aria-selected="${m.id === modActiveId' in MAIN
    assert 'event.key === "ArrowDown"' in MAIN
    assert 'event.key === "ArrowUp"' in MAIN
    assert 'aria-label="Enable ${escapeHtml(m.name)} in generated output"' in MAIN
    assert 'role="button" tabindex="0" aria-expanded="true"' in MAIN


def test_pin_summary_is_collapsible_and_file_actions_are_unambiguous():
    assert 'id="pinSummaryToggle"' in INDEX
    assert 'id="pinSummaryBodyContainer"' in INDEX
    assert 'collapsePreference: null' in MAIN
    assert 'function setPinSummaryCollapsed' in MAIN
    assert 'syncPinSummaryCollapsed(rows.length);' in MAIN
    assert '>Load Project File</button>' in INDEX
    assert '>Import Config</button>' in INDEX
    assert '>Generate Files</button>' in INDEX
    assert '>Save Project File</button>' in INDEX
    assert '>Write to Zephyr Project</button>' in INDEX
    assert '>Save to Project</button>' not in INDEX


def test_lvgl_toolbar_is_grouped_and_canvas_has_fit_control_in_source_and_runtime():
    assert 'aria-label="LVGL editor controls"' in INDEX
    assert 'aria-label="Canvas tools"' in INDEX
    assert 'aria-label="Canvas zoom"' in INDEX
    assert 'aria-label="Screen and file controls"' in INDEX
    assert 'aria-label="Clipboard and history"' in INDEX
    assert 'aria-label="Preview and generation"' in INDEX
    assert 'id="lvglBtnZoomFit"' in INDEX
    for source in (LVGL_JS, LVGL_TS):
        assert 'function fitCanvasView()' in source
        assert '"#lvglBtnZoomFit"' in source
        assert 'fitCanvasView,' in source


def test_dense_editor_breakpoints_preserve_working_columns():
    assert '@media (min-width: 901px) and (max-width: 1280px)' in INDEX
    assert 'grid-template-columns: 300px minmax(0, 1fr);' in INDEX
    assert '@media (min-width: 1041px) and (max-width: 1400px)' in INDEX
    assert 'grid-template-columns: 220px minmax(0, 1fr) 260px;' in INDEX
    assert '.proto-editor-form { grid-template-columns: 1fr; }' in INDEX


def test_dialogs_status_and_dynamic_controls_have_accessibility_support():
    assert 'role="status" aria-live="polite" aria-atomic="true"' in INDEX
    assert 'function installModalAccessibility()' in MAIN
    assert 'dialog.setAttribute("role", "dialog")' in MAIN
    assert 'dialog.setAttribute("aria-modal", "true")' in MAIN
    assert 'installDynamicKeyboardSupport();' in MAIN
    assert 'ensureControlAccessibleName' in MAIN
    assert 'role="button" tabindex="0" aria-label="Upload MCU datasheet PDF"' in INDEX
    assert 'role="button" tabindex="0" aria-label="Upload sensor datasheet PDF"' in INDEX


def test_touch_targets_and_narrow_module_layout_are_supported():
    assert '.checkbox-hit-target {' in INDEX
    assert 'min-width: 32px;' in INDEX
    assert '.periph-signal-chip { min-width: 32px; }' in INDEX
    assert '.modcfg-sidebar {' in INDEX
    assert 'max-height: 42vh;' in INDEX
    assert 'checkbox-hit-target mod-enable-target' in MAIN
    assert 'e.target.closest(".mod-enable-target")' in MAIN
    assert 'prop-row checkbox-row' in MAIN
    assert 'id="pinMobileNav"' in INDEX
    assert 'data-pin-pane="canvas"' in INDEX
    assert 'function pinActivateMobilePane' in MAIN
    assert 'window.pinUiuxActivatePane = pinActivateMobilePane;' in MAIN
