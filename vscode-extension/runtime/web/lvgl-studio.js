(() => {
  const STUDIO_VERSION = "eez-inspired-2026-08-gui-frameworks";
  const BASE_FIELDS = [
    { key: "name", label: "Name", type: "text", full: true },
    { key: "text", label: "Text / Caption", type: "text", full: true },
    { key: "x", label: "X", type: "number", min: 0, step: 1 },
    { key: "y", label: "Y", type: "number", min: 0, step: 1 },
    { key: "w", label: "Width", type: "number", min: 0, step: 1 },
    { key: "h", label: "Height", type: "number", min: 0, step: 1 },
    { key: "bg", label: "Background", type: "color" },
    { key: "color", label: "Text Color", type: "color" },
    { key: "radius", label: "Radius", type: "number", min: 0, step: 1, full: true },
    {
      key: "action",
      label: "Action",
      type: "select",
      full: true,
      options: [
        { value: "none", label: "No action" },
        { value: "goto", label: "Go to screen" },
        { value: "emit", label: "Emit user hook" },
      ],
    },
    {
      key: "targetScreenId",
      label: "Target Screen",
      type: "select",
      full: true,
      disabledWhen(context) {
        return context.node?.action !== "goto";
      },
      options(context) {
        return [
          { value: "", label: "Select target screen" },
          ...(context.state?.screens || [])
            .filter(screen => screen.id !== (context.parentScreen?.id || context.node?.id))
            .map(screen => ({ value: screen.id, label: screen.name })),
        ];
      },
    },
    {
      key: "transition",
      label: "Transition",
      type: "select",
      disabledWhen(context) {
        return context.node?.action !== "goto";
      },
      options() {
        return Object.entries(window.LVGL_SCREEN_TRANSITIONS || {}).map(([key, value]) => ({
          value: key,
          label: value.label,
        }));
      },
    },
    {
      key: "transitionDuration",
      label: "Duration (ms)",
      type: "number",
      min: 0,
      step: 10,
      disabledWhen(context) {
        return context.node?.action !== "goto";
      },
    },
  ];
  const RANGE_FIELDS = [
    { key: "min", label: "Minimum", type: "number", step: 1 },
    { key: "max", label: "Maximum", type: "number", step: 1 },
    { key: "value", label: "Value", type: "number", min: 0, step: 1 },
  ];
  const OPTIONS_FIELD = {
    key: "options",
    label: "Options",
    type: "textarea",
    full: true,
    placeholder: "Option A\nOption B\nOption C",
  };
  const CHECKED_FIELD = { key: "checked", label: "Enabled / Checked", type: "checkbox", full: true };
  const DATA_BIND_FIELD = { key: "bind", label: "Data Binding", type: "text", full: true, placeholder: "state.temperature" };
  const IMAGE_ASSET_FIELD = {
    key: "assetRef",
    label: "Image Asset",
    type: "select",
    full: true,
    options(context) {
      return [
        { value: "", label: "No asset selected" },
        ...studioAssets(context.state).filter(asset => asset.type === "image").map(asset => ({ value: asset.id, label: asset.name || asset.id })),
      ];
    },
  };
  const FONT_FIELD = {
    key: "fontRef",
    label: "Font Asset",
    type: "select",
    full: true,
    options(context) {
      return [
        { value: "", label: "Default LVGL font" },
        ...studioAssets(context.state).filter(asset => asset.type === "font").map(asset => ({ value: asset.id, label: asset.name || asset.id })),
      ];
    },
  };

  function html(value) {
    return window.escapeHtml ? window.escapeHtml(value) : String(value ?? "").replace(/[&<>'"]/g, ch => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
    })[ch]);
  }

  function cSymbol(name, fallback = "symbol") {
    const raw = String(name || fallback)
      .trim()
      .replace(/[^A-Za-z0-9_]+/g, "_")
      .replace(/^_+/, "");
    const normalized = raw || fallback;
    return /^[A-Za-z_]/.test(normalized) ? normalized : `_${normalized}`;
  }

  function optionLines(node) {
    return String(node?.options || "Option A\nOption B\nOption C")
      .split(/\r?\n/)
      .map(entry => entry.trim())
      .filter(Boolean);
  }

  function fieldSet(extra = []) {
    return [...BASE_FIELDS, ...extra];
  }

  function installAdvancedWidgetRegistry() {
    const registry = window.LvglRegistry;
    if (!registry?.definitions || registry.__studioAdvancedInstalled) return;
    const defs = registry.definitions;

    defs.chart = {
      type: "chart",
      label: "Chart",
      category: "Data",
      allowsAction: true,
      minWidth: 160,
      minHeight: 100,
      defaults: {
        w: 260,
        h: 150,
        text: "Chart",
        min: 0,
        max: 100,
        value: 42,
        bg: "#111827",
        color: "#bae6fd",
        radius: 12,
        bind: "state.chart_values",
      },
      codegenCtor: "lv_chart_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Chart"} · ${node?.bind || "static"}`;
      },
      propertyFields() {
        return fieldSet([...RANGE_FIELDS, DATA_BIND_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const min = Number(node.min ?? 0) || 0;
        const max = Number(node.max ?? 100) || 100;
        lines.push(`    lv_chart_set_type(${variableName}, LV_CHART_TYPE_LINE);`);
        lines.push(`    lv_chart_set_range(${variableName}, LV_CHART_AXIS_PRIMARY_Y, ${min}, ${max});`);
        lines.push(`    // TODO: feed ${JSON.stringify(node.bind || "state.chart_values")} into lv_chart series data.`);
      },
    };

    defs.roller = {
      type: "roller",
      label: "Roller",
      category: "Controls",
      allowsAction: true,
      minWidth: 120,
      minHeight: 72,
      defaults: {
        w: 170,
        h: 104,
        text: "Roller",
        options: "Low\nMedium\nHigh",
        value: 1,
        bg: "#312e81",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_roller_create(screen)",
      displayLabel(node) {
        const options = optionLines(node);
        return `${node?.text || "Roller"}: ${options[Number(node?.value ?? 0)] || options[0] || "Option"}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return fieldSet([OPTIONS_FIELD, { key: "value", label: "Selected Index", type: "number", min: 0, step: 1 }]);
      },
      codegenSetup(lines, variableName, node) {
        const options = optionLines(node);
        const selected = Math.max(0, Math.min(options.length - 1, Number(node.value ?? 0) || 0));
        lines.push(`    lv_roller_set_options(${variableName}, ${JSON.stringify(options.join("\n"))}, LV_ROLLER_MODE_NORMAL);`);
        lines.push(`    lv_roller_set_selected(${variableName}, ${selected}, LV_ANIM_OFF);`);
      },
    };

    defs.led = {
      type: "led",
      label: "LED",
      category: "Indicators",
      allowsAction: true,
      minWidth: 32,
      minHeight: 32,
      defaults: {
        w: 48,
        h: 48,
        text: "LED",
        checked: true,
        bg: "#22c55e",
        color: "#f8fafc",
        radius: 24,
        bind: "state.online",
      },
      codegenCtor: "lv_led_create(screen)",
      displayLabel(node) {
        return `${node?.text || "LED"}: ${node?.checked ? "on" : "off"}`;
      },
      propertyFields() {
        return fieldSet([CHECKED_FIELD, DATA_BIND_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        lines.push(`    lv_led_set_color(${variableName}, lv_color_hex(0x${String(node.bg || "#22c55e").replace("#", "")}));`);
        lines.push(`    ${node.checked ? "lv_led_on" : "lv_led_off"}(${variableName});`);
      },
    };

    defs.keyboard = {
      type: "keyboard",
      label: "Keyboard",
      category: "Input",
      allowsAction: true,
      minWidth: 220,
      minHeight: 120,
      defaults: {
        w: 320,
        h: 150,
        text: "Keyboard",
        bg: "#0f172a",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_keyboard_create(screen)",
      displayLabel(node) {
        return node?.text || "Keyboard";
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return fieldSet([]);
      },
      codegenSetup(lines, variableName) {
        lines.push(`    lv_keyboard_set_mode(${variableName}, LV_KEYBOARD_MODE_TEXT_LOWER);`);
        lines.push(`    // TODO: attach this keyboard to a textarea with lv_keyboard_set_textarea().`);
      },
    };

    defs.list = {
      type: "list",
      label: "List",
      category: "Layout",
      allowsAction: true,
      minWidth: 160,
      minHeight: 120,
      defaults: {
        w: 220,
        h: 180,
        text: "Menu",
        options: "Home\nSettings\nDiagnostics",
        bg: "#1e293b",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_list_create(screen)",
      displayLabel(node) {
        return `${node?.text || "List"} (${optionLines(node).length})`;
      },
      propertyFields() {
        return fieldSet([OPTIONS_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        optionLines(node).forEach((option, index) => {
          lines.push(`    lv_list_add_button(${variableName}, NULL, ${JSON.stringify(option)}); // item ${index + 1}`);
        });
      },
    };

    defs.imagebutton = {
      type: "imagebutton",
      label: "Image Button",
      category: "Media",
      allowsAction: true,
      minWidth: 80,
      minHeight: 56,
      defaults: {
        w: 140,
        h: 92,
        text: "Image Button",
        assetRef: "asset_logo",
        bg: "#334155",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_btn_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Image Button"} · ${node?.assetRef || "no asset"}`;
      },
      eventType() {
        return "LV_EVENT_CLICKED";
      },
      propertyFields() {
        return fieldSet([IMAGE_ASSET_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const asset = studioAssetById(window.lvglEnsureState?.(), node.assetRef);
        lines.push(`    // Image button asset: ${JSON.stringify(asset?.symbol || node.assetRef || "none")}`);
        lines.push(`    lv_obj_t * ${variableName}_label = lv_label_create(${variableName});`);
        lines.push(`    lv_label_set_text(${variableName}_label, ${JSON.stringify(node.text || "Image Button")});`);
        lines.push(`    lv_obj_center(${variableName}_label);`);
      },
    };

    const originalImageFields = defs.image?.propertyFields;
    const originalImageSetup = defs.image?.codegenSetup;
    if (defs.image) {
      defs.image.propertyFields = function(context) {
        if (typeof originalImageFields === "function") {
          return [...originalImageFields(context), IMAGE_ASSET_FIELD];
        }
        return fieldSet([IMAGE_ASSET_FIELD]);
      };
      defs.image.codegenSetup = function(lines, variableName, node) {
        const asset = studioAssetById(window.lvglEnsureState?.(), node.assetRef);
        if (asset?.symbol) {
          lines.push(`    // LV_IMG_DECLARE(${cSymbol(asset.symbol, "img_asset")});`);
          lines.push(`    // TODO: use lv_img_create/lv_image_create and set source to &${cSymbol(asset.symbol, "img_asset")}.`);
        }
        if (typeof originalImageSetup === "function") {
          originalImageSetup(lines, variableName, node);
        }
      };
    }

    registry.__studioAdvancedInstalled = true;
  }

  function studioAssets(state) {
    const ensured = ensureStudioState(state || window.lvglEnsureState?.());
    return ensured?.assets || [];
  }

  function studioAssetById(state, assetId) {
    return studioAssets(state).find(asset => asset.id === assetId) || null;
  }

  function allocateId(prefix, entries) {
    const ids = new Set((entries || []).map(entry => entry.id));
    let index = 1;
    while (ids.has(`${prefix}_${index}`)) index += 1;
    return `${prefix}_${index}`;
  }

  function ensureStudioState(state) {
    if (!state) return state;
    state.projectSettings = state.projectSettings && typeof state.projectSettings === "object" ? state.projectSettings : {};
    state.projectSettings.name = state.projectSettings.name || "pin_configurator_ui";
    state.projectSettings.lvglVersion = state.projectSettings.lvglVersion || "9";
    state.projectSettings.exportTarget = state.projectSettings.exportTarget || "zephyr";
    state.projectSettings.themeMode = state.projectSettings.themeMode || "dark";
    state.assets = Array.isArray(state.assets) ? state.assets : [];
    state.variables = Array.isArray(state.variables) ? state.variables : [];
    state.animations = Array.isArray(state.animations) ? state.animations : [];
    state.flows = Array.isArray(state.flows) ? state.flows : [];
    if (!state.assets.length) {
      state.assets.push({
        id: "asset_logo",
        type: "image",
        name: "Logo Placeholder",
        source: "assets/logo_placeholder.c",
        symbol: "img_logo_placeholder",
        width: 96,
        height: 48,
        notes: "Replace with a generated LVGL image C asset.",
      });
      state.assets.push({
        id: "font_default",
        type: "font",
        name: "Default LVGL Font",
        source: "LV_FONT_DEFAULT",
        symbol: "LV_FONT_DEFAULT",
        size: 14,
        notes: "Runtime default font symbol.",
      });
    }
    if (!state.variables.length) {
      state.variables.push({ id: "var_status", name: "status_text", type: "string", initial: "Ready" });
      state.variables.push({ id: "var_value", name: "sensor_value", type: "int32", initial: "0" });
    }
    state.screens = (state.screens || []).map(screen => ({
      ...screen,
      studioRole: screen.studioRole || (screen.id === state.startupScreenId ? "startup" : "screen"),
      nodes: (screen.nodes || []).map(node => ({
        ...node,
        bind: node.bind || "",
        assetRef: node.assetRef || "",
        fontRef: node.fontRef || "",
      })),
    }));
    return state;
  }

  function mutateStudio(mutator, message = "Studio change") {
    const state = ensureStudioState(window.lvglEnsureState?.());
    if (!state) return;
    mutator(state);
    window.lvglSyncGeneratedOutputs?.(true);
    window.LvglUi?.render?.();
    renderStudioPanels();
    window.LvglUi?.addLog?.(message);
    window.LvglUi?.renderSimLog?.();
  }

  function currentSelectedNode() {
    const node = window.lvglSelectedNode?.();
    if (!node || node.type === "screen") return null;
    return node;
  }

  function addPaletteButtons() {
    const palette = document.getElementById("lvglPalette");
    if (!palette || palette.querySelector("[data-lvgl-studio-section]")) return;
    const wrapper = document.createElement("div");
    wrapper.className = "lvgl-layout-palette-section";
    wrapper.dataset.lvglStudioSection = "advanced";
    wrapper.textContent = "EEZ-style advanced";
    palette.appendChild(wrapper);
    [
      ["chart", "▧ Chart"],
      ["roller", "≋ Roller"],
      ["list", "☰ List"],
      ["led", "● LED"],
      ["keyboard", "⌨ Keyboard"],
      ["imagebutton", "▣ Image Btn"],
    ].forEach(([type, label]) => {
      const button = document.createElement("button");
      button.className = "lvgl-layout-palette-btn";
      button.type = "button";
      button.dataset.lvglStudioAdd = type;
      button.textContent = label;
      palette.appendChild(button);
    });
  }

  function injectStudioPanels() {
    const sidebar = document.querySelector('.tab-content[data-app-content="lvgl-layout"] .lvgl-layout-sidebar');
    if (sidebar && !document.getElementById("lvglStudioPanel")) {
      const panel = document.createElement("section");
      panel.id = "lvglStudioPanel";
      panel.className = "lvgl-studio-panel";
      panel.innerHTML = `
        <h3>Studio Tools</h3>
        <div class="lvgl-studio-command">
          <input id="lvglStudioCommandSearch" type="search" placeholder="Search commands, assets, screens..." aria-label="Search LVGL studio commands">
          <button class="btn" type="button" id="lvglStudioBtnRunCommand">Run</button>
        </div>
        <div class="lvgl-studio-toolbar" role="group" aria-label="Studio templates and project tools">
          <button class="btn" type="button" data-lvgl-template="dashboard">Dashboard</button>
          <button class="btn" type="button" data-lvgl-template="settings">Settings</button>
          <button class="btn" type="button" data-lvgl-template="form">Form</button>
          <button class="btn" type="button" id="lvglStudioBtnAddAsset">Asset</button>
          <button class="btn" type="button" id="lvglStudioBtnAddVariable">Variable</button>
          <button class="btn" type="button" id="lvglStudioBtnAddAnimation">Animation</button>
        </div>
        <div class="lvgl-studio-profile">
          <label for="lvglStudioExportTarget">Export target</label>
          <select id="lvglStudioExportTarget">
            <option value="zephyr">Zephyr LVGL app</option>
            <option value="arduino-lvgl">Arduino LVGL sketch</option>
            <option value="platformio-lvgl">PlatformIO LVGL project</option>
            <option value="arduino-gfx">Arduino_GFX draw sketch</option>
            <option value="tft-espi">TFT_eSPI draw sketch</option>
            <option value="u8g2">U8g2 monochrome sketch</option>
            <option value="slint">Slint .slint + C++</option>
            <option value="qt-for-mcus">Qt for MCUs QML skeleton</option>
            <option value="touchgfx">TouchGFX View skeleton</option>
            <option value="emwin">SEGGER emWin C draw module</option>
            <option value="embedded-wizard">Embedded Wizard model export</option>
            <option value="portable-c">Portable C module</option>
          </select>
          <label for="lvglStudioLvglVersion">LVGL API</label>
          <select id="lvglStudioLvglVersion">
            <option value="9">LVGL 9.x</option>
            <option value="8">LVGL 8.x compatibility notes</option>
          </select>
        </div>
        <div class="lvgl-studio-library" id="lvglStudioAssetLibrary"></div>
        <div class="lvgl-studio-library" id="lvglStudioVariableLibrary"></div>
        <div class="lvgl-studio-library" id="lvglStudioAnimationLibrary"></div>
      `;
      sidebar.appendChild(panel);
    }

    const inspector = document.querySelector('.tab-content[data-app-content="lvgl-layout"] .lvgl-layout-panel');
    if (inspector && !document.getElementById("lvglStudioInspector")) {
      const panel = document.createElement("section");
      panel.id = "lvglStudioInspector";
      panel.className = "lvgl-studio-inspector";
      panel.innerHTML = `
        <h3>Studio Inspector</h3>
        <div class="lvgl-studio-tabs" role="tablist" aria-label="Studio inspector sections">
          <button class="active" type="button" data-lvgl-studio-tab="state">State</button>
          <button type="button" data-lvgl-studio-tab="assets">Assets</button>
          <button type="button" data-lvgl-studio-tab="animations">Anim</button>
          <button type="button" data-lvgl-studio-tab="export">Export</button>
        </div>
        <div id="lvglStudioInspectorBody" class="lvgl-studio-inspector-body"></div>
      `;
      inspector.appendChild(panel);
    }
  }

  function renderAssetLibrary(state) {
    const el = document.getElementById("lvglStudioAssetLibrary");
    if (!el) return;
    const assets = studioAssets(state);
    el.innerHTML = `
      <div class="lvgl-studio-library-title">Assets <span>${assets.length}</span></div>
      ${assets.map(asset => `
        <button class="lvgl-studio-item" type="button" data-lvgl-asset-id="${html(asset.id)}">
          <span>${html(asset.name || asset.id)}</span>
          <small>${html(asset.type)} · ${html(asset.symbol || asset.source || "unbound")}</small>
        </button>
      `).join("")}
    `;
  }

  function renderVariableLibrary(state) {
    const el = document.getElementById("lvglStudioVariableLibrary");
    if (!el) return;
    const variables = state.variables || [];
    el.innerHTML = `
      <div class="lvgl-studio-library-title">State Variables <span>${variables.length}</span></div>
      ${variables.map(variable => `
        <button class="lvgl-studio-item" type="button" data-lvgl-variable-id="${html(variable.id)}">
          <span>${html(variable.name || variable.id)}</span>
          <small>${html(variable.type || "string")} = ${html(variable.initial ?? "")}</small>
        </button>
      `).join("")}
    `;
  }

  function renderAnimationLibrary(state) {
    const el = document.getElementById("lvglStudioAnimationLibrary");
    if (!el) return;
    const animations = state.animations || [];
    el.innerHTML = `
      <div class="lvgl-studio-library-title">Animations <span>${animations.length}</span></div>
      ${animations.map(animation => `
        <button class="lvgl-studio-item" type="button" data-lvgl-animation-id="${html(animation.id)}">
          <span>${html(animation.name || animation.id)}</span>
          <small>${html(animation.trigger || "manual")} · ${html(animation.property || "x")} ${html(animation.from)}→${html(animation.to)} · ${html(animation.duration || 250)}ms</small>
        </button>
      `).join("") || `<div class="lvgl-layout-empty compact">Select a widget and press Animation to create one.</div>`}
    `;
  }

  function renderInspectorBody(state) {
    const body = document.getElementById("lvglStudioInspectorBody");
    if (!body) return;
    const activeTab = document.querySelector("#lvglStudioInspector [data-lvgl-studio-tab].active")?.dataset.lvglStudioTab || "state";
    const node = currentSelectedNode();
    const project = state.projectSettings || {};
    if (activeTab === "assets") {
      body.innerHTML = `
        <div class="lvgl-studio-card">
          <b>Asset binding</b>
          <p>Bind image/image-button widgets to named LVGL asset symbols and keep a manifest beside generated C.</p>
          ${node ? `<label>Selected widget asset</label><select id="lvglStudioSelectedAsset"><option value="">No asset</option>${studioAssets(state).filter(asset => asset.type === "image").map(asset => `<option value="${html(asset.id)}" ${node.assetRef === asset.id ? "selected" : ""}>${html(asset.name || asset.id)}</option>`).join("")}</select>` : `<small>Select a widget to bind an asset.</small>`}
        </div>
      `;
      return;
    }
    if (activeTab === "animations") {
      const nodeAnimations = node ? (state.animations || []).filter(animation => animation.nodeId === node.id) : [];
      body.innerHTML = `
        <div class="lvgl-studio-card">
          <b>Animation timeline</b>
          <p>Screen-load, click, and manual animations are exported as deterministic LVGL animation helper plans.</p>
          ${node ? `<button class="btn" type="button" id="lvglStudioInspectorAddAnimation">Add animation to ${html(node.name)}</button>` : `<small>Select a widget to edit its animation tracks.</small>`}
          <div class="lvgl-studio-timeline">
            ${nodeAnimations.map(animation => `<div class="lvgl-studio-timeline-row"><span>${html(animation.property)}</span><div style="width:${Math.min(100, Math.max(8, Number(animation.duration || 250) / 10))}%"></div><small>${html(animation.duration || 250)}ms</small></div>`).join("") || `<small>No animation tracks for the selected widget.</small>`}
          </div>
        </div>
      `;
      return;
    }
    if (activeTab === "export") {
      body.innerHTML = `
        <div class="lvgl-studio-card">
          <b>Export profile</b>
          <p>Generated artifacts now include layout C/H, hooks, validation, style schema, assets, animation plan, flow plan, and project JSON.</p>
          <dl>
            <dt>Target</dt><dd>${html(project.exportTarget || "zephyr")}</dd>
            <dt>LVGL API</dt><dd>${html(project.lvglVersion || "9")}.x</dd>
            <dt>Screens</dt><dd>${(state.screens || []).length}</dd>
            <dt>Widgets</dt><dd>${(state.screens || []).reduce((sum, screen) => sum + (screen.nodes || []).length, 0)}</dd>
          </dl>
        </div>
      `;
      return;
    }
    body.innerHTML = `
      <div class="lvgl-studio-card">
        <b>Project state</b>
        <p>EEZ-style project metadata, variables, reusable assets, timeline tracks, and flows are stored in the layout JSON.</p>
        <dl>
          <dt>Name</dt><dd>${html(project.name)}</dd>
          <dt>Variables</dt><dd>${(state.variables || []).length}</dd>
          <dt>Assets</dt><dd>${(state.assets || []).length}</dd>
          <dt>Animations</dt><dd>${(state.animations || []).length}</dd>
          <dt>Flows</dt><dd>${(state.flows || []).length}</dd>
        </dl>
      </div>
    `;
  }

  function renderStudioPanels() {
    const state = ensureStudioState(window.lvglEnsureState?.());
    if (!state) return;
    renderAssetLibrary(state);
    renderVariableLibrary(state);
    renderAnimationLibrary(state);
    renderInspectorBody(state);
    const target = document.getElementById("lvglStudioExportTarget");
    if (target) target.value = state.projectSettings.exportTarget || "zephyr";
    const version = document.getElementById("lvglStudioLvglVersion");
    if (version) version.value = state.projectSettings.lvglVersion || "9";
  }

  function nodeDefaults(type, name, x, y, w, h, extra = {}) {
    return {
      id: window.lvglAllocateNodeId ? window.lvglAllocateNodeId(type) : `${type}_${Date.now()}`,
      type,
      name,
      text: name.replace(/_/g, " "),
      x,
      y,
      w,
      h,
      bg: "#1e293b",
      color: "#f8fafc",
      radius: 12,
      action: "none",
      targetScreenId: "",
      transition: "move_left",
      transitionDuration: 220,
      styleRefs: [],
      styles: {},
      ...extra,
    };
  }

  function addTemplate(kind) {
    mutateStudio(state => {
      const preset = window.LvglModel?.preset?.("dashboard") || { width: 480, height: 272 };
      const id = window.lvglAllocateNodeId ? window.lvglAllocateNodeId("screen") : `screen_${Date.now()}`;
      const screen = window.LvglModel?.createScreenNode?.("dashboard", id, `${kind}_screen`) || {
        id,
        type: "screen",
        name: `${kind}_screen`,
        text: `${kind} screen`,
        x: 0,
        y: 0,
        w: preset.width,
        h: preset.height,
        bg: "#0f172a",
        color: "#f8fafc",
        radius: 18,
        nodes: [],
      };
      screen.studioRole = kind;
      if (kind === "dashboard") {
        screen.nodes = [
          nodeDefaults("label", "title", 20, 18, 240, 34, { text: "Instrument Dashboard", bg: "#0f172a", radius: 0, fontRef: "font_default" }),
          nodeDefaults("chart", "trend_chart", 20, 62, 280, 150, { bind: "state.chart_values", value: 42 }),
          nodeDefaults("arc", "output_level", 330, 56, 112, 112, { text: "Output", value: 68 }),
          nodeDefaults("led", "link_led", 340, 188, 42, 42, { text: "Link", checked: true, bind: "state.online" }),
          nodeDefaults("button", "settings_button", 20, 224, 138, 36, { text: "Settings", action: "goto" }),
        ];
      } else if (kind === "settings") {
        screen.nodes = [
          nodeDefaults("label", "settings_title", 20, 18, 210, 34, { text: "Settings", bg: "#0f172a", radius: 0 }),
          nodeDefaults("switch", "enable_ble", 28, 70, 160, 44, { text: "BLE", checked: true, bind: "state.ble_enabled" }),
          nodeDefaults("dropdown", "mode_select", 28, 128, 200, 44, { text: "Mode", options: "Auto\nManual\nService", value: 0, bind: "state.mode" }),
          nodeDefaults("roller", "gain_roller", 260, 70, 150, 104, { text: "Gain", options: "Low\nMid\nHigh", value: 1 }),
          nodeDefaults("button", "back_button", 28, 216, 120, 38, { text: "Back", action: "goto", transition: "move_right" }),
        ];
      } else {
        screen.nodes = [
          nodeDefaults("label", "form_title", 24, 20, 220, 34, { text: "User Input", bg: "#0f172a", radius: 0 }),
          nodeDefaults("textarea", "name_input", 24, 68, 240, 62, { placeholder: "Name" }),
          nodeDefaults("textarea", "notes_input", 24, 144, 300, 84, { placeholder: "Notes" }),
          nodeDefaults("keyboard", "text_keyboard", 24, 246, 420, 150, {}),
        ];
        screen.h = 430;
      }
      const startup = state.screens.find(entry => entry.id === state.startupScreenId) || state.screens[0];
      screen.nodes.forEach(node => {
        if (node.action === "goto" && startup) node.targetScreenId = startup.id;
      });
      state.screens.push(screen);
      state.currentScreenId = screen.id;
      state.selectedId = screen.id;
      state.selectedIds = [screen.id];
    }, `Inserted ${kind} screen template`);
  }

  function addAsset() {
    mutateStudio(state => {
      const id = allocateId("asset", state.assets);
      state.assets.push({
        id,
        type: "image",
        name: `Image Asset ${state.assets.length + 1}`,
        source: `assets/${id}.c`,
        symbol: cSymbol(`img_${id}`, "img_asset"),
        width: 64,
        height: 64,
        notes: "Replace source with generated LVGL C image data.",
      });
    }, "Added LVGL image asset");
  }

  function addVariable() {
    mutateStudio(state => {
      const id = allocateId("var", state.variables);
      state.variables.push({
        id,
        name: `value_${state.variables.length + 1}`,
        type: "int32",
        initial: "0",
      });
    }, "Added UI state variable");
  }

  function addAnimationToSelection() {
    const node = currentSelectedNode();
    if (!node) {
      window.toast?.("Select a widget before adding an animation");
      return;
    }
    mutateStudio(state => {
      const id = allocateId("anim", state.animations);
      state.animations.push({
        id,
        name: `${node.name || node.type}_intro`,
        nodeId: node.id,
        trigger: "screen_load",
        property: "x",
        from: Math.max(0, Number(node.x || 0) - 24),
        to: Number(node.x || 0),
        duration: 260,
        delay: 0,
        path: "ease_out",
      });
    }, `Added animation to ${node.name || node.type}`);
  }

  function runCommand() {
    const input = document.getElementById("lvglStudioCommandSearch");
    const query = String(input?.value || "").trim().toLowerCase();
    if (!query) {
      window.toast?.("Type dashboard, settings, form, asset, variable, animation, fit, or validate");
      return;
    }
    if (query.includes("dash")) return addTemplate("dashboard");
    if (query.includes("setting")) return addTemplate("settings");
    if (query.includes("form")) return addTemplate("form");
    if (query.includes("asset")) return addAsset();
    if (query.includes("var") || query.includes("state")) return addVariable();
    if (query.includes("anim")) return addAnimationToSelection();
    if (query.includes("fit")) return window.LvglUi?.fitCanvasView?.();
    if (query.includes("valid")) {
      renderStudioPanels();
      window.toast?.("Validation panel refreshed");
      return;
    }
    window.toast?.(`Unknown LVGL Studio command: ${query}`);
  }

  function buildProjectJson(state) {
    const normalized = ensureStudioState(window.cloneJson ? window.cloneJson(state) : JSON.parse(JSON.stringify(state || {})));
    return JSON.stringify({
      kind: "lvgl-studio-project",
      version: 2,
      generator: `pin-configurator-${STUDIO_VERSION}`,
      projectSettings: normalized.projectSettings,
      screens: normalized.screens,
      sharedStyles: normalized.sharedStyles || [],
      assets: normalized.assets || [],
      variables: normalized.variables || [],
      animations: normalized.animations || [],
      flows: normalized.flows || [],
    }, null, 2);
  }

  function buildAssetsManifest(state) {
    ensureStudioState(state);
    const lines = [
      "# LVGL Asset Manifest",
      "",
      "This manifest mirrors the editor asset library. Replace placeholder C files with real LVGL-converted image/font assets.",
      "",
    ];
    (state.assets || []).forEach(asset => {
      lines.push(`- ${asset.type}: ${asset.name || asset.id}`);
      lines.push(`  - id: \`${asset.id}\``);
      lines.push(`  - source: \`${asset.source || ""}\``);
      lines.push(`  - symbol: \`${asset.symbol || ""}\``);
      if (asset.width || asset.height) lines.push(`  - size: ${asset.width || "?"}x${asset.height || "?"}`);
      if (asset.notes) lines.push(`  - notes: ${asset.notes}`);
    });
    return lines.join("\n");
  }

  function buildVariablesHeader(state) {
    ensureStudioState(state);
    const lines = [
      "// Generated LVGL Studio state contract",
      "#pragma once",
      "",
      "#include <stdint.h>",
      "#include <stdbool.h>",
      "",
      "typedef struct {",
    ];
    (state.variables || []).forEach(variable => {
      const typeMap = { int32: "int32_t", bool: "bool", float: "float", string: "const char *" };
      lines.push(`    ${typeMap[variable.type] || "int32_t"} ${cSymbol(variable.name || variable.id, "value")};`);
    });
    lines.push("} ui_state_t;");
    lines.push("");
    lines.push("void ui_state_apply(const ui_state_t * state);");
    return lines.join("\n");
  }

  function buildAnimationPlan(state) {
    ensureStudioState(state);
    const lines = [
      "# LVGL Animation Plan",
      "",
      `Animations: ${(state.animations || []).length}`,
      "",
    ];
    (state.animations || []).forEach(animation => {
      const found = findNodeById(state, animation.nodeId);
      lines.push(`- ${animation.name || animation.id}`);
      lines.push(`  - target: ${found?.screen?.name || "unknown"}.${found?.node?.name || animation.nodeId}`);
      lines.push(`  - trigger: ${animation.trigger || "manual"}`);
      lines.push(`  - property: ${animation.property || "x"}`);
      lines.push(`  - range: ${animation.from ?? 0} -> ${animation.to ?? 0}`);
      lines.push(`  - duration: ${animation.duration || 250} ms, delay: ${animation.delay || 0} ms, path: ${animation.path || "linear"}`);
    });
    if (!(state.animations || []).length) {
      lines.push("- No animations configured yet.");
    }
    return lines.join("\n");
  }

  function buildFlowPlan(state) {
    ensureStudioState(state);
    const lines = [
      "# LVGL Flow / Interaction Plan",
      "",
      "The current editor keeps runtime logic explicit: generated event callbacks call user hooks and optional screen navigation. This file documents the visual interaction graph.",
      "",
    ];
    (state.screens || []).forEach(screen => {
      lines.push(`## ${screen.name}`);
      const actionNodes = (screen.nodes || []).filter(node => node.action && node.action !== "none");
      if (!actionNodes.length) {
        lines.push("- No outgoing actions.");
      }
      actionNodes.forEach(node => {
        const target = node.targetScreenId ? (state.screens || []).find(entry => entry.id === node.targetScreenId) : null;
        lines.push(`- ${node.name}: ${node.action}${target ? ` -> ${target.name}` : ""}`);
      });
      lines.push("");
    });
    return lines.join("\n");
  }

  function buildStudioReadme(state) {
    ensureStudioState(state);
    return [
      "# LVGL Studio Export Notes",
      "",
      "This export adds EEZ Studio inspired metadata on top of the generated LVGL C/H files:",
      "",
      "- multi-screen project JSON",
      "- reusable asset manifest",
      "- state-variable contract header",
      "- animation plan",
      "- flow/interaction graph",
      "- target/profile metadata for Zephyr, Arduino LVGL, PlatformIO LVGL, Arduino_GFX, TFT_eSPI, U8g2, Slint, Qt for MCUs, TouchGFX, emWin, Embedded Wizard, or portable C integration",
      "",
      `Target profile: ${state.projectSettings?.exportTarget || "zephyr"}`,
      `LVGL API profile: ${state.projectSettings?.lvglVersion || "9"}.x`,
    ].join("\n");
  }

  function buildAnimationCodeAppendix(state) {
    ensureStudioState(state);
    const animations = state.animations || [];
    if (!animations.length) return "";
    const lines = [
      "",
      "// --- LVGL Studio animation helpers -----------------------------------",
      "// These helpers are generated from the visual animation timeline.",
    ];
    animations.forEach(animation => {
      const found = findNodeById(state, animation.nodeId);
      if (!found) return;
      const screenSymbol = cSymbol(found.screen.name, "screen");
      const nodeSymbol = cSymbol(found.node.name, found.node.type || "widget");
      const fn = `ui_anim_${screenSymbol}_${nodeSymbol}_${cSymbol(animation.property || "x", "prop")}`;
      const accessor = `ui_get_${screenSymbol}_${nodeSymbol}`;
      const property = animation.property || "x";
      const setter = property === "y" ? "lv_obj_set_y" : property === "opacity" ? "lv_obj_set_style_opa" : "lv_obj_set_x";
      lines.push(`static void ${fn}_exec_cb(void * var, int32_t value) {`);
      if (setter === "lv_obj_set_style_opa") {
        lines.push("    lv_obj_set_style_opa((lv_obj_t *)var, value, LV_PART_MAIN);");
      } else {
        lines.push(`    ${setter}((lv_obj_t *)var, value);`);
      }
      lines.push("}");
      lines.push(`void ${fn}_start(void) {`);
      lines.push(`    lv_obj_t * target = ${accessor}();`);
      lines.push("    if (!target) return;");
      lines.push("    lv_anim_t anim;");
      lines.push("    lv_anim_init(&anim);");
      lines.push("    lv_anim_set_var(&anim, target);");
      lines.push(`    lv_anim_set_exec_cb(&anim, ${fn}_exec_cb);`);
      lines.push(`    lv_anim_set_values(&anim, ${Number(animation.from ?? 0) || 0}, ${Number(animation.to ?? 0) || 0});`);
      lines.push(`    lv_anim_set_time(&anim, ${Math.max(0, Number(animation.duration || 250) || 250)});`);
      lines.push(`    lv_anim_set_delay(&anim, ${Math.max(0, Number(animation.delay || 0) || 0)});`);
      lines.push("    lv_anim_start(&anim);");
      lines.push("}");
    });
    return lines.join("\n");
  }

  function findNodeById(state, nodeId) {
    for (const screen of state.screens || []) {
      if (screen.id === nodeId) return { screen, node: screen, isScreen: true };
      for (const node of screen.nodes || []) {
        if (node.id === nodeId) return { screen, node, isScreen: false };
      }
    }
    return null;
  }

  function installBuildPatch() {
    const build = window.LvglBuild;
    if (!build || build.__studioPatched) return;
    const baseBuildArtifacts = build.buildArtifacts?.bind(build);
    const baseBuildCode = build.buildCode?.bind(build);
    build.buildCode = function(state) {
      ensureStudioState(state);
      const code = baseBuildCode ? baseBuildCode(state) : "";
      return `${code}${buildAnimationCodeAppendix(state)}`.trim();
    };
    build.buildArtifacts = function(state) {
      ensureStudioState(state);
      const artifacts = baseBuildArtifacts ? baseBuildArtifacts(state) : {};
      const code = build.buildCode(state);
      return {
        ...artifacts,
        code,
        projectJson: buildProjectJson(state),
        assetsManifest: buildAssetsManifest(state),
        variablesHeader: buildVariablesHeader(state),
        animationPlan: buildAnimationPlan(state),
        flowPlan: buildFlowPlan(state),
        studioReadme: buildStudioReadme(state),
      };
    };
    build.__studioPatched = true;
  }

  function installValidationPatch() {
    const model = window.LvglModel;
    if (!model || model.__studioValidationPatched) return;
    const baseValidate = model.validateState?.bind(model);
    model.validateState = function(state) {
      ensureStudioState(state);
      const issues = baseValidate ? baseValidate(state) : [];
      const assetIds = new Set((state.assets || []).map(asset => asset.id));
      const variableNames = new Set((state.variables || []).map(variable => variable.name));
      (state.screens || []).forEach(screen => {
        (screen.nodes || []).forEach(node => {
          if (node.assetRef && !assetIds.has(node.assetRef)) {
            issues.push({ severity: "warning", scope: "asset", id: node.id, message: `${node.name || node.type} references missing asset ${node.assetRef}.` });
          }
          if (node.bind && !variableNames.has(String(node.bind).replace(/^state\./, ""))) {
            issues.push({ severity: "info", scope: "state", id: node.id, message: `${node.name || node.type} uses external data binding ${node.bind}.` });
          }
        });
      });
      (state.animations || []).forEach(animation => {
        if (!findNodeById(state, animation.nodeId)) {
          issues.push({ severity: "warning", scope: "animation", id: animation.id, message: `Animation ${animation.name || animation.id} targets a missing widget.` });
        }
        if ((Number(animation.duration) || 0) <= 0) {
          issues.push({ severity: "warning", scope: "animation", id: animation.id, message: `Animation ${animation.name || animation.id} has a non-positive duration.` });
        }
      });
      return issues;
    };
    model.__studioValidationPatched = true;
  }

  function bindStudioEvents() {
    document.addEventListener("click", event => {
      const addButton = event.target.closest("[data-lvgl-studio-add]");
      if (addButton) {
        window.LvglUi?.addWidget?.(addButton.dataset.lvglStudioAdd);
        renderStudioPanels();
        return;
      }
      const templateButton = event.target.closest("[data-lvgl-template]");
      if (templateButton) {
        addTemplate(templateButton.dataset.lvglTemplate);
        return;
      }
      if (event.target.closest("#lvglStudioBtnAddAsset")) return addAsset();
      if (event.target.closest("#lvglStudioBtnAddVariable")) return addVariable();
      if (event.target.closest("#lvglStudioBtnAddAnimation") || event.target.closest("#lvglStudioInspectorAddAnimation")) return addAnimationToSelection();
      if (event.target.closest("#lvglStudioBtnRunCommand")) return runCommand();
      const inspectorTab = event.target.closest("[data-lvgl-studio-tab]");
      if (inspectorTab) {
        document.querySelectorAll("#lvglStudioInspector [data-lvgl-studio-tab]").forEach(button => button.classList.toggle("active", button === inspectorTab));
        renderStudioPanels();
      }
      const assetItem = event.target.closest("[data-lvgl-asset-id]");
      if (assetItem) {
        const node = currentSelectedNode();
        if (node) {
          mutateStudio(() => {
            const current = window.lvglFindNode?.(node.id)?.node;
            if (current) current.assetRef = assetItem.dataset.lvglAssetId;
          }, `Assigned asset to ${node.name || node.type}`);
        }
      }
    });
    document.addEventListener("change", event => {
      if (event.target?.id === "lvglStudioExportTarget") {
        mutateStudio(state => {
          state.projectSettings.exportTarget = event.target.value;
        }, `Changed LVGL export target to ${event.target.value}`);
      }
      if (event.target?.id === "lvglStudioLvglVersion") {
        mutateStudio(state => {
          state.projectSettings.lvglVersion = event.target.value;
        }, `Changed LVGL API profile to ${event.target.value}.x`);
      }
      if (event.target?.id === "lvglStudioSelectedAsset") {
        const node = currentSelectedNode();
        if (node) {
          mutateStudio(() => {
            const current = window.lvglFindNode?.(node.id)?.node;
            if (current) current.assetRef = event.target.value;
          }, `Updated asset binding for ${node.name || node.type}`);
        }
      }
    });
    document.addEventListener("keydown", event => {
      if (event.target?.id === "lvglStudioCommandSearch" && event.key === "Enter") {
        event.preventDefault();
        runCommand();
      }
    });
  }

  function initStudio() {
    installBuildPatch();
    installValidationPatch();
    installAdvancedWidgetRegistry();
    addPaletteButtons();
    injectStudioPanels();
    ensureStudioState(window.lvglEnsureState?.());
    renderStudioPanels();
    const propsPanel = document.getElementById("lvglPropsPanel");
    if (propsPanel && !propsPanel.__lvglStudioObserver) {
      const observer = new MutationObserver(() => renderStudioPanels());
      observer.observe(propsPanel, { childList: true, subtree: true });
      propsPanel.__lvglStudioObserver = observer;
    }
  }

  installAdvancedWidgetRegistry();
  installBuildPatch();
  installValidationPatch();
  bindStudioEvents();

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initStudio);
  } else {
    initStudio();
  }

  window.LvglStudio = {
    version: STUDIO_VERSION,
    ensureStudioState,
    renderStudioPanels,
    addTemplate,
    addAsset,
    addVariable,
    addAnimationToSelection,
    buildProjectJson,
    buildAssetsManifest,
    buildVariablesHeader,
    buildAnimationPlan,
    buildFlowPlan,
  };
})();
