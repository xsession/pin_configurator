/* SPDX-License-Identifier: Apache-2.0 */
(function () {
  "use strict";

  const RESERVED = new Set(["switch", "case", "default", "class", "function", "return", "void", "int", "float", "while", "for", "if", "else", "new", "delete", "public", "private", "protected", "package"]);
  const CHSM_STORAGE_KEY = "zpincfg_chsm_workspace";

  function $(selector, root = document) { return root.querySelector(selector); }
  function $$(selector, root = document) { return Array.from(root.querySelectorAll(selector)); }
  function esc(value) {
    return String(value ?? "").replace(/[&<>\"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[ch]));
  }
  function safeId(value, prefix = "sm") {
    let text = String(value || "").trim().replace(/[^0-9A-Za-z_]+/g, "_").replace(/_+/g, "_").replace(/^_+|_+$/g, "");
    if (!text) text = prefix;
    if (/^[0-9]/.test(text)) text = `${prefix}_${text}`;
    if (RESERVED.has(text)) text = `${text}_${prefix}`;
    return text;
  }
  function clone(value) { return JSON.parse(JSON.stringify(value)); }

  const state = {
    machine: sampleMachine(),
    selectedKind: "state",
    selectedId: "idle",
    simState: "idle",
    codeTarget: "c-source",
    history: [],
    future: [],
  };

  function sampleMachine() {
    return normalizeMachine({
      version: 1,
      name: "TrafficLightController",
      displayName: "Traffic Light Controller",
      description: "Sample CHSM model with a composite Active state.",
      initial: "idle",
      settings: { dispatch: "run_to_completion", queue: "single_consumer", languageProfile: "embedded-c" },
      states: [
        { id: "idle", name: "Idle", type: "normal", x: 80, y: 140, width: 150, height: 72, entry: "on_idle_entry", exit: "on_idle_exit", notes: "Low-power idle mode" },
        { id: "active", name: "Active", type: "composite", x: 310, y: 80, width: 260, height: 420, entry: "on_active_entry", exit: "on_active_exit" },
        { id: "green", name: "Green", parent: "active", type: "normal", x: 360, y: 160, width: 150, height: 68, entry: "on_green_entry" },
        { id: "yellow", name: "Yellow", parent: "active", type: "normal", x: 360, y: 280, width: 150, height: 68, entry: "on_yellow_entry" },
        { id: "red", name: "Red", parent: "active", type: "normal", x: 360, y: 400, width: 150, height: 68, entry: "on_red_entry" },
      ],
      transitions: [
        { id: "t_start", source: "idle", target: "green", event: "START", action: "start_timer" },
        { id: "t_green", source: "green", target: "yellow", event: "TIMER", guard: "timer_elapsed", action: "set_yellow" },
        { id: "t_yellow", source: "yellow", target: "red", event: "TIMER", guard: "timer_elapsed", action: "set_red" },
        { id: "t_red", source: "red", target: "green", event: "TIMER", guard: "timer_elapsed", action: "set_green" },
        { id: "t_stop", source: "active", target: "idle", event: "STOP", action: "stop_timer" },
      ],
    });
  }

  function normalizeMachine(input) {
    const raw = input && input.stateMachine ? input.stateMachine : (input || {});
    const states = (Array.isArray(raw.states) ? raw.states : []).map((item, index) => ({
      id: safeId(item.id || item.name || `state_${index}`, "state"),
      name: String(item.name || item.id || `State ${index + 1}`),
      type: String(item.type || "normal"),
      parent: item.parent ? safeId(item.parent, "state") : "",
      entry: item.entry ? safeId(item.entry, "hook") : "",
      exit: item.exit ? safeId(item.exit, "hook") : "",
      do: (item.do || item.during) ? safeId(item.do || item.during, "hook") : "",
      defer: Array.isArray(item.defer) ? item.defer.map(String) : [],
      notes: String(item.notes || item.comment || ""),
      x: Number.isFinite(Number(item.x)) ? Number(item.x) : 80 + index * 120,
      y: Number.isFinite(Number(item.y)) ? Number(item.y) : 120 + index * 48,
      width: Number.isFinite(Number(item.width)) ? Number(item.width) : 150,
      height: Number.isFinite(Number(item.height)) ? Number(item.height) : 72,
    }));
    if (!states.length) return sampleMachine();
    const stateIds = new Set(states.map((s) => s.id));
    const transitions = (Array.isArray(raw.transitions) ? raw.transitions : []).map((item, index) => ({
      id: safeId(item.id || `t_${index}`, "transition"),
      source: item.source ? safeId(item.source, "state") : states[0].id,
      target: item.target ? safeId(item.target, "state") : states[0].id,
      event: safeId(item.event || item.trigger || "EVT", "event").toUpperCase(),
      guard: item.guard ? safeId(item.guard, "guard") : "",
      action: item.action ? safeId(item.action, "action") : "",
      internal: !!item.internal,
      defer: !!(item.defer || item.deferred),
      notes: String(item.notes || item.comment || ""),
    }));
    const initial = stateIds.has(safeId(raw.initial, "state")) ? safeId(raw.initial, "state") : states[0].id;
    const events = Array.from(new Set(transitions.map((t) => t.event).filter(Boolean))).sort();
    const hooks = Array.from(new Set([
      ...states.flatMap((s) => [s.entry, s.exit, s.do]),
      ...transitions.flatMap((t) => [t.guard, t.action]),
    ].filter(Boolean))).sort();
    return {
      version: Number(raw.version || 1),
      name: safeId(raw.name || raw.machine || "StateMachine", "sm"),
      displayName: String(raw.displayName || raw.name || "State Machine"),
      description: String(raw.description || ""),
      initial,
      settings: Object.assign({ dispatch: "run_to_completion", queue: "single_consumer", languageProfile: "embedded-c" }, raw.settings || {}),
      states,
      transitions,
      events,
      hooks,
    };
  }

  function childMap(machine = state.machine) {
    const map = new Map();
    machine.states.forEach((s) => {
      const parent = s.parent || "";
      if (!map.has(parent)) map.set(parent, []);
      map.get(parent).push(s.id);
    });
    return map;
  }
  function descendants(map, id) {
    const out = new Set();
    const stack = [...(map.get(id) || [])];
    while (stack.length) {
      const item = stack.pop();
      if (out.has(item)) continue;
      out.add(item);
      stack.push(...(map.get(item) || []));
    }
    return out;
  }
  function expandedSources(machine, transition) {
    const map = childMap(machine);
    return new Set([transition.source, ...descendants(map, transition.source)]);
  }

  function validateMachine(machine = state.machine) {
    const m = normalizeMachine(machine);
    const findings = [];
    const ids = new Set(m.states.map((s) => s.id));
    if (!ids.has(m.initial)) findings.push({ severity: "error", code: "BAD_INITIAL", target: "initial", message: "Initial state is missing." });
    m.states.forEach((s) => {
      if (s.parent && !ids.has(s.parent)) findings.push({ severity: "error", code: "BAD_PARENT", target: s.id, message: `Parent ${s.parent} does not exist.` });
      const seen = new Set();
      let parent = s.parent;
      while (parent) {
        if (seen.has(parent) || parent === s.id) { findings.push({ severity: "error", code: "PARENT_CYCLE", target: s.id, message: "State hierarchy contains a cycle." }); break; }
        seen.add(parent);
        parent = (m.states.find((item) => item.id === parent) || {}).parent || "";
      }
    });
    const conflicts = new Map();
    m.transitions.forEach((t) => {
      if (!ids.has(t.source)) findings.push({ severity: "error", code: "BAD_SOURCE", target: t.id, message: `Transition source ${t.source} is missing.` });
      if (!ids.has(t.target)) findings.push({ severity: "error", code: "BAD_TARGET", target: t.id, message: `Transition target ${t.target} is missing.` });
      if (!t.event) findings.push({ severity: "error", code: "MISSING_EVENT", target: t.id, message: "Transition has no event." });
      if (!t.guard) {
        const key = `${t.source}:${t.event}`;
        conflicts.set(key, (conflicts.get(key) || 0) + 1);
      }
    });
    conflicts.forEach((count, key) => {
      if (count > 1) findings.push({ severity: "warning", code: "TRANSITION_CONFLICT", target: key.split(":")[0], message: `${count} unguarded transitions for ${key.split(":")[1]}.` });
    });
    const reachable = new Set([m.initial]);
    let changed = true;
    while (changed) {
      changed = false;
      m.transitions.forEach((t) => {
        const sources = expandedSources(m, t);
        if ([...sources].some((source) => reachable.has(source)) && ids.has(t.target) && !reachable.has(t.target)) {
          reachable.add(t.target);
          changed = true;
        }
      });
    }
    m.states.forEach((s) => {
      if (!reachable.has(s.id) && s.type !== "composite") findings.push({ severity: "warning", code: "UNREACHABLE_STATE", target: s.id, message: "State is not reachable from the initial state." });
    });
    return findings;
  }

  function pushHistory() {
    state.history.push(clone(state.machine));
    if (state.history.length > 50) state.history.shift();
    state.future = [];
  }
  function mutate(fn) {
    pushHistory();
    fn();
    state.machine = normalizeMachine(state.machine);
    if (!state.machine.states.some((s) => s.id === state.selectedId)) {
      state.selectedId = state.machine.states[0]?.id || "";
      state.selectedKind = "state";
    }
    persist();
    render();
  }
  function undo() {
    if (!state.history.length) return;
    state.future.push(clone(state.machine));
    state.machine = state.history.pop();
    persist();
    render();
  }
  function redo() {
    if (!state.future.length) return;
    state.history.push(clone(state.machine));
    state.machine = state.future.pop();
    persist();
    render();
  }

  function persist() {
    try { localStorage.setItem(CHSM_STORAGE_KEY, JSON.stringify(state.machine)); } catch (_) {}
  }
  function loadPersisted() {
    try {
      const raw = localStorage.getItem(CHSM_STORAGE_KEY);
      if (raw) state.machine = normalizeMachine(JSON.parse(raw));
    } catch (_) {}
    state.selectedId = state.machine.initial;
    state.simState = state.machine.initial;
  }

  function stateById(id) { return state.machine.states.find((s) => s.id === id); }
  function transitionById(id) { return state.machine.transitions.find((t) => t.id === id); }

  function renderStats() {
    const el = $("#chsmStats");
    if (!el) return;
    const findings = validateMachine();
    el.innerHTML = [
      ["States", state.machine.states.length],
      ["Transitions", state.machine.transitions.length],
      ["Events", state.machine.events.length],
      ["Findings", findings.filter((f) => f.severity !== "info").length],
    ].map(([label, value]) => `<div class="chsm-stat"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`).join("");
  }

  function renderTree() {
    const tree = $("#chsmTree");
    if (!tree) return;
    const filter = String($("#chsmSearch")?.value || "").trim().toLowerCase();
    const rows = [];
    const map = childMap();
    function addState(id, depth) {
      const s = stateById(id);
      if (!s) return;
      const text = `${s.id} ${s.name} ${s.type}`.toLowerCase();
      const children = map.get(id) || [];
      const visible = !filter || text.includes(filter) || children.some((child) => `${child} ${(stateById(child)||{}).name || ""}`.toLowerCase().includes(filter));
      if (visible) {
        rows.push(`<button class="chsm-tree-row ${state.selectedKind === "state" && state.selectedId === s.id ? "selected" : ""}" data-chsm-select-state="${esc(s.id)}" style="padding-left:${8 + depth * 14}px"><span>${s.type === "composite" ? "▣" : "●"}</span><strong>${esc(s.name)}</strong><em>${esc(s.id)}</em></button>`);
      }
      children.forEach((child) => addState(child, depth + 1));
    }
    (map.get("") || []).forEach((id) => addState(id, 0));
    rows.push(`<div class="chsm-tree-heading">Transitions</div>`);
    state.machine.transitions.forEach((t) => {
      const text = `${t.id} ${t.source} ${t.target} ${t.event}`.toLowerCase();
      if (filter && !text.includes(filter)) return;
      rows.push(`<button class="chsm-tree-row transition ${state.selectedKind === "transition" && state.selectedId === t.id ? "selected" : ""}" data-chsm-select-transition="${esc(t.id)}"><span>↦</span><strong>${esc(t.event)}</strong><em>${esc(t.source)} → ${esc(t.target)}</em></button>`);
    });
    tree.innerHTML = rows.join("");
  }

  function centerOf(s) { return { x: s.x + s.width / 2, y: s.y + s.height / 2 }; }
  function renderCanvas() {
    const svg = $("#chsmCanvas");
    if (!svg) return;
    const width = Math.max(780, ...state.machine.states.map((s) => s.x + s.width + 80));
    const height = Math.max(560, ...state.machine.states.map((s) => s.y + s.height + 80));
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    const byId = new Map(state.machine.states.map((s) => [s.id, s]));
    const transitionMarkup = state.machine.transitions.map((t, index) => {
      const source = byId.get(t.source); const target = byId.get(t.target);
      if (!source || !target) return "";
      const a = centerOf(source); const b = centerOf(target);
      const loop = source.id === target.id || t.internal;
      const path = loop
        ? `M ${source.x + source.width} ${source.y + 20 + index % 3 * 12} C ${source.x + source.width + 80} ${source.y - 60}, ${source.x + source.width + 80} ${source.y + source.height + 60}, ${source.x + source.width - 12} ${source.y + source.height - 16}`
        : `M ${a.x} ${a.y} C ${(a.x + b.x) / 2} ${a.y}, ${(a.x + b.x) / 2} ${b.y}, ${b.x} ${b.y}`;
      const labelX = loop ? source.x + source.width + 50 : (a.x + b.x) / 2;
      const labelY = loop ? source.y + source.height / 2 : (a.y + b.y) / 2 - 8;
      const selected = state.selectedKind === "transition" && state.selectedId === t.id;
      return `<g class="chsm-transition ${selected ? "selected" : ""}" data-chsm-select-transition="${esc(t.id)}">
        <path d="${path}" marker-end="url(#chsmArrow)" />
        <rect x="${labelX - 45}" y="${labelY - 12}" width="90" height="22" rx="6" />
        <text x="${labelX}" y="${labelY + 4}">${esc(t.event)}${t.guard ? ` [${esc(t.guard)}]` : ""}</text>
      </g>`;
    }).join("");
    const stateMarkup = state.machine.states.map((s) => {
      const selected = state.selectedKind === "state" && state.selectedId === s.id;
      const active = state.simState === s.id;
      const composite = s.type === "composite";
      return `<g class="chsm-state ${selected ? "selected" : ""} ${active ? "active" : ""} ${composite ? "composite" : ""}" data-chsm-select-state="${esc(s.id)}" tabindex="0" role="button" aria-label="State ${esc(s.name)}">
        <rect x="${s.x}" y="${s.y}" width="${s.width}" height="${s.height}" rx="${composite ? 14 : 10}" />
        <text class="title" x="${s.x + 12}" y="${s.y + 24}">${esc(s.name)}</text>
        <text class="meta" x="${s.x + 12}" y="${s.y + 44}">${esc(s.type)}${s.parent ? ` · ${esc(s.parent)}` : ""}</text>
        ${s.entry ? `<text class="hook" x="${s.x + 12}" y="${s.y + s.height - 12}">entry/${esc(s.entry)}</text>` : ""}
      </g>`;
    }).join("");
    svg.innerHTML = `<defs><marker id="chsmArrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L0,6 L9,3 z" /></marker></defs>${transitionMarkup}${stateMarkup}`;
  }

  function renderInspector() {
    const panel = $("#chsmInspector");
    if (!panel) return;
    const selected = state.selectedKind === "transition" ? transitionById(state.selectedId) : stateById(state.selectedId);
    if (!selected) { panel.innerHTML = `<div class="empty-state">Select a state or transition.</div>`; return; }
    if (state.selectedKind === "state") {
      const stateOptions = state.machine.states.map((s) => `<option value="${esc(s.id)}" ${selected.parent === s.id ? "selected" : ""}>${esc(s.name)}</option>`).join("");
      panel.innerHTML = `<div class="chsm-inspector-card"><h3>State Inspector</h3>
        ${field("Name", "name", selected.name)}
        ${field("Identifier", "id", selected.id)}
        <label>Type<select data-chsm-prop="type"><option value="normal" ${selected.type === "normal" ? "selected" : ""}>Normal</option><option value="composite" ${selected.type === "composite" ? "selected" : ""}>Composite</option><option value="final" ${selected.type === "final" ? "selected" : ""}>Final</option></select></label>
        <label>Parent<select data-chsm-prop="parent"><option value="">No parent</option>${stateOptions}</select></label>
        ${field("Entry hook", "entry", selected.entry)}
        ${field("Exit hook", "exit", selected.exit)}
        ${field("Do hook", "do", selected.do)}
        ${field("X", "x", selected.x, "number")}${field("Y", "y", selected.y, "number")}${field("Width", "width", selected.width, "number")}${field("Height", "height", selected.height, "number")}
        ${textarea("Notes", "notes", selected.notes)}
        <div class="chsm-button-grid"><button class="btn" id="chsmBtnSetInitial">Set Initial</button><button class="btn" id="chsmBtnDeleteSelected">Delete</button></div>
      </div>`;
    } else {
      const stateOptions = state.machine.states.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
      panel.innerHTML = `<div class="chsm-inspector-card"><h3>Transition Inspector</h3>
        ${field("Event", "event", selected.event)}
        ${field("Identifier", "id", selected.id)}
        <label>Source<select data-chsm-prop="source">${stateOptions}</select></label>
        <label>Target<select data-chsm-prop="target">${stateOptions}</select></label>
        ${field("Guard", "guard", selected.guard)}
        ${field("Action", "action", selected.action)}
        <label class="chsm-check"><span>Internal transition</span><input type="checkbox" data-chsm-prop="internal" ${selected.internal ? "checked" : ""}></label>
        <label class="chsm-check"><span>Deferred event</span><input type="checkbox" data-chsm-prop="defer" ${selected.defer ? "checked" : ""}></label>
        ${textarea("Notes", "notes", selected.notes)}
        <div class="chsm-button-grid"><button class="btn" id="chsmBtnDeleteSelected">Delete</button></div>
      </div>`;
      panel.querySelector('[data-chsm-prop="source"]').value = selected.source;
      panel.querySelector('[data-chsm-prop="target"]').value = selected.target;
    }
  }
  function field(label, prop, value, type = "text") {
    return `<label>${esc(label)}<input type="${type}" data-chsm-prop="${esc(prop)}" value="${esc(value)}"></label>`;
  }
  function textarea(label, prop, value) {
    return `<label>${esc(label)}<textarea data-chsm-prop="${esc(prop)}" rows="3">${esc(value)}</textarea></label>`;
  }

  function renderValidation() {
    const panel = $("#chsmValidationList");
    const summary = $("#chsmValidationSummary");
    if (!panel || !summary) return;
    const findings = validateMachine();
    summary.textContent = findings.length ? `${findings.length} finding(s)` : "No findings";
    if (!findings.length) { panel.innerHTML = `<div class="chsm-good">Model is structurally valid.</div>`; return; }
    panel.innerHTML = findings.map((f) => `<button class="chsm-finding ${esc(f.severity)}" data-chsm-focus="${esc(f.target)}"><strong>${esc(f.severity.toUpperCase())}</strong><span>${esc(f.code)}</span><em>${esc(f.message)}</em></button>`).join("");
  }

  function renderSimulator() {
    const el = $("#chsmSimulator");
    if (!el) return;
    const events = state.machine.events.length ? state.machine.events : ["EVT"];
    el.innerHTML = `<div class="chsm-sim-current">Active state: <strong>${esc(state.simState)}</strong></div><div class="chsm-event-grid">${events.map((event) => `<button class="btn" data-chsm-event="${esc(event)}">${esc(event)}</button>`).join("")}</div><div class="chsm-sim-history" id="chsmSimHistory"></div>`;
  }

  function renderCodePreview() {
    const pre = $("#chsmCodePreview");
    const target = $("#chsmCodeTarget");
    if (!pre) return;
    if (target) state.codeTarget = target.value;
    const artifacts = buildArtifacts(state.machine);
    pre.textContent = artifacts[state.codeTarget]?.content || artifacts["c-source"].content;
  }

  function render() {
    state.machine = normalizeMachine(state.machine);
    renderStats();
    renderTree();
    renderCanvas();
    renderInspector();
    renderValidation();
    renderSimulator();
    renderCodePreview();
  }

  function addState(kind = "normal") {
    mutate(() => {
      const id = safeId(`state_${state.machine.states.length + 1}`, "state");
      state.machine.states.push({ id, name: `State ${state.machine.states.length + 1}`, type: kind, parent: "", entry: "", exit: "", do: "", notes: "", defer: [], x: 100 + state.machine.states.length * 34, y: 100 + state.machine.states.length * 26, width: kind === "composite" ? 240 : 150, height: kind === "composite" ? 180 : 72 });
      state.selectedKind = "state"; state.selectedId = id;
    });
  }
  function addTransition() {
    mutate(() => {
      const source = state.selectedKind === "state" ? state.selectedId : state.machine.initial;
      const target = state.machine.states.find((s) => s.id !== source)?.id || source;
      const id = safeId(`t_${state.machine.transitions.length + 1}`, "transition");
      state.machine.transitions.push({ id, source, target, event: "EVT", guard: "", action: "", internal: false, defer: false, notes: "" });
      state.selectedKind = "transition"; state.selectedId = id;
    });
  }
  function deleteSelected() {
    mutate(() => {
      if (state.selectedKind === "state") {
        const id = state.selectedId;
        if (state.machine.states.length <= 1) return;
        state.machine.states = state.machine.states.filter((s) => s.id !== id && s.parent !== id);
        state.machine.transitions = state.machine.transitions.filter((t) => t.source !== id && t.target !== id);
        if (state.machine.initial === id) state.machine.initial = state.machine.states[0].id;
        state.selectedId = state.machine.initial;
      } else {
        state.machine.transitions = state.machine.transitions.filter((t) => t.id !== state.selectedId);
        state.selectedKind = "state"; state.selectedId = state.machine.initial;
      }
    });
  }

  function updateSelectedProperty(prop, value, isCheckbox = false) {
    mutate(() => {
      const item = state.selectedKind === "transition" ? transitionById(state.selectedId) : stateById(state.selectedId);
      if (!item) return;
      if (isCheckbox) item[prop] = !!value;
      else if (["x", "y", "width", "height"].includes(prop)) item[prop] = Number(value) || 0;
      else if (["id", "parent", "source", "target", "entry", "exit", "do", "event", "guard", "action"].includes(prop)) item[prop] = prop === "event" ? safeId(value, "event").toUpperCase() : safeId(value, prop === "id" ? "item" : "hook");
      else item[prop] = value;
      if (prop === "id") {
        const oldId = state.selectedId;
        const newId = item.id;
        state.machine.states.forEach((s) => { if (s.parent === oldId) s.parent = newId; });
        state.machine.transitions.forEach((t) => { if (t.source === oldId) t.source = newId; if (t.target === oldId) t.target = newId; });
        if (state.machine.initial === oldId) state.machine.initial = newId;
        state.selectedId = newId;
      }
    });
  }

  function dispatchEvent(event) {
    const current = state.simState;
    const transition = state.machine.transitions.find((t) => expandedSources(state.machine, t).has(current) && t.event === event);
    const history = $("#chsmSimHistory");
    if (!transition) {
      if (history) history.innerHTML = `<div>Ignored ${esc(event)} from ${esc(current)}</div>` + history.innerHTML;
      return;
    }
    state.simState = transition.internal ? current : transition.target;
    if (history) history.innerHTML = `<div>${esc(current)} --${esc(event)}--> ${esc(state.simState)}</div>` + history.innerHTML;
    renderCanvas();
    renderSimulator();
  }

  function cEnum(prefix, value) { return `${prefix}_${safeId(value, prefix).toUpperCase()}`; }
  function cHeader(machine) {
    const name = safeId(machine.name, "sm");
    const guard = `${name.toUpperCase()}_H`;
    const stateEnum = machine.states.map((s) => `    ${cEnum(`${name}_STATE`, s.id)},`).join("\n");
    const eventEnum = machine.events.map((event) => `    ${cEnum(`${name}_EVT`, event)},`).join("\n");
    const hooks = machine.hooks.map((hook) => `${machine.transitions.some((t) => t.guard === hook) ? "bool" : "void"} ${hook}(void);`).join("\n") || "/* no user hooks */";
    return `#ifndef ${guard}\n#define ${guard}\n\n#include <stdbool.h>\n#include <stdint.h>\n\ntypedef enum {\n${stateEnum}\n} ${name}_state_t;\n\ntypedef enum {\n${eventEnum}\n} ${name}_event_t;\n\ntypedef struct {\n    ${name}_state_t state;\n} ${name}_t;\n\nvoid ${name}_init(${name}_t *ctx);\nbool ${name}_dispatch(${name}_t *ctx, ${name}_event_t event);\nconst char *${name}_state_name(${name}_state_t state);\n\n${hooks}\n\n#endif /* ${guard} */\n`;
  }
  function cSource(machine) {
    const name = safeId(machine.name, "sm");
    const caseBlocks = machine.states.map((s) => {
      const transitions = machine.transitions.filter((t) => expandedSources(machine, t).has(s.id));
      const inner = transitions.map((t) => `        if (event == ${cEnum(`${name}_EVT`, t.event)}${t.guard ? ` && ${t.guard}()` : ""}) {\n            ${t.action ? `${t.action}();\n            ` : ""}${t.internal ? "" : `ctx->state = ${cEnum(`${name}_STATE`, t.target)};\n            `}return true;\n        }`).join("\n");
      return `    case ${cEnum(`${name}_STATE`, s.id)}:\n${inner || "        break;"}\n        break;`;
    }).join("\n");
    const names = machine.states.map((s) => `    case ${cEnum(`${name}_STATE`, s.id)}: return \"${s.id}\";`).join("\n");
    return `#include \"${name}.h\"\n\nvoid ${name}_init(${name}_t *ctx)\n{\n    if (!ctx) return;\n    ctx->state = ${cEnum(`${name}_STATE`, machine.initial)};\n}\n\nbool ${name}_dispatch(${name}_t *ctx, ${name}_event_t event)\n{\n    if (!ctx) return false;\n    switch (ctx->state) {\n${caseBlocks}\n    default: break;\n    }\n    return false;\n}\n\nconst char *${name}_state_name(${name}_state_t state)\n{\n    switch (state) {\n${names}\n    default: return \"unknown\";\n    }\n}\n`;
  }
  function cHooks(machine) {
    return `#include <stdbool.h>\n\n${machine.hooks.map((hook) => {
      const isGuard = machine.transitions.some((t) => t.guard === hook);
      return `${isGuard ? "bool" : "void"} ${hook}(void)\n{\n${isGuard ? "    return true;" : "    /* TODO: implement hook. */"}\n}\n`;
    }).join("\n") || "/* no hooks generated */\n"}`;
  }
  function transitionRecords(machine) {
    return machine.transitions.map((transition) => Object.assign({}, transition, { sources: Array.from(expandedSources(machine, transition)).sort() }));
  }
  function pythonCode(machine) {
    return `class ${safeId(machine.name, "StateMachine")}:\n    TRANSITIONS = ${JSON.stringify(transitionRecords(machine), null, 4)}\n\n    def __init__(self):\n        self.state = ${JSON.stringify(machine.initial)}\n\n    def dispatch(self, event, hooks=None):\n        hooks = hooks or {}\n        for transition in self.TRANSITIONS:\n            if self.state not in transition.get("sources", [transition.get("source")]) or transition["event"] != event:\n                continue\n            guard = transition.get("guard")\n            if guard and not hooks.get(guard, lambda: True)():\n                continue\n            action = transition.get("action")\n            if action:\n                hooks.get(action, lambda: None)()\n            if not transition.get("internal"):\n                self.state = transition["target"]\n            return True\n        return False\n`;
  }
  function jsCode(machine) {
    return `export class ${safeId(machine.name, "StateMachine")} {\n  constructor(hooks = {}) {\n    this.state = ${JSON.stringify(machine.initial)};\n    this.hooks = hooks;\n    this.transitions = ${JSON.stringify(transitionRecords(machine), null, 2)};\n  }\n  dispatch(event) {\n    for (const transition of this.transitions) {\n      const sources = transition.sources || [transition.source];\n      if (!sources.includes(this.state) || transition.event !== event) continue;\n      if (transition.guard && this.hooks[transition.guard] && !this.hooks[transition.guard]()) continue;\n      if (transition.action && this.hooks[transition.action]) this.hooks[transition.action]();\n      if (!transition.internal) this.state = transition.target;\n      return true;\n    }\n    return false;\n  }\n}\n`;
  }
  function javaCode(machine) {
    const states = machine.states.map((s) => cEnum("STATE", s.id)).join(", ");
    const events = machine.events.map((event) => cEnum("EVT", event)).join(", ");
    const cases = transitionRecords(machine).map((t) => {
      const sourceChecks = t.sources.map((source) => `state == State.${cEnum("STATE", source)}`).join(" || ");
      return `        if ((${sourceChecks}) && event == Event.${cEnum("EVT", t.event)}) { state = State.${cEnum("STATE", t.target)}; return true; }`;
    }).join("\n");
    return `public final class ${safeId(machine.name, "StateMachine")} {\n    public enum State { ${states} }\n    public enum Event { ${events} }\n    private State state = State.${cEnum("STATE", machine.initial)};\n    public boolean dispatch(Event event) {\n${cases}\n        return false;\n    }\n}\n`;
  }
  function arduinoCode(machine) {
    const name = safeId(machine.name, "sm");
    const event = machine.events[0] || "EVT";
    return `#include <Arduino.h>\n#include \"${name}.h\"\n\n${name}_t machine;\n\nvoid setup() {\n  Serial.begin(115200);\n  ${name}_init(&machine);\n}\n\nvoid loop() {\n  if (Serial.available()) {\n    if ((char)Serial.read() == 'n') {\n      ${name}_dispatch(&machine, ${cEnum(`${name}_EVT`, event)});\n      Serial.println(${name}_state_name(machine.state));\n    }\n  }\n}\n`;
  }
  function hasHierarchy(machine) { return machine.states.some((item) => item.parent); }
  function hasInitialTransitions(machine) { return machine.states.some((item) => machine.states.some((child) => child.parent === item.id)); }
  function zephyrState(name, value) { return cEnum(`${name}_ZEPHYR_STATE`, value); }
  function zephyrEvent(name, value) { return cEnum(`${name}_ZEPHYR_EVT`, value); }
  function zephyrSmfHeader(machine) {
    const name = safeId(machine.name, "sm");
    const events = machine.events.map((event) => `    ${zephyrEvent(name, event)},`).join("\n");
    const guards = new Set(machine.transitions.map((t) => t.guard).filter(Boolean));
    const hooks = machine.hooks.map((hook) => `${guards.has(hook) ? "bool" : "void"} ${hook}(void);`).join("\n") || "/* no user hooks */";
    return `#ifndef ${name.toUpperCase()}_ZEPHYR_SMF_H\n#define ${name.toUpperCase()}_ZEPHYR_SMF_H\n\n#include <stdbool.h>\n#include <stdint.h>\n#include <zephyr/smf.h>\n\ntypedef enum {\n${events}\n} ${name}_zephyr_event_t;\n\ntypedef struct {\n    struct smf_ctx ctx;\n    ${name}_zephyr_event_t event;\n} ${name}_zephyr_t;\n\nvoid ${name}_zephyr_init(${name}_zephyr_t *obj);\nint32_t ${name}_zephyr_dispatch(${name}_zephyr_t *obj, ${name}_zephyr_event_t event);\nconst char *${name}_zephyr_state_name(const ${name}_zephyr_t *obj);\n\n${hooks}\n\n#endif\n`;
  }
  function zephyrSmfSource(machine) {
    const name = safeId(machine.name, "sm");
    const enumStates = machine.states.map((item) => `    ${zephyrState(name, item.id)},`).join("\n");
    const declarations = `static const struct smf_state ${name}_states[];`;
    const childByParent = new Map();
    machine.states.forEach((item) => { if (!childByParent.has(item.parent || "")) childByParent.set(item.parent || "", []); childByParent.get(item.parent || "").push(item.id); });
    const fns = machine.states.map((item) => {
      const transitions = machine.transitions.filter((t) => t.source === item.id);
      const runCases = transitions.map((t) => `    case ${zephyrEvent(name, t.event)}:\n${t.guard ? `        if (!${t.guard}()) return SMF_EVENT_HANDLED;\n` : ""}${t.action ? `        ${t.action}();\n` : ""}${t.internal ? "" : `        smf_set_state(SMF_CTX(machine), &${name}_states[${zephyrState(name, t.target)}]);\n`}        return SMF_EVENT_HANDLED;`).join("\n");
      return `static void ${name}_${item.id}_entry(void *obj) { ARG_UNUSED(obj);${item.entry ? ` ${item.entry}();` : ""} }\nstatic void ${name}_${item.id}_exit(void *obj) { ARG_UNUSED(obj);${item.exit ? ` ${item.exit}();` : ""} }\nstatic enum smf_state_result ${name}_${item.id}_run(void *obj)\n{\n    ${name}_zephyr_t *machine = (${name}_zephyr_t *)obj;\n${item.do ? `    ${item.do}();\n` : ""}    switch (machine->event) {\n${runCases}\n    default: break;\n    }\n    return ${item.parent ? "SMF_EVENT_PROPAGATE" : "SMF_EVENT_HANDLED"};\n}\n`;
    }).join("\n");
    const table = machine.states.map((item) => {
      const parent = item.parent ? `&${name}_states[${zephyrState(name, item.parent)}]` : "NULL";
      const initial = (childByParent.get(item.id) || [])[0];
      return `    [${zephyrState(name, item.id)}] = SMF_CREATE_STATE(${name}_${item.id}_entry, ${name}_${item.id}_run, ${name}_${item.id}_exit, ${parent}, ${initial ? `&${name}_states[${zephyrState(name, initial)}]` : "NULL"}),`;
    }).join("\n");
    return `#include "${name}_smf.h"\n#include <stddef.h>\n#include <zephyr/sys/util.h>\n\nenum ${name}_zephyr_state_id {\n${enumStates}\n};\n\n${declarations}\n\n${fns}\nstatic const struct smf_state ${name}_states[] = {\n${table}\n};\n\nvoid ${name}_zephyr_init(${name}_zephyr_t *obj)\n{\n    if (obj == NULL) return;\n    obj->event = 0;\n    smf_set_initial(SMF_CTX(obj), &${name}_states[${zephyrState(name, machine.initial)}]);\n}\n\nint32_t ${name}_zephyr_dispatch(${name}_zephyr_t *obj, ${name}_zephyr_event_t event)\n{\n    if (obj == NULL) return -1;\n    obj->event = event;\n    return smf_run_state(SMF_CTX(obj));\n}\n`;
  }
  function zephyrPrjConf(machine) {
    return [`CONFIG_SMF=y`, `CONFIG_LOG=y`, `CONFIG_MAIN_STACK_SIZE=2048`, hasHierarchy(machine) ? `CONFIG_SMF_ANCESTOR_SUPPORT=y` : ``, hasInitialTransitions(machine) ? `CONFIG_SMF_INITIAL_TRANSITION=y` : ``].filter(Boolean).join("\n") + "\n";
  }
  function bitsForCount(count) { return Math.max(1, Math.ceil(Math.log2(Math.max(1, count)))); }
  function hdlGuards(machine) { return Array.from(new Set(machine.transitions.map((t) => t.guard).filter(Boolean))).sort(); }
  function hdlOutputs(machine) { const guards = new Set(hdlGuards(machine)); return machine.hooks.filter((hook) => !guards.has(hook)).sort(); }
  function hdlRecords(machine) { return transitionRecords(machine).flatMap((transition) => transition.sources.map((source) => Object.assign({}, transition, { source }))); }
  function systemVerilog(machine) {
    const name = safeId(machine.name, "sm");
    const sb = bitsForCount(machine.states.length);
    const eb = bitsForCount(machine.events.length || 1);
    const guards = hdlGuards(machine);
    const outputs = hdlOutputs(machine);
    const stateEnum = machine.states.map((st, i) => `    SV_STATE_${safeId(st.id, "state").toUpperCase()} = ${sb}'d${i}`).join(",\n");
    const eventEnum = (machine.events.length ? machine.events : ["EVT"]).map((ev, i) => `    SV_EVT_${safeId(ev, "event").toUpperCase()} = ${eb}'d${i}`).join(",\n");
    const ports = [`    input  logic clk`, `    input  logic rst_n`, `    input  logic event_valid`, `    input  event_t event`, ...guards.map((g) => `    input  logic guard_${g}`), ...outputs.map((o) => `    output logic pulse_${o}`), `    output state_t state`].join(",\n");
    const clear = outputs.map((o) => `        pulse_${o} = 1'b0;`).join("\n") || "        // no hook pulses";
    const stateById = Object.fromEntries(machine.states.map((s) => [s.id, s]));
    const cases = machine.states.map((st) => {
      const records = hdlRecords(machine).filter((t) => t.source === st.id);
      if (!records.length) return "";
      return `            SV_STATE_${safeId(st.id, "state").toUpperCase()}: begin\n${records.map((t) => {
        let cond = `event == SV_EVT_${safeId(t.event, "event").toUpperCase()}`;
        if (t.guard) cond += ` && guard_${t.guard}`;
        const target = stateById[t.target] || {};
        return `                if (${cond}) begin\n${t.action && outputs.includes(t.action) ? `                    pulse_${t.action} = 1'b1;\n` : ""}${!t.internal && st.exit && outputs.includes(st.exit) ? `                    pulse_${st.exit} = 1'b1;\n` : ""}${!t.internal && target.entry && outputs.includes(target.entry) ? `                    pulse_${target.entry} = 1'b1;\n` : ""}${t.internal ? "" : `                    next_state = SV_STATE_${safeId(t.target, "state").toUpperCase()};\n`}                end`;
      }).join("\n")}\n            end`;
    }).filter(Boolean).join("\n");
    return `package ${name}_fsm_pkg;\n  typedef enum logic [${sb - 1}:0] {\n${stateEnum}\n  } state_t;\n  typedef enum logic [${eb - 1}:0] {\n${eventEnum}\n  } event_t;\nendpackage\n\nmodule ${name}_fsm import ${name}_fsm_pkg::*; (\n${ports}\n);\n    state_t next_state;\n    always_comb begin\n        next_state = state;\n${clear}\n        if (event_valid) begin\n            unique case (state)\n${cases || "            default: begin end"}\n            default: begin end\n            endcase\n        end\n    end\n    always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) state <= SV_STATE_${safeId(machine.initial, "state").toUpperCase()};\n        else state <= next_state;\n    end\nendmodule\n`;
  }
  function verilogCode(machine) {
    const name = safeId(machine.name, "sm");
    const sb = bitsForCount(machine.states.length);
    const eb = bitsForCount(machine.events.length || 1);
    const guards = hdlGuards(machine);
    const outputs = hdlOutputs(machine);
    const ports = [
      `    input wire clk`,
      `    input wire rst_n`,
      `    input wire event_valid`,
      `    input wire [${eb - 1}:0] event`,
      `    output reg [${sb - 1}:0] state`,
      ...guards.map((g) => `    input wire guard_${g}`),
      ...outputs.map((o) => `    output reg pulse_${o}`),
    ].join(",\n");
    const stateParams = machine.states.map((st, i) => `localparam [${sb - 1}:0] V_STATE_${safeId(st.id, "state").toUpperCase()} = ${sb}'d${i};`).join("\n");
    const eventParams = (machine.events.length ? machine.events : ["EVT"]).map((ev, i) => `localparam [${eb - 1}:0] V_EVT_${safeId(ev, "event").toUpperCase()} = ${eb}'d${i};`).join("\n");
    const clear = outputs.map((o) => `    pulse_${o} = 1'b0;`).join("\n") || "    // no hook pulses";
    const stateById = Object.fromEntries(machine.states.map((st) => [st.id, st]));
    const cases = machine.states.map((st) => {
      const records = hdlRecords(machine).filter((t) => t.source === st.id);
      if (!records.length) return "";
      const body = records.map((t) => {
        let cond = `event == V_EVT_${safeId(t.event, "event").toUpperCase()}`;
        if (t.guard) cond += ` && guard_${t.guard}`;
        const target = stateById[t.target] || {};
        return `                if (${cond}) begin\n${t.action && outputs.includes(t.action) ? `                    pulse_${t.action} = 1'b1;\n` : ""}${!t.internal && st.exit && outputs.includes(st.exit) ? `                    pulse_${st.exit} = 1'b1;\n` : ""}${!t.internal && target.entry && outputs.includes(target.entry) ? `                    pulse_${target.entry} = 1'b1;\n` : ""}${t.internal ? "" : `                    next_state = V_STATE_${safeId(t.target, "state").toUpperCase()};\n`}                end`;
      }).join("\n");
      return `            V_STATE_${safeId(st.id, "state").toUpperCase()}: begin\n${body}\n            end`;
    }).filter(Boolean).join("\n");
    return `module ${name}_fsm(\n${ports}\n);\n\n${stateParams}\n${eventParams}\n\nreg [${sb - 1}:0] next_state;\n\nalways @* begin\n    next_state = state;\n${clear}\n    if (event_valid) begin\n        case (state)\n${cases || "            default: begin end"}\n            default: begin end\n        endcase\n    end\nend\n\nalways @(posedge clk or negedge rst_n) begin\n    if (!rst_n) state <= V_STATE_${safeId(machine.initial, "state").toUpperCase()};\n    else state <= next_state;\nend\n\nendmodule\n`;
  }
  function vhdlCode(machine) {
    const name = safeId(machine.name, "sm");
    const sb = bitsForCount(machine.states.length);
    const eb = bitsForCount(machine.events.length || 1);
    const guards = hdlGuards(machine);
    const outputs = hdlOutputs(machine);
    const bin = (value, width) => value.toString(2).padStart(width, "0");
    const ports = [
      `        clk : in std_logic`,
      `        rst_n : in std_logic`,
      `        event_valid : in std_logic`,
      `        event : in std_logic_vector(${eb - 1} downto 0)`,
      `        state_out : out std_logic_vector(${sb - 1} downto 0)`,
      ...guards.map((g) => `        guard_${g} : in std_logic`),
      ...outputs.map((o) => `        pulse_${o} : out std_logic`),
    ].join(";\n");
    const constants = [
      ...machine.states.map((st, i) => `    constant VHDL_STATE_${safeId(st.id, "state").toUpperCase()} : std_logic_vector(${sb - 1} downto 0) := "${bin(i, sb)}";`),
      ...(machine.events.length ? machine.events : ["EVT"]).map((ev, i) => `    constant VHDL_EVT_${safeId(ev, "event").toUpperCase()} : std_logic_vector(${eb - 1} downto 0) := "${bin(i, eb)}";`),
    ].join("\n");
    const clear = outputs.map((o) => `        pulse_${o} <= '0';`).join("\n") || "        -- no hook pulses";
    const stateById = Object.fromEntries(machine.states.map((st) => [st.id, st]));
    const cases = machine.states.map((st) => {
      const records = hdlRecords(machine).filter((t) => t.source === st.id);
      if (!records.length) return "";
      const body = records.map((t) => {
        let cond = `event = VHDL_EVT_${safeId(t.event, "event").toUpperCase()}`;
        if (t.guard) cond += ` and guard_${t.guard} = '1'`;
        const target = stateById[t.target] || {};
        return `                if ${cond} then\n${t.action && outputs.includes(t.action) ? `                    pulse_${t.action} <= '1';\n` : ""}${!t.internal && st.exit && outputs.includes(st.exit) ? `                    pulse_${st.exit} <= '1';\n` : ""}${!t.internal && target.entry && outputs.includes(target.entry) ? `                    pulse_${target.entry} <= '1';\n` : ""}${t.internal ? "" : `                    next_state <= VHDL_STATE_${safeId(t.target, "state").toUpperCase()};\n`}                end if;`;
      }).join("\n");
      return `            when VHDL_STATE_${safeId(st.id, "state").toUpperCase()} =>\n${body}`;
    }).filter(Boolean).join("\n");
    return `library ieee;\nuse ieee.std_logic_1164.all;\nuse ieee.numeric_std.all;\n\nentity ${name}_fsm is\n    port (\n${ports}\n    );\nend entity;\n\narchitecture rtl of ${name}_fsm is\n${constants}\n    signal state_reg : std_logic_vector(${sb - 1} downto 0) := VHDL_STATE_${safeId(machine.initial, "state").toUpperCase()};\n    signal next_state : std_logic_vector(${sb - 1} downto 0);\nbegin\n    state_out <= state_reg;\n\n    process(all)\n    begin\n        next_state <= state_reg;\n${clear}\n        if event_valid = '1' then\n            case state_reg is\n${cases || "            when others => null;"}\n            when others => null;\n            end case;\n        end if;\n    end process;\n\n    process(clk, rst_n)\n    begin\n        if rst_n = '0' then\n            state_reg <= VHDL_STATE_${safeId(machine.initial, "state").toUpperCase()};\n        elsif rising_edge(clk) then\n            state_reg <= next_state;\n        end if;\n    end process;\nend architecture;\n`;
  }
  function hdlReadme(machine) { return `# HDL export\n\nGenerated SystemVerilog, Verilog, and VHDL FSM views for ${machine.name}.\n`; }
  function mermaid(machine) {
    return [`stateDiagram-v2`, `    [*] --> ${machine.initial}`, ...machine.transitions.map((t) => `    ${t.source} --> ${t.target}: ${t.event}${t.guard ? ` [${t.guard}]` : ""}${t.action ? ` / ${t.action}` : ""}`)].join("\n") + "\n";
  }
  function plantuml(machine) {
    return [`@startuml`, `title ${machine.displayName}`, `[*] --> ${machine.initial}`, ...machine.transitions.map((t) => `${t.source} --> ${t.target} : ${t.event}${t.guard ? ` [${t.guard}]` : ""}${t.action ? ` / ${t.action}` : ""}`), `@enduml`].join("\n") + "\n";
  }
  function dot(machine) {
    return [`digraph ${safeId(machine.name, "sm")} {`, `  rankdir=LR;`, `  __start [shape=point];`, `  __start -> ${machine.initial};`, ...machine.states.map((s) => `  ${s.id} [label="${s.name}"];`), ...machine.transitions.map((t) => `  ${t.source} -> ${t.target} [label="${t.event}"];`), `}`].join("\n") + "\n";
  }
  function validationReport(machine, findings) {
    return `# CHSM Validation Report\n\nMachine: \`${machine.name}\`\n\n${findings.length ? `| Severity | Code | Target | Message |\n|---|---|---|---|\n${findings.map((f) => `| ${f.severity} | ${f.code} | \`${f.target}\` | ${f.message} |`).join("\n")}` : "No validation findings."}\n\n## Coverage\n\n- States: ${machine.states.length}\n- Transitions: ${machine.transitions.length}\n- Events: ${machine.events.length}\n- Hooks: ${machine.hooks.length}\n`;
  }
  function buildArtifacts(machineInput = state.machine) {
    const machine = normalizeMachine(machineInput);
    const name = safeId(machine.name, "sm");
    const findings = validateMachine(machine);
    const artifacts = {
      "model-json": { path: "chsm/model.chsm.json", label: "Model JSON", content: JSON.stringify(machine, null, 2) + "\n" },
      "c-header": { path: `chsm/${name}.h`, label: "C header", content: cHeader(machine) },
      "c-source": { path: `chsm/${name}.c`, label: "C source", content: cSource(machine) },
      "c-hooks": { path: `chsm/${name}_hooks.template.c`, label: "C hooks", content: cHooks(machine) },
      "arduino": { path: `chsm/${name}.ino`, label: "Arduino sketch", content: arduinoCode(machine) },
      "zephyr-smf-h": { path: `chsm/zephyr/src/${name}_smf.h`, label: "Zephyr SMF header", content: zephyrSmfHeader(machine) },
      "zephyr-smf-c": { path: `chsm/zephyr/src/${name}_smf.c`, label: "Zephyr SMF source", content: zephyrSmfSource(machine) },
      "zephyr-prj-conf": { path: "chsm/zephyr/prj.conf", label: "Zephyr prj.conf", content: zephyrPrjConf(machine) },
      "systemverilog": { path: `chsm/hdl/systemverilog/${name}_fsm.sv`, label: "SystemVerilog", content: systemVerilog(machine) },
      "verilog": { path: `chsm/hdl/verilog/${name}_fsm.v`, label: "Verilog", content: verilogCode(machine) },
      "vhdl": { path: `chsm/hdl/vhdl/${name}_fsm.vhd`, label: "VHDL", content: vhdlCode(machine) },
      "hdl-readme": { path: "chsm/hdl/README.md", label: "HDL README", content: hdlReadme(machine) },
      "python": { path: `chsm/${name}.py`, label: "Python", content: pythonCode(machine) },
      "javascript": { path: `chsm/${name}.js`, label: "JavaScript", content: jsCode(machine) },
      "java": { path: `chsm/${safeId(machine.name, "StateMachine")}.java`, label: "Java", content: javaCode(machine) },
      "mermaid": { path: "chsm/state_machine.mmd", label: "Mermaid", content: mermaid(machine) },
      "plantuml": { path: "chsm/state_machine.puml", label: "PlantUML", content: plantuml(machine) },
      "dot": { path: "chsm/state_machine.dot", label: "Graphviz DOT", content: dot(machine) },
      "validation": { path: "chsm/validation_report.md", label: "Validation", content: validationReport(machine, findings) },
    };
    return artifacts;
  }

  async function generateOutputs() {
    let artifacts = buildArtifacts();
    try {
      const response = await fetch("/api/chsm/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ machine: state.machine }) });
      if (response.ok) {
        const data = await response.json();
        if (data && data.artifacts) {
          artifacts = Object.fromEntries(Object.entries(data.artifacts).map(([path, content]) => [path.replace(/^chsm\//, "").replace(/\W+/g, "-").replace(/^-+|-+$/g, "") || path, { path, label: path, content }]));
        }
      }
    } catch (_) {
      // Offline/static mode uses the browser generator.
    }
    if (typeof generatedFragments !== "undefined") {
      generatedFragments.chsm = { files: Object.fromEntries(Object.values(artifacts).map((item) => [item.path, item.content])) };
      if (typeof refreshGeneratedOutputs === "function") refreshGeneratedOutputs();
      if (typeof showOutput === "function") showOutput("files");
    }
    if (typeof toast === "function") toast(`Generated ${Object.keys(artifacts).length} CHSM files`);
    renderCodePreview();
  }

  function importModelText(text) {
    let model;
    try {
      model = JSON.parse(text);
    } catch (_) {
      model = parseLooseText(text);
    }
    mutate(() => {
      state.machine = normalizeMachine(model);
      state.selectedKind = "state";
      state.selectedId = state.machine.initial;
      state.simState = state.machine.initial;
    });
  }
  function parseLooseText(text) {
    const states = [];
    const transitions = [];
    String(text || "").split(/\r?\n/).forEach((line, index) => {
      const clean = line.trim();
      if (!clean || clean.startsWith("#")) return;
      const trans = clean.match(/^([A-Za-z0-9_ .-]+)\s*[-=]+>\s*([A-Za-z0-9_ .-]+)\s*:?\s*([A-Za-z0-9_]+)?/);
      if (trans) {
        const source = safeId(trans[1], "state");
        const target = safeId(trans[2], "state");
        if (!states.some((s) => s.id === source)) states.push({ id: source, name: trans[1].trim(), x: 120, y: 120 + states.length * 90 });
        if (!states.some((s) => s.id === target)) states.push({ id: target, name: trans[2].trim(), x: 420, y: 120 + states.length * 40 });
        transitions.push({ id: `t_${index}`, source, target, event: safeId(trans[3] || "EVT", "event").toUpperCase() });
      } else {
        const id = safeId(clean, "state");
        states.push({ id, name: clean, x: 100 + states.length * 70, y: 120 + states.length * 40 });
      }
    });
    return { name: "ImportedStateMachine", initial: states[0]?.id, states, transitions };
  }

  function bindEvents() {
    const root = $("[data-app-content='state-machine']");
    if (!root || root.dataset.chsmBound) return;
    root.dataset.chsmBound = "true";
    root.addEventListener("click", (event) => {
      const stateBtn = event.target.closest("[data-chsm-select-state]");
      const transBtn = event.target.closest("[data-chsm-select-transition]");
      const simBtn = event.target.closest("[data-chsm-event]");
      const focusBtn = event.target.closest("[data-chsm-focus]");
      if (stateBtn) { state.selectedKind = "state"; state.selectedId = stateBtn.dataset.chsmSelectState; render(); return; }
      if (transBtn) { state.selectedKind = "transition"; state.selectedId = transBtn.dataset.chsmSelectTransition; render(); return; }
      if (simBtn) { dispatchEvent(simBtn.dataset.chsmEvent); return; }
      if (focusBtn) { const id = focusBtn.dataset.chsmFocus; const st = stateById(id); const tr = transitionById(id); if (st) { state.selectedKind = "state"; state.selectedId = id; } else if (tr) { state.selectedKind = "transition"; state.selectedId = id; } render(); }
    });
    root.addEventListener("change", (event) => {
      const input = event.target.closest("[data-chsm-prop]");
      if (input) updateSelectedProperty(input.dataset.chsmProp, input.type === "checkbox" ? input.checked : input.value, input.type === "checkbox");
    });
    root.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") { event.preventDefault(); undo(); }
      if ((event.ctrlKey || event.metaKey) && (event.key.toLowerCase() === "y" || (event.shiftKey && event.key.toLowerCase() === "z"))) { event.preventDefault(); redo(); }
      if (event.key === "Delete" || event.key === "Backspace") { if (document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") deleteSelected(); }
    });
    $("#chsmBtnAddState")?.addEventListener("click", () => addState("normal"));
    $("#chsmBtnAddComposite")?.addEventListener("click", () => addState("composite"));
    $("#chsmBtnAddTransition")?.addEventListener("click", addTransition);
    $("#chsmBtnSample")?.addEventListener("click", () => mutate(() => { state.machine = sampleMachine(); state.selectedKind = "state"; state.selectedId = state.machine.initial; state.simState = state.machine.initial; }));
    $("#chsmBtnUndo")?.addEventListener("click", undo);
    $("#chsmBtnRedo")?.addEventListener("click", redo);
    $("#chsmBtnGenerate")?.addEventListener("click", () => void generateOutputs());
    $("#chsmCodeTarget")?.addEventListener("change", renderCodePreview);
    $("#chsmSearch")?.addEventListener("input", renderTree);
    $("#chsmBtnSetInitial")?.addEventListener("click", () => mutate(() => { if (state.selectedKind === "state") { state.machine.initial = state.selectedId; state.simState = state.selectedId; } }));
    $("#chsmBtnDeleteSelected")?.addEventListener("click", deleteSelected);
    $("#chsmBtnImport")?.addEventListener("click", () => $("#chsmImportFile")?.click());
    $("#chsmImportFile")?.addEventListener("change", async (event) => {
      const file = event.target.files && event.target.files[0];
      if (!file) return;
      importModelText(await file.text());
      event.target.value = "";
    });
    $("#chsmBtnImportPaste")?.addEventListener("click", () => {
      const text = prompt("Paste CHSM JSON or simple 'state -> state : EVENT' lines");
      if (text) importModelText(text);
    });
  }

  function serialize() { return clone(state.machine); }
  function restore(saved) {
    if (saved) {
      state.machine = normalizeMachine(saved);
      state.selectedKind = "state";
      state.selectedId = state.machine.initial;
      state.simState = state.machine.initial;
      persist();
      render();
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    loadPersisted();
    bindEvents();
    render();
  });

  window.ChsmEditor = { render, validateMachine, normalizeMachine, sampleMachine, buildArtifacts, generateOutputs, serialize, restore };
  window.chsmSerializeState = serialize;
  window.chsmRestoreState = restore;
})();
