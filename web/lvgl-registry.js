(() => {
  const BASE_GEOMETRY_FIELDS = [
    { key: "x", label: "X", type: "number", min: 0, step: 1 },
    { key: "y", label: "Y", type: "number", min: 0, step: 1 },
    { key: "w", label: "Width", type: "number", min: 0, step: 1 },
    { key: "h", label: "Height", type: "number", min: 0, step: 1 },
  ];

  const BASE_APPEARANCE_FIELDS = [
    {
      key: "styleMode",
      label: "Appearance Source",
      type: "select",
      full: true,
      options: [
        { value: "local", label: "Local widget colors" },
        { value: "shared", label: "Shared style references" },
      ],
    },
    {
      key: "bg",
      label: "Background",
      type: "color",
      disabledWhen(context) {
        return context.node?.styleMode === "shared";
      },
    },
    {
      key: "color",
      label: "Text Color",
      type: "color",
      disabledWhen(context) {
        return context.node?.styleMode === "shared";
      },
    },
    {
      key: "radius",
      label: "Radius",
      type: "number",
      min: 0,
      step: 1,
      full: true,
      disabledWhen(context) {
        return context.node?.styleMode === "shared";
      },
    },
  ];

  const BASE_ACTION_FIELDS = [
    {
      key: "action",
      label: "Action",
      type: "select",
      full: true,
      options: [
        { value: "none", label: "No action" },
        { value: "goto", label: "Go to screen" },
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

  const TEXT_FIELD = { key: "text", label: "Text / Caption", type: "text", full: true };
  const CHECKED_FIELD = { key: "checked", label: "Checked / Active", type: "checkbox", full: true };
  const VALUE_FIELD = { key: "value", label: "Value", type: "number", min: 0, step: 1 };
  const MIN_FIELD = { key: "min", label: "Minimum", type: "number", step: 1 };
  const MAX_FIELD = { key: "max", label: "Maximum", type: "number", step: 1 };
  const OPTIONS_FIELD = {
    key: "options",
    label: "Options",
    type: "textarea",
    full: true,
    placeholder: "One\\nTwo\\nThree",
  };
  const PLACEHOLDER_FIELD = { key: "placeholder", label: "Placeholder", type: "text", full: true };

  function clampNumber(value, min, max) {
    const number = Number(value);
    if (!Number.isFinite(number)) return min;
    return Math.min(max, Math.max(min, number));
  }

  function optionLines(node) {
    return String(node?.options || "Option A\nOption B\nOption C")
      .split(/\r?\n/)
      .map(entry => entry.trim())
      .filter(Boolean);
  }

  function commonWidgetFields(extraFields = [], options = {}) {
    return [
      { key: "name", label: "Name", type: "text", full: true },
      ...(options.includeText === false ? [] : [TEXT_FIELD]),
      ...BASE_GEOMETRY_FIELDS,
      ...extraFields,
      ...BASE_APPEARANCE_FIELDS,
      ...BASE_ACTION_FIELDS,
    ];
  }

  const widgetDefinitions = {
    screen: {
      type: "screen",
      label: "Screen",
      category: "Screens",
      allowsAction: false,
      minWidth: 240,
      minHeight: 180,
      create(context) {
        return {
          ...context.createScreenNode(context.presetKey, context.id, context.name),
          text: context.text,
          entryActionName: "",
          nodes: [],
          styleRefs: [],
          styles: {},
        };
      },
      displayLabel(node) {
        return String(node?.name || "screen");
      },
      propertyFields(context) {
        return [
          { key: "name", label: "Name", type: "text", full: true },
          { key: "text", label: "Text / Caption", type: "text", full: true, disabled: true },
          {
            key: "startupScreen",
            label: "Startup Screen",
            type: "readonly",
            full: true,
            value(_, currentContext) {
              return currentContext.state?.startupScreenId === currentContext.node?.id ? "Yes" : "No";
            },
          },
          {
            key: "entryActionName",
            label: "Entry Hook",
            type: "text",
            full: true,
            placeholder(_, currentContext) {
              return `on_enter_${window.lvglCodeSymbol(currentContext.node?.name, "screen")}`;
            },
          },
          ...BASE_GEOMETRY_FIELDS.map(field => ({ ...field, disabled: true })),
          ...BASE_APPEARANCE_FIELDS,
        ];
      },
    },
    container: {
      type: "container",
      label: "Container",
      category: "Layout",
      allowsAction: true,
      minWidth: 120,
      minHeight: 80,
      defaults: {
        w: 220,
        h: 160,
        bg: "#475569",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_obj_create(screen)",
    },
    panel: {
      type: "panel",
      label: "Panel",
      category: "Layout",
      allowsAction: true,
      minWidth: 140,
      minHeight: 96,
      defaults: {
        w: 240,
        h: 132,
        bg: "#1e293b",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_obj_create(screen)",
    },
    label: {
      type: "label",
      label: "Label",
      category: "Text",
      allowsAction: true,
      minWidth: 96,
      minHeight: 28,
      defaults: {
        w: 180,
        h: 44,
        text: "Hello LVGL",
        bg: "#1e293b",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_label_create(screen)",
      displayLabel(node) {
        return String(node?.text || node?.name || "Label");
      },
      codegenSetup(lines, variableName, node) {
        lines.push(`    lv_label_set_text(${variableName}, ${JSON.stringify(node.text || node.name)});`);
      },
    },
    textarea: {
      type: "textarea",
      label: "Textarea",
      category: "Text",
      allowsAction: true,
      minWidth: 120,
      minHeight: 64,
      defaults: {
        w: 220,
        h: 96,
        text: "",
        placeholder: "Enter text...",
        bg: "#1e293b",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_textarea_create(screen)",
      displayLabel(node) {
        return String(node?.text || node?.placeholder || "Textarea");
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([PLACEHOLDER_FIELD], { includeText: true });
      },
      codegenSetup(lines, variableName, node) {
        lines.push(`    lv_textarea_set_one_line(${variableName}, false);`);
        lines.push(`    lv_textarea_set_placeholder_text(${variableName}, ${JSON.stringify(node.placeholder || "")});`);
        lines.push(`    lv_textarea_set_text(${variableName}, ${JSON.stringify(node.text || "")});`);
      },
    },
    button: {
      type: "button",
      label: "Button",
      category: "Controls",
      allowsAction: true,
      minWidth: 88,
      minHeight: 36,
      defaults: {
        text: "Tap",
        bg: "#2563eb",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_btn_create(screen)",
      displayLabel(node) {
        return String(node?.text || "Button");
      },
      eventType() {
        return "LV_EVENT_CLICKED";
      },
      codegenSetup(lines, variableName, node) {
        const labelVar = `${variableName}_label`;
        lines.push(`    lv_obj_t * ${labelVar} = lv_label_create(${variableName});`);
        lines.push(`    lv_label_set_text(${labelVar}, ${JSON.stringify(node.text || "Button")});`);
        lines.push(`    lv_obj_center(${labelVar});`);
      },
    },
    checkbox: {
      type: "checkbox",
      label: "Checkbox",
      category: "Controls",
      allowsAction: true,
      minWidth: 112,
      minHeight: 32,
      defaults: {
        w: 160,
        h: 40,
        text: "Enable option",
        checked: false,
        bg: "#0f172a",
        color: "#f8fafc",
        radius: 8,
      },
      codegenCtor: "lv_checkbox_create(screen)",
      displayLabel(node) {
        return `${node?.checked ? "☑" : "☐"} ${node?.text || "Checkbox"}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([CHECKED_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        lines.push(`    lv_checkbox_set_text(${variableName}, ${JSON.stringify(node.text || "Checkbox")});`);
        if (node.checked) {
          lines.push(`    lv_obj_add_state(${variableName}, LV_STATE_CHECKED);`);
        }
      },
    },
    switch: {
      type: "switch",
      label: "Switch",
      category: "Controls",
      allowsAction: true,
      minWidth: 64,
      minHeight: 32,
      defaults: {
        w: 88,
        h: 42,
        text: "Switch",
        checked: false,
        bg: "#334155",
        color: "#f8fafc",
        radius: 20,
      },
      codegenCtor: "lv_switch_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Switch"}: ${node?.checked ? "On" : "Off"}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([CHECKED_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        if (node.checked) {
          lines.push(`    lv_obj_add_state(${variableName}, LV_STATE_CHECKED);`);
        }
      },
    },
    slider: {
      type: "slider",
      label: "Slider",
      category: "Controls",
      allowsAction: true,
      minWidth: 120,
      minHeight: 24,
      defaults: {
        w: 220,
        h: 32,
        text: "0%  -------  100%",
        min: 0,
        max: 100,
        value: 40,
        bg: "#14532d",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_slider_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Slider"} ${Number(node?.value ?? 40)}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([MIN_FIELD, MAX_FIELD, VALUE_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const min = Number(node.min ?? 0) || 0;
        const max = Number(node.max ?? 100) || 100;
        const value = clampNumber(node.value ?? 40, Math.min(min, max), Math.max(min, max));
        lines.push(`    lv_slider_set_range(${variableName}, ${min}, ${max});`);
        lines.push(`    lv_slider_set_value(${variableName}, ${value}, LV_ANIM_OFF);`);
      },
    },
    bar: {
      type: "bar",
      label: "Bar",
      category: "Indicators",
      allowsAction: true,
      minWidth: 120,
      minHeight: 20,
      defaults: {
        w: 220,
        h: 26,
        text: "Progress",
        min: 0,
        max: 100,
        value: 72,
        bg: "#7c2d12",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_bar_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Bar"} ${Number(node?.value ?? 72)}`;
      },
      propertyFields() {
        return commonWidgetFields([MIN_FIELD, MAX_FIELD, VALUE_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const min = Number(node.min ?? 0) || 0;
        const max = Number(node.max ?? 100) || 100;
        const value = clampNumber(node.value ?? 72, Math.min(min, max), Math.max(min, max));
        lines.push(`    lv_bar_set_range(${variableName}, ${min}, ${max});`);
        lines.push(`    lv_bar_set_value(${variableName}, ${value}, LV_ANIM_OFF);`);
      },
    },
    dropdown: {
      type: "dropdown",
      label: "Dropdown",
      category: "Controls",
      allowsAction: true,
      minWidth: 120,
      minHeight: 36,
      defaults: {
        w: 190,
        h: 44,
        text: "Mode",
        options: "Auto\nManual\nService",
        value: 0,
        bg: "#312e81",
        color: "#f8fafc",
        radius: 12,
      },
      codegenCtor: "lv_dropdown_create(screen)",
      displayLabel(node) {
        const options = optionLines(node);
        return `${node?.text || "Dropdown"}: ${options[Number(node?.value ?? 0)] || options[0] || "Option"}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([OPTIONS_FIELD, VALUE_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const options = optionLines(node).join("\n");
        const selected = Math.max(0, Math.min(optionLines(node).length - 1, Number(node.value ?? 0) || 0));
        lines.push(`    lv_dropdown_set_options(${variableName}, ${JSON.stringify(options)});`);
        lines.push(`    lv_dropdown_set_selected(${variableName}, ${selected});`);
      },
    },
    arc: {
      type: "arc",
      label: "Arc Gauge",
      category: "Indicators",
      allowsAction: true,
      minWidth: 96,
      minHeight: 96,
      defaults: {
        w: 132,
        h: 132,
        text: "Arc",
        min: 0,
        max: 100,
        value: 65,
        bg: "#0e7490",
        color: "#f8fafc",
        radius: 66,
      },
      codegenCtor: "lv_arc_create(screen)",
      displayLabel(node) {
        return `${node?.text || "Arc"} ${Number(node?.value ?? 65)}`;
      },
      eventType() {
        return "LV_EVENT_VALUE_CHANGED";
      },
      propertyFields() {
        return commonWidgetFields([MIN_FIELD, MAX_FIELD, VALUE_FIELD]);
      },
      codegenSetup(lines, variableName, node) {
        const min = Number(node.min ?? 0) || 0;
        const max = Number(node.max ?? 100) || 100;
        const value = clampNumber(node.value ?? 65, Math.min(min, max), Math.max(min, max));
        lines.push(`    lv_arc_set_range(${variableName}, ${min}, ${max});`);
        lines.push(`    lv_arc_set_value(${variableName}, ${value});`);
      },
    },
    image: {
      type: "image",
      label: "Image",
      category: "Media",
      allowsAction: true,
      minWidth: 64,
      minHeight: 64,
      defaults: {
        w: 140,
        h: 120,
        text: "img_asset",
        bg: "#5b21b6",
        color: "#f8fafc",
        radius: 14,
      },
      codegenCtor: "lv_obj_create(screen)",
      displayLabel(node) {
        return String(node?.text || "Image");
      },
      codegenSetup(lines, variableName, node) {
        lines.push(`    // TODO: replace ${variableName} with lv_img_create(screen) and set source for ${JSON.stringify(node.text || "img_asset")}.`);
      },
    },
  };

  function getWidgetDefinition(type) {
    return widgetDefinitions[type] || widgetDefinitions.container;
  }

  function listWidgetDefinitions() {
    return Object.values(widgetDefinitions);
  }

  function createNode(type, context) {
    const definition = getWidgetDefinition(type);
    const screen = context.screen;
    const offset = Math.max(0, (screen?.nodes?.length || 0)) * 18;
    const centerX = Math.max(12, Math.round(((screen?.w || 320) - 160) / 2));
    const centerY = Math.max(12, Math.round(((screen?.h || 240) - 72) / 2));
    const base = {
      id: context.allocateNodeId(type),
      type,
      name: `${type}_${(screen?.nodes?.length || 0) + 1}`,
      text: definition.label,
      x: centerX + Math.min(offset, 80),
      y: centerY + Math.min(offset, 120),
      w: 160,
      h: 56,
      bg: "#334155",
      color: "#f8fafc",
      radius: 14,
      action: definition.allowsAction ? "none" : undefined,
      targetScreenId: definition.allowsAction ? "" : undefined,
      transition: definition.allowsAction ? "move_left" : undefined,
      transitionDuration: definition.allowsAction ? 220 : undefined,
      styleRefs: [],
      styles: {},
    };
    const created = typeof definition.create === "function"
      ? definition.create({
          ...context,
          id: base.id,
          name: base.name,
          text: base.text,
        })
      : {};
    return {
      ...base,
      ...(definition.defaults || {}),
      ...created,
    };
  }

  function widgetSupportsAction(type) {
    return !!getWidgetDefinition(type).allowsAction;
  }

  function nodeEventType(node) {
    if (!node) return "";
    if (node.action === "goto") return "LV_EVENT_CLICKED";
    const definition = getWidgetDefinition(node.type);
    if (typeof definition.eventType === "function") {
      return definition.eventType(node) || "";
    }
    return "";
  }

  function nodeLabel(node) {
    const definition = getWidgetDefinition(node?.type);
    if (typeof definition.displayLabel === "function") {
      return definition.displayLabel(node);
    }
    return String(node?.name || definition.label || "Widget");
  }

  function widgetCtor(type) {
    return getWidgetDefinition(type).codegenCtor || "lv_obj_create(screen)";
  }

  function widgetCodegenSetup(lines, variableName, node) {
    const definition = getWidgetDefinition(node?.type);
    if (typeof definition.codegenSetup === "function") {
      definition.codegenSetup(lines, variableName, node);
    }
  }

  function widgetPropertyFields() {
    return commonWidgetFields();
  }

  function getPropertyFields(node, context = {}) {
    const definition = getWidgetDefinition(node?.type);
    if (typeof definition.propertyFields === "function") {
      return definition.propertyFields({ ...context, node });
    }
    return widgetPropertyFields({ ...context, node });
  }

  function fieldOptions(field, context) {
    if (typeof field.options === "function") {
      return field.options(context) || [];
    }
    return Array.isArray(field.options) ? field.options : [];
  }

  function fieldValue(field, context) {
    if (typeof field.value === "function") {
      return field.value(context.node, context);
    }
    return context.node?.[field.key];
  }

  function fieldPlaceholder(field, context) {
    if (typeof field.placeholder === "function") {
      return field.placeholder(context.node, context) || "";
    }
    return field.placeholder || "";
  }

  function isFieldDisabled(field, context) {
    if (field.disabled) return true;
    if (typeof field.disabledWhen === "function") {
      return !!field.disabledWhen(context);
    }
    return false;
  }

  function isFieldVisible(field, context) {
    if (typeof field.visibleWhen === "function") {
      return !!field.visibleWhen(context);
    }
    return true;
  }

  function normalizeFieldValue(field, rawValue) {
    if (field.type === "number") {
      return Number(rawValue) || 0;
    }
    if (field.type === "checkbox") {
      return !!rawValue;
    }
    return rawValue;
  }

  window.LvglRegistry = {
    definitions: widgetDefinitions,
    getWidgetDefinition,
    listWidgetDefinitions,
    createNode,
    widgetSupportsAction,
    nodeEventType,
    nodeLabel,
    widgetCtor,
    widgetCodegenSetup,
    getPropertyFields,
    fieldOptions,
    fieldValue,
    fieldPlaceholder,
    isFieldDisabled,
    isFieldVisible,
    normalizeFieldValue,
  };
})();
