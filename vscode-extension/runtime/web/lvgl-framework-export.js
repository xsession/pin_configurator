(() => {
  const EXPORT_VERSION = "gui-frameworks-2026-08";
  const FRAMEWORK_TARGETS = [
    { value: "zephyr", label: "Zephyr LVGL app", tier: "native" },
    { value: "arduino-lvgl", label: "Arduino LVGL sketch", tier: "native" },
    { value: "platformio-lvgl", label: "PlatformIO LVGL project", tier: "native" },
    { value: "arduino-gfx", label: "Arduino_GFX draw sketch", tier: "starter" },
    { value: "tft-espi", label: "TFT_eSPI draw sketch", tier: "starter" },
    { value: "u8g2", label: "U8g2 monochrome sketch", tier: "starter" },
    { value: "slint", label: "Slint .slint + C++", tier: "starter" },
    { value: "qt-for-mcus", label: "Qt for MCUs QML skeleton", tier: "skeleton" },
    { value: "touchgfx", label: "TouchGFX View skeleton", tier: "skeleton" },
    { value: "emwin", label: "SEGGER emWin C draw module", tier: "starter" },
    { value: "embedded-wizard", label: "Embedded Wizard model export", tier: "skeleton" },
    { value: "portable-c", label: "Portable C module", tier: "native" },
  ];

  function clone(value) {
    return JSON.parse(JSON.stringify(value || {}));
  }

  function cSymbol(name, fallback = "symbol") {
    const raw = String(name || fallback)
      .trim()
      .replace(/[^A-Za-z0-9_]+/g, "_")
      .replace(/^_+/, "");
    const normalized = raw || fallback;
    const identifier = /^[A-Za-z_]/.test(normalized) ? normalized : `_${normalized}`;
    return ["switch", "default", "class", "template", "namespace", "operator"].includes(identifier.toLowerCase())
      ? `${identifier}_obj`
      : identifier;
  }

  function escapeC(value) {
    return JSON.stringify(String(value ?? ""));
  }

  function cssColor(value, fallback = "#111827") {
    const candidate = String(value || fallback).trim();
    return /^#[0-9A-Fa-f]{6}$/.test(candidate) ? candidate : fallback;
  }

  function rgb565(value, fallback = "#111827") {
    const hex = cssColor(value, fallback).slice(1);
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    const packed = ((r & 0xf8) << 8) | ((g & 0xfc) << 3) | (b >> 3);
    return `0x${packed.toString(16).toUpperCase().padStart(4, "0")}`;
  }

  function optionLines(node) {
    return String(node?.options || "Option A\nOption B\nOption C")
      .split(/\r?\n/)
      .map(entry => entry.trim())
      .filter(Boolean);
  }

  function nodeText(node) {
    if (node?.type === "checkbox") return `${node.checked ? "[x]" : "[ ]"} ${node.text || "Checkbox"}`;
    if (node?.type === "switch") return `${node.text || "Switch"}: ${node.checked ? "ON" : "OFF"}`;
    if (["dropdown", "roller", "list"].includes(node?.type)) {
      const options = optionLines(node);
      return node.text || options[Number(node.value || 0)] || options[0] || node.type;
    }
    if (["slider", "bar", "arc", "chart"].includes(node?.type)) return `${node.text || node.type}: ${Number(node.value ?? 0)}`;
    if (node?.type === "textarea") return node.text || node.placeholder || "Textarea";
    return node?.text || node?.name || node?.type || "Widget";
  }

  function normalizedState(inputState) {
    const raw = clone(inputState);
    if (window.LvglModel?.normalizeState) {
      return window.LvglModel.normalizeState(raw, { cloneJson: clone });
    }
    return raw;
  }

  function drawShape(node, api) {
    const x = Math.round(Number(node.x) || 0);
    const y = Math.round(Number(node.y) || 0);
    const w = Math.max(1, Math.round(Number(node.w) || 1));
    const h = Math.max(1, Math.round(Number(node.h) || 1));
    const r = Math.max(0, Math.round(Number(node.radius) || 0));
    const bg = node.bg || "#1e293b";
    const fg = node.color || "#f8fafc";
    const text = nodeText(node);
    const cx = x + 6;
    const cy = Math.max(y + 12, y + Math.round(h / 2));
    if (api === "arduino-gfx") {
      return [
        `  gfx->fillRoundRect(${x}, ${y}, ${w}, ${h}, ${r}, ${rgb565(bg)});`,
        `  gfx->drawRoundRect(${x}, ${y}, ${w}, ${h}, ${r}, ${rgb565(fg)});`,
        `  gfx->setTextColor(${rgb565(fg)}, ${rgb565(bg)});`,
        `  gfx->setCursor(${cx}, ${cy});`,
        `  gfx->print(${escapeC(text)});`,
      ];
    }
    if (api === "tft-espi") {
      return [
        `  tft.fillRoundRect(${x}, ${y}, ${w}, ${h}, ${r}, ${rgb565(bg)});`,
        `  tft.drawRoundRect(${x}, ${y}, ${w}, ${h}, ${r}, ${rgb565(fg)});`,
        `  tft.setTextColor(${rgb565(fg)}, ${rgb565(bg)});`,
        `  tft.drawString(${escapeC(text)}, ${cx}, ${Math.max(y + 4, cy - 8)});`,
      ];
    }
    if (api === "u8g2") {
      const monoText = text.replace(/[^ -~]+/g, "?");
      return [
        `  u8g2.drawRFrame(${x}, ${y}, ${w}, ${h}, ${Math.min(r, 8)});`,
        `  u8g2.drawStr(${cx}, ${Math.max(y + 12, cy)}, ${escapeC(monoText)});`,
      ];
    }
    if (api === "emwin") {
      return [
        `    GUI_SetColor(${rgb888(bg)});`,
        `    GUI_FillRoundedRect(${x}, ${y}, ${x + w}, ${y + h}, ${r});`,
        `    GUI_SetColor(${rgb888(fg)});`,
        `    GUI_DrawRoundedRect(${x}, ${y}, ${x + w}, ${y + h}, ${r});`,
        `    GUI_DispStringAt(${escapeC(text)}, ${cx}, ${Math.max(y + 4, cy - 8)});`,
      ];
    }
    return [];
  }

  function rgb888(value, fallback = "#111827") {
    return `0x${cssColor(value, fallback).slice(1).toUpperCase()}`;
  }

  function buildDrawSketch(state, api) {
    const screen = (state.screens || [])[0] || { name: "screen_main", w: 320, h: 240, bg: "#000000", nodes: [] };
    const fn = `draw_${cSymbol(screen.name || "screen_main", "screen")}`;
    const title = api === "arduino-gfx" ? "Arduino_GFX" : api === "tft-espi" ? "TFT_eSPI" : "U8g2";
    const lines = [];
    lines.push(`// Generated ${title} sketch from Pin Configurator LVGL Studio layout.`);
    lines.push(`// Support tier: starter draw-code export. Replace display constructor with your hardware wiring.`);
    if (api === "arduino-gfx") {
      lines.push("#include <Arduino.h>");
      lines.push("#include <Arduino_GFX_Library.h>");
      lines.push("");
      lines.push("Arduino_GFX *gfx = nullptr; // TODO: create Arduino_DataBus and display instance for your board.");
      lines.push("");
      lines.push(`void ${fn}() {`);
      lines.push("  if (!gfx) return;");
      lines.push(`  gfx->fillScreen(${rgb565(screen.bg || "#000000")});`);
      (screen.nodes || []).forEach(node => drawShape(node, api).forEach(line => lines.push(line)));
      lines.push("}");
      lines.push("");
      lines.push("void setup() {");
      lines.push("  Serial.begin(115200);");
      lines.push("  // TODO: gfx = new Arduino_ST7789(...); gfx->begin();");
      lines.push(`  ${fn}();`);
      lines.push("}");
      lines.push("");
      lines.push("void loop() {}");
    } else if (api === "tft-espi") {
      lines.push("#include <Arduino.h>");
      lines.push("#include <TFT_eSPI.h>");
      lines.push("");
      lines.push("TFT_eSPI tft;");
      lines.push("");
      lines.push(`void ${fn}() {`);
      lines.push(`  tft.fillScreen(${rgb565(screen.bg || "#000000")});`);
      (screen.nodes || []).forEach(node => drawShape(node, api).forEach(line => lines.push(line)));
      lines.push("}");
      lines.push("");
      lines.push("void setup() {");
      lines.push("  Serial.begin(115200);");
      lines.push("  tft.init();");
      lines.push("  tft.setRotation(1);");
      lines.push(`  ${fn}();`);
      lines.push("}");
      lines.push("");
      lines.push("void loop() {}");
    } else {
      lines.push("#include <Arduino.h>");
      lines.push("#include <U8g2lib.h>");
      lines.push("");
      lines.push("U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0);");
      lines.push("");
      lines.push(`void ${fn}() {`);
      lines.push("  u8g2.clearBuffer();");
      lines.push("  u8g2.setFont(u8g2_font_6x10_tf);");
      (screen.nodes || []).forEach(node => drawShape(node, api).forEach(line => lines.push(line)));
      lines.push("  u8g2.sendBuffer();");
      lines.push("}");
      lines.push("");
      lines.push("void setup() {");
      lines.push("  u8g2.begin();");
      lines.push(`  ${fn}();`);
      lines.push("}");
      lines.push("");
      lines.push("void loop() {}");
    }
    return lines.join("\n");
  }

  function slintNode(node) {
    const x = Math.round(Number(node.x) || 0);
    const y = Math.round(Number(node.y) || 0);
    const w = Math.max(1, Math.round(Number(node.w) || 1));
    const h = Math.max(1, Math.round(Number(node.h) || 1));
    const bg = cssColor(node.bg, "#1e293b");
    const fg = cssColor(node.color, "#f8fafc");
    const text = escapeC(nodeText(node));
    if (node.type === "button") {
      return `    Button { x: ${x}px; y: ${y}px; width: ${w}px; height: ${h}px; text: ${text}; }`;
    }
    if (node.type === "checkbox") {
      return `    CheckBox { x: ${x}px; y: ${y}px; width: ${w}px; height: ${h}px; text: ${text}; checked: ${node.checked ? "true" : "false"}; }`;
    }
    if (["slider", "bar", "arc"].includes(node.type)) {
      return `    ProgressIndicator { x: ${x}px; y: ${y}px; width: ${w}px; height: ${h}px; progress: ${(Number(node.value ?? 0) || 0) / Math.max(1, Number(node.max ?? 100) || 100)}; }`;
    }
    if (node.type === "textarea") {
      return `    LineEdit { x: ${x}px; y: ${y}px; width: ${w}px; height: ${h}px; placeholder-text: ${escapeC(node.placeholder || "")}; text: ${escapeC(node.text || "")}; }`;
    }
    return [
      `    Rectangle { x: ${x}px; y: ${y}px; width: ${w}px; height: ${h}px; background: ${bg}; border-radius: ${Math.max(0, Number(node.radius) || 0)}px;`,
      `      Text { x: 6px; y: ${(Math.max(0, h / 2 - 8)).toFixed(0)}px; text: ${text}; color: ${fg}; }`,
      "    }",
    ].join("\n");
  }

  function buildSlint(state) {
    const screen = (state.screens || [])[0] || { name: "screen_main", w: 320, h: 240, bg: "#111827", nodes: [] };
    const lines = [
      "// Generated Slint starter UI from Pin Configurator LVGL Studio layout.",
      "import { Button, CheckBox, LineEdit, ProgressIndicator } from \"std-widgets.slint\";",
      "",
      "export component PinConfiguratorUi inherits Window {",
      `    width: ${Math.max(1, Number(screen.w) || 320)}px;`,
      `    height: ${Math.max(1, Number(screen.h) || 240)}px;`,
      `    background: ${cssColor(screen.bg, "#111827")};`,
      "",
    ];
    (screen.nodes || []).forEach(node => lines.push(slintNode(node)));
    lines.push("}");
    return lines.join("\n");
  }

  function buildSlintMainCpp() {
    return [
      "// Generated Slint C++ entry point.",
      "#include \"pin_configurator_ui.h\"",
      "",
      "int main(int argc, char **argv) {",
      "    auto app = PinConfiguratorUi::create();",
      "    return app->run();",
      "}",
    ].join("\n");
  }

  function buildSlintCmake() {
    return [
      "cmake_minimum_required(VERSION 3.21)",
      "project(pin_configurator_slint_ui LANGUAGES CXX)",
      "find_package(Slint REQUIRED)",
      "add_executable(pin_configurator_slint main.cpp)",
      "slint_target_sources(pin_configurator_slint ui.slint)",
      "target_link_libraries(pin_configurator_slint PRIVATE Slint::Slint)",
    ].join("\n");
  }

  function qmlNode(node) {
    const x = Math.round(Number(node.x) || 0);
    const y = Math.round(Number(node.y) || 0);
    const w = Math.max(1, Math.round(Number(node.w) || 1));
    const h = Math.max(1, Math.round(Number(node.h) || 1));
    const text = escapeC(nodeText(node));
    const bg = escapeC(cssColor(node.bg, "#1e293b"));
    const fg = escapeC(cssColor(node.color, "#f8fafc"));
    if (node.type === "button") return `    Button { x: ${x}; y: ${y}; width: ${w}; height: ${h}; text: ${text} }`;
    if (node.type === "switch") return `    Switch { x: ${x}; y: ${y}; width: ${w}; height: ${h}; checked: ${node.checked ? "true" : "false"}; text: ${text} }`;
    if (["slider", "bar", "arc"].includes(node.type)) return `    ProgressBar { x: ${x}; y: ${y}; width: ${w}; height: ${h}; value: ${Number(node.value ?? 0) || 0}; from: ${Number(node.min ?? 0) || 0}; to: ${Number(node.max ?? 100) || 100} }`;
    return `    Rectangle { x: ${x}; y: ${y}; width: ${w}; height: ${h}; color: ${bg}; radius: ${Math.max(0, Number(node.radius) || 0)}; Text { anchors.centerIn: parent; text: ${text}; color: ${fg} } }`;
  }

  function buildQtQml(state) {
    const screen = (state.screens || [])[0] || { w: 320, h: 240, bg: "#111827", nodes: [] };
    const lines = [
      "// Generated Qt Quick / Qt for MCUs starter view.",
      "import QtQuick 2.15",
      "import QtQuick.Controls 2.15",
      "",
      "Rectangle {",
      `    width: ${Math.max(1, Number(screen.w) || 320)}`,
      `    height: ${Math.max(1, Number(screen.h) || 240)}`,
      `    color: ${escapeC(cssColor(screen.bg, "#111827"))}`,
    ];
    (screen.nodes || []).forEach(node => lines.push(qmlNode(node)));
    lines.push("}");
    return lines.join("\n");
  }

  function buildEmwin(state) {
    const screen = (state.screens || [])[0] || { name: "screen_main", bg: "#000000", nodes: [] };
    const fn = `ui_draw_${cSymbol(screen.name || "screen_main", "screen")}`;
    const lines = [
      "// Generated SEGGER emWin starter draw module.",
      "#include \"GUI.h\"",
      "",
      `void ${fn}(void) {`,
      `    GUI_SetBkColor(${rgb888(screen.bg || "#000000")});`,
      "    GUI_Clear();",
    ];
    (screen.nodes || []).forEach(node => drawShape(node, "emwin").forEach(line => lines.push(line)));
    lines.push("}");
    return lines.join("\n");
  }

  function buildTouchGfxView(state) {
    const screen = (state.screens || [])[0] || { name: "Main" };
    const className = `${cSymbol(screen.name || "Main", "Main")}View`;
    return {
      [`frameworks/touchgfx/${className}.hpp`]: [
        "// Generated TouchGFX View skeleton from Pin Configurator.",
        "#pragma once",
        "#include <gui_generated/screen_main_screen/ScreenMainViewBase.hpp>",
        "",
        `class ${className} : public ScreenMainViewBase {`,
        "public:",
        `    ${className}();`,
        "    void setupScreen() override;",
        "    void tearDownScreen() override;",
        "};",
      ].join("\n"),
      [`frameworks/touchgfx/${className}.cpp`]: [
        `#include \"${className}.hpp\"`,
        "",
        `${className}::${className}() {}`,
        "",
        `void ${className}::setupScreen() {`,
        "    ScreenMainViewBase::setupScreen();",
        "    // TODO: map generated widgets to Designer-generated TouchGFX controls.",
        "}",
        "",
        `void ${className}::tearDownScreen() {`,
        "    ScreenMainViewBase::tearDownScreen();",
        "}",
      ].join("\n"),
    };
  }

  function buildEmbeddedWizardModel(state) {
    return JSON.stringify({
      kind: "embedded-wizard-model",
      version: 1,
      source: "pin-configurator-lvgl-studio",
      note: "Starter exchange model. Import/recreate controls in Embedded Wizard Studio and bind the listed properties.",
      screens: (state.screens || []).map(screen => ({
        name: screen.name,
        width: screen.w,
        height: screen.h,
        background: screen.bg,
        widgets: (screen.nodes || []).map(node => ({
          type: node.type,
          name: node.name,
          text: nodeText(node),
          x: node.x,
          y: node.y,
          width: node.w,
          height: node.h,
          background: node.bg,
          foreground: node.color,
          binding: node.bind || "",
        })),
      })),
    }, null, 2);
  }

  function buildFrameworkReadme(state) {
    const selected = state.projectSettings?.exportTarget || "zephyr";
    const rows = FRAMEWORK_TARGETS.map(target => `| ${target.value} | ${target.tier} | ${target.label} |`).join("\n");
    return [
      "# Embedded GUI Framework Exports",
      "",
      `Generated by Pin Configurator LVGL Studio export module ${EXPORT_VERSION}.`,
      "",
      `Selected editor profile: \`${selected}\`.`,
      "",
      "The LVGL C export remains the canonical lossless backend. The additional targets are practical starter outputs for common embedded GUI stacks and should be treated as hardware-integration templates unless marked native.",
      "",
      "| Target | Tier | Output |",
      "| --- | --- | --- |",
      rows,
      "",
      "## Tier meaning",
      "",
      "- `native`: project/source layout is intended to be used directly after display/input driver wiring.",
      "- `starter`: generated draw code covers geometry, colors, labels, common controls, and static values; hardware driver setup remains a TODO.",
      "- `skeleton`: generated adapter/import files document how to recreate the view in proprietary designer tools.",
    ].join("\n");
  }

  function buildArduinoLvglSketch(state) {
    const projectName = cSymbol(state.projectSettings?.name || "pin_configurator_ui", "pin_configurator_ui");
    return [
      "// Generated Arduino LVGL sketch wrapper.",
      "#include <Arduino.h>",
      "#include <lvgl.h>",
      "#include \"ui_layout.h\"",
      "",
      "void setup() {",
      "  Serial.begin(115200);",
      "  lv_init();",
      "  // TODO: initialize display driver, draw buffers, input device, and tick source.",
      "  // TODO: call lv_display_set_resolution(...) for your panel.",
      "  ui_layout_init();",
      "}",
      "",
      "void loop() {",
      "  lv_timer_handler();",
      "  delay(5);",
      "}",
      "",
      `// Project: ${projectName}`,
    ].join("\n");
  }

  function buildPlatformioLvgl(state) {
    const lvglVersion = String(state.projectSettings?.lvglVersion || "9");
    const lvglDependency = lvglVersion.startsWith("8") ? "lvgl/lvgl@^8.4.0" : "lvgl/lvgl@^9.0.0";
    return [
      "[platformio]",
      "default_envs = esp32dev_lvgl",
      "",
      "[env:esp32dev_lvgl]",
      "platform = espressif32",
      "board = esp32dev",
      "framework = arduino",
      "monitor_speed = 115200",
      "lib_deps =",
      `  ${lvglDependency}`,
      "",
      "; Replace board/platform with your real target before pio run.",
    ].join("\n");
  }

  function buildFrameworkExports(inputState, artifacts = {}) {
    const state = normalizedState(inputState);
    const files = {};
    const header = artifacts.header || window.LvglBuild?.buildHeader?.(state) || "";
    const code = artifacts.code || window.LvglBuild?.buildCode?.(state) || "";
    const hooksHeader = artifacts.hooksHeader || window.LvglBuild?.buildHooksHeader?.(state) || "";
    const hooks = artifacts.hooks || window.LvglBuild?.buildHooksSource?.(state) || "";

    files["frameworks/README_GUI_EXPORTS.md"] = buildFrameworkReadme(state);
    files["frameworks/common/ui_model.gui.json"] = JSON.stringify({
      kind: "pin-configurator-gui-model",
      version: 1,
      screens: state.screens || [],
      assets: state.assets || [],
      variables: state.variables || [],
      animations: state.animations || [],
      projectSettings: state.projectSettings || {},
    }, null, 2);

    files["frameworks/arduino-lvgl/arduino_lvgl/arduino_lvgl.ino"] = buildArduinoLvglSketch(state);
    files["frameworks/arduino-lvgl/arduino_lvgl/ui_layout.h"] = header;
    files["frameworks/arduino-lvgl/arduino_lvgl/ui_layout.c"] = code;
    files["frameworks/arduino-lvgl/arduino_lvgl/ui_layout_hooks.h"] = hooksHeader;
    files["frameworks/arduino-lvgl/arduino_lvgl/ui_layout_hooks.c"] = hooks;

    files["frameworks/platformio-lvgl/platformio.ini"] = buildPlatformioLvgl(state);
    files["frameworks/platformio-lvgl/src/main.cpp"] = buildArduinoLvglSketch(state).replace("// Generated Arduino LVGL sketch wrapper.", "// Generated PlatformIO Arduino LVGL entry point.");
    files["frameworks/platformio-lvgl/include/ui_layout.h"] = header;
    files["frameworks/platformio-lvgl/src/ui_layout.c"] = code;
    files["frameworks/platformio-lvgl/include/ui_layout_hooks.h"] = hooksHeader;
    files["frameworks/platformio-lvgl/src/ui_layout_hooks.c"] = hooks;

    files["frameworks/arduino-gfx/arduino_gfx_ui/arduino_gfx_ui.ino"] = buildDrawSketch(state, "arduino-gfx");
    files["frameworks/tft-espi/tft_espi_ui/tft_espi_ui.ino"] = buildDrawSketch(state, "tft-espi");
    files["frameworks/u8g2/u8g2_ui/u8g2_ui.ino"] = buildDrawSketch(state, "u8g2");

    files["frameworks/slint/ui.slint"] = buildSlint(state);
    files["frameworks/slint/main.cpp"] = buildSlintMainCpp();
    files["frameworks/slint/CMakeLists.txt"] = buildSlintCmake();

    files["frameworks/qt-for-mcus/Main.qml"] = buildQtQml(state);
    files["frameworks/qt-for-mcus/README_QT_FOR_MCUS.md"] = "# Qt for MCUs export\n\nStarter QML generated from the LVGL editor model. Check the Controls subset available in your Qt for MCUs version and replace unsupported controls with Ultralite-compatible items.\n";

    Object.assign(files, buildTouchGfxView(state));
    files["frameworks/touchgfx/README_TOUCHGFX.md"] = "# TouchGFX export\n\nStarter View skeleton generated from the LVGL editor model. Create the screen in TouchGFX Designer, then use the generated View files as a mapping checklist for widget names, actions, and state bindings.\n";

    files["frameworks/emwin/ui_layout_emwin.c"] = buildEmwin(state);
    files["frameworks/embedded-wizard/ui_model.embedded_wizard.json"] = buildEmbeddedWizardModel(state);
    files["frameworks/embedded-wizard/README_EMBEDDED_WIZARD.md"] = "# Embedded Wizard export\n\nStarter exchange model generated from the LVGL editor model. Recreate widgets in Embedded Wizard Studio and bind to the exported state fields.\n";

    return files;
  }

  function installTargetOptions() {
    if (typeof document === "undefined") return false;
    const select = document.getElementById("lvglStudioExportTarget");
    if (!select) return false;
    const existing = new Set(Array.from(select.options).map(option => option.value));
    FRAMEWORK_TARGETS.forEach(target => {
      if (existing.has(target.value)) return;
      const option = document.createElement("option");
      option.value = target.value;
      option.textContent = target.label;
      select.appendChild(option);
    });
    return true;
  }

  function patchBuildArtifacts() {
    const build = window.LvglBuild;
    if (!build || build.__frameworkExportPatched) return false;
    const baseBuildArtifacts = build.buildArtifacts?.bind(build);
    build.buildArtifacts = function(state) {
      const artifacts = baseBuildArtifacts ? baseBuildArtifacts(state) : {};
      const frameworkExports = buildFrameworkExports(state, artifacts);
      return {
        ...artifacts,
        frameworkExports,
        guiFrameworkReadme: frameworkExports["frameworks/README_GUI_EXPORTS.md"],
      };
    };
    build.__frameworkExportPatched = true;
    return true;
  }

  function install() {
    patchBuildArtifacts();
    installTargetOptions();
    if (typeof MutationObserver !== "undefined" && typeof document !== "undefined" && document.body && !window.__lvglFrameworkExportObserver) {
      window.__lvglFrameworkExportObserver = new MutationObserver(() => installTargetOptions());
      window.__lvglFrameworkExportObserver.observe(document.body, { childList: true, subtree: true });
    }
  }

  window.LvglFrameworkExport = {
    EXPORT_VERSION,
    FRAMEWORK_TARGETS,
    buildFrameworkExports,
    buildFrameworkReadme,
    installTargetOptions,
    install,
  };

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", install);
    } else {
      install();
    }
  } else {
    patchBuildArtifacts();
  }
})();
