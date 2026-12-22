# SPDX-License-Identifier: Apache-2.0
"""Static contracts for the UI/UX remediation pass."""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
LOOK = (ROOT / "web" / "lab-look.css").read_text(encoding="utf-8")
THEME = (ROOT / "web" / "theme.js").read_text(encoding="utf-8")
MAIN = (ROOT / "web" / "main.js").read_text(encoding="utf-8")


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
    assert '--focus-ring: var(--accent);' in INDEX
    assert ':where(button, input, select, textarea, [tabindex]):focus-visible' in INDEX
    assert '@media (prefers-reduced-motion: reduce)' in INDEX
    assert 'system-ui' in LOOK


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
    assert 'syncPinSummaryCollapsed();' in MAIN
    assert '>Load Project File</button>' in INDEX
    assert '>Import Config</button>' in INDEX
    assert '>Generate Files</button>' in INDEX
    assert '>Save Project File</button>' in INDEX
    assert '>Write to Zephyr Project</button>' in INDEX
    assert '>Save to Project</button>' not in INDEX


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
    coarse = LOOK[LOOK.index('@media (pointer: coarse)'):]
    assert '--ctl: 32px;' in coarse
    assert '.periph-signal-chip { min-width: 32px;' in coarse
    assert '.modcfg-sidebar {' in INDEX
    assert 'max-height: 42vh;' in INDEX
    assert 'checkbox-hit-target mod-enable-target' in MAIN
    assert 'e.target.closest(".mod-enable-target")' in MAIN
    assert 'prop-row checkbox-row' in MAIN
    assert 'id="pinMobileNav"' in INDEX
    assert 'data-pin-pane="canvas"' in INDEX
    assert 'function pinActivateMobilePane' in MAIN
    assert 'window.pinUiuxActivatePane = pinActivateMobilePane;' in MAIN


def _tokens(block):
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,6});", block))


def _contrast(one, other):
    def light(value):
        value = value.lstrip("#")
        value = "".join(c * 2 for c in value) if len(value) == 3 else value
        parts = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_page_opens_on_the_pins_and_every_workspace_has_an_address():
    assert 'const APP_HOME = "configurator";' in MAIN
    assert 'activateAppTab(appTabFromAddress());' in MAIN
    assert '<div class="tab-content active" data-app-content="configurator">' in INDEX
    assert INDEX.count('class="tab-content active"') == 1
    pages = re.findall(r'data-app-content="([\w-]+)"', INDEX[INDEX.index("<main"):])
    assert len(pages) == 15
    for page in pages:                               # in the bar, in the list of narrow windows, and with a title
        assert INDEX.count(f'data-app-tab="{page}"') == 1, page
        assert INDEX.count(f'<option value="{page}">') == 1, page
        assert re.search(rf'^  "?{page}"?: \[', MAIN, re.M), page


def test_both_themes_are_readable_and_the_host_chooses():
    dark = _tokens(INDEX[INDEX.index(":root {"):INDEX.index(':root[data-theme="light"]')])
    light = _tokens(INDEX[INDEX.index(':root[data-theme="light"]'):INDEX.index("body {")])
    for theme in (dark, light):
        for text in ("fg", "fg-dim", "accent", "green", "red", "yellow"):
            for ground in ("bg", "bg2", "bg3"):
                assert _contrast(theme[text], theme[ground]) >= 4.5, (text, ground)
        assert _contrast(theme["on-primary"], theme["primary"]) >= 4.5
    assert INDEX.index("theme.js") < INDEX.index("<style>")       # before the first paint
    assert "embeddyn:theme" in THEME and "event.source === window.parent" in THEME


def test_tokens_do_not_refer_to_themselves():
    for name, value in re.findall(r"^\s*--([\w-]+):([^;]*);", INDEX, re.M):
        assert f"var(--{name})" not in value, name


def test_nothing_is_added_to_a_project_that_nobody_asked_for():
    protocols = (ROOT / "web" / "protocol-editor.js").read_text(encoding="utf-8")
    default = protocols[protocols.index("function protocolDefaultState"):]
    assert "entries: []," in default[:default.index("\n}")]
    interrupts = (ROOT / "web" / "interrupt-configurator.js").read_text(encoding="utf-8")
    assert "if (!periphStates?.[inst.instance]) return;" in interrupts
