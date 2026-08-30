(function () {
  "use strict";

  const root = () => document.getElementById("canopenEditorRoot");
  const $ = (id) => document.getElementById(id);
  const api = async (url, body) => {
    const response = await fetch(url, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const json = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(json.error || response.statusText);
    return json;
  };
  const clamp = (value, min, max, fallback) => {
    const n = Number.parseInt(String(value ?? ""), 0);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  };
  const hex = (value, width = 4) => `0x${Number(value || 0).toString(16).toUpperCase().padStart(width, "0")}`;

  const defaultProject = () => ({
    name: "Pin Configurator CANopen Node",
    device: {
      profile: "custom",
      device_name: "Pin Configurator CANopen Node",
      node_id: 1,
      bitrate: 500000,
      vendor_name: "CodeLayer",
      vendor_number: "0x00000000",
      product_number: "0x00000001",
      revision_number: "0x00000001",
      serial_number: "0x00000000",
      heartbeat_ms: 1000,
      sync_period_us: 0,
    },
    entries: [
      { index: "0x2000", subindex: 0, name: "Control command", data_type: "UNSIGNED16", access: "rw", default: "0x0000", pdo_mapping: "rpdo", description: "Example command word from controller." },
      { index: "0x2001", subindex: 0, name: "Status word", data_type: "UNSIGNED16", access: "ro", default: "0x0000", pdo_mapping: "tpdo", description: "Example status word from node." },
      { index: "0x2002", subindex: 0, name: "Target value", data_type: "INTEGER32", access: "rw", default: "0", pdo_mapping: "rpdo", description: "Example target setpoint." },
      { index: "0x2003", subindex: 0, name: "Actual value", data_type: "INTEGER32", access: "ro", default: "0", pdo_mapping: "tpdo", description: "Example actual feedback." },
    ],
    pdos: [
      { direction: "rx", number: 1, name: "RPDO1 commands", enabled: true, cob_id: "0x00000201", transmission_type: 255, event_timer_ms: 0, inhibit_time_100us: 0, mappings: [{ index: "0x2000", subindex: 0, bit_length: 16 }, { index: "0x2002", subindex: 0, bit_length: 32 }] },
      { direction: "tx", number: 1, name: "TPDO1 status", enabled: true, cob_id: "0x00000181", transmission_type: 254, event_timer_ms: 100, inhibit_time_100us: 0, mappings: [{ index: "0x2001", subindex: 0, bit_length: 16 }, { index: "0x2003", subindex: 0, bit_length: 32 }] },
    ],
  });

  const state = {
    capabilities: null,
    project: defaultProject(),
    normalized: null,
    selectedKey: "2000:00",
    range: "all",
    artifacts: {},
    initialized: false,
  };

  function collectDeviceFields() {
    state.project.name = $("canName")?.value || state.project.name;
    state.project.device = state.project.device || {};
    state.project.device.device_name = $("canDeviceName")?.value || state.project.name;
    state.project.device.profile = $("canProfile")?.value || "custom";
    state.project.device.node_id = clamp($("canNodeId")?.value, 1, 127, 1);
    state.project.device.bitrate = clamp($("canBitrate")?.value, 10000, 1000000, 500000);
    state.project.device.vendor_name = $("canVendorName")?.value || "CodeLayer";
    state.project.device.vendor_number = $("canVendorNumber")?.value || "0x00000000";
    state.project.device.product_number = $("canProductNumber")?.value || "0x00000001";
    state.project.device.revision_number = $("canRevisionNumber")?.value || "0x00000001";
    state.project.device.serial_number = $("canSerialNumber")?.value || "0x00000000";
    state.project.device.heartbeat_ms = clamp($("canHeartbeat")?.value, 0, 60000, 1000);
    state.project.device.sync_period_us = clamp($("canSyncPeriod")?.value, 0, 60000000, 0);
  }

  function hydrateDeviceFields(project) {
    const device = project.device || {};
    const set = (id, value) => { const el = $(id); if (el) el.value = value ?? ""; };
    set("canName", project.name || "");
    set("canDeviceName", device.name || device.device_name || project.name || "");
    set("canProfile", device.profile || "custom");
    set("canNodeId", device.node_id ?? 1);
    set("canBitrate", device.bitrate ?? 500000);
    set("canVendorName", device.vendor_name || "CodeLayer");
    set("canVendorNumber", device.vendor_number !== undefined ? hex(device.vendor_number, 8) : "0x00000000");
    set("canProductNumber", device.product_number !== undefined ? hex(device.product_number, 8) : "0x00000001");
    set("canRevisionNumber", device.revision_number !== undefined ? hex(device.revision_number, 8) : "0x00000001");
    set("canSerialNumber", device.serial_number !== undefined ? hex(device.serial_number, 8) : "0x00000000");
    set("canHeartbeat", device.heartbeat_ms ?? 1000);
    set("canSyncPeriod", device.sync_period_us ?? 0);
  }

  async function normalize() {
    collectDeviceFields();
    try {
      const response = await api("/api/canopen/validate", state.project);
      state.normalized = response.project;
      state.project = response.project;
      renderAll();
    } catch (error) {
      renderValidation({ errors: [error.message], warnings: [] });
    }
  }

  function visibleEntries() {
    const project = state.normalized || state.project;
    const entries = Array.isArray(project.entries) ? project.entries : [];
    const q = ($("canSearch")?.value || "").trim().toLowerCase();
    return entries.filter((entry) => {
      const inRange = state.range === "all" || entry.group === state.range;
      const text = `${entry.key || ""} ${entry.name || ""} ${entry.data_type || ""} ${entry.access || ""}`.toLowerCase();
      return inRange && (!q || text.includes(q));
    });
  }

  function renderRanges() {
    const host = $("canRanges");
    if (!host) return;
    const ranges = [{ id: "all", name: "All OD ranges", start: 0x0000, end: 0xFFFF }, ...((state.capabilities && state.capabilities.object_ranges) || [])];
    host.innerHTML = ranges.map((range) => `<button class="can-range-chip ${state.range === range.id ? "active" : ""}" type="button" data-can-range="${range.id}"><strong>${range.name}</strong><br><span class="can-muted">${hex(range.start)}-${hex(range.end)}</span></button>`).join("");
    host.querySelectorAll("[data-can-range]").forEach((button) => button.addEventListener("click", () => {
      state.range = button.dataset.canRange || "all";
      renderAll();
    }));
  }

  function pdoClass(value) {
    if (value === "rpdo") return "rpdo";
    if (value === "tpdo") return "tpdo";
    if (value === "both") return "both";
    return "";
  }

  function renderTable() {
    const body = $("canOdBody");
    if (!body) return;
    const rows = visibleEntries();
    body.innerHTML = rows.map((entry) => `<tr class="${entry.key === state.selectedKey ? "selected" : ""}" data-can-key="${entry.key}">
      <td><code>${entry.index_hex || hex(entry.index)}</code><br><span class="can-muted">sub ${entry.subindex_hex || hex(entry.subindex, 2)}</span></td>
      <td><strong>${escapeHtml(entry.name || "")}</strong><br><span class="can-muted">${escapeHtml(entry.description || "")}</span></td>
      <td>${entry.object_type || "VAR"}</td>
      <td>${entry.data_type || "UNSIGNED32"}<br><span class="can-muted">${entry.bit_length || entry.storage_bits || 0} bit</span></td>
      <td>${entry.access || "rw"}</td>
      <td><span class="can-pill ${pdoClass(entry.pdo_mapping)}">${entry.pdo_mapping || "none"}</span></td>
      <td><code>${escapeHtml(String(entry.default ?? ""))}</code></td>
    </tr>`).join("") || `<tr><td colspan="7"><span class="can-muted">No objects match this filter.</span></td></tr>`;
    body.querySelectorAll("[data-can-key]").forEach((row) => row.addEventListener("click", () => {
      state.selectedKey = row.dataset.canKey || state.selectedKey;
      renderTable();
      renderEntryEditor();
    }));
  }

  function selectedEntry() {
    const project = state.normalized || state.project;
    return (project.entries || []).find((entry) => entry.key === state.selectedKey) || (project.entries || [])[0];
  }

  function renderEntryEditor() {
    const host = $("canEntryEditor");
    if (!host) return;
    const entry = selectedEntry();
    const caps = state.capabilities || {};
    if (!entry) {
      host.innerHTML = `<span class="can-muted">Select an object dictionary entry to edit it.</span>`;
      return;
    }
    const dataTypes = Object.keys(caps.data_types || { UNSIGNED32: {} });
    const access = caps.access_types || ["ro", "rw", "wo", "const"];
    const mappings = caps.pdo_mapping || ["none", "rpdo", "tpdo", "both"];
    host.innerHTML = `<div class="can-editor-grid">
      <div class="can-field"><label>Index</label><input id="canEditIndex" value="${entry.index_hex || hex(entry.index)}"></div>
      <div class="can-field"><label>Sub</label><input id="canEditSub" value="${entry.subindex}"></div>
      <div class="can-field wide"><label>Name</label><input id="canEditName" value="${escapeAttr(entry.name || "")}"></div>
      <div class="can-field"><label>Data type</label><select id="canEditType">${dataTypes.map((item) => `<option value="${item}" ${item === entry.data_type ? "selected" : ""}>${item}</option>`).join("")}</select></div>
      <div class="can-field"><label>Access</label><select id="canEditAccess">${access.map((item) => `<option value="${item}" ${item === entry.access ? "selected" : ""}>${item}</option>`).join("")}</select></div>
      <div class="can-field"><label>PDO</label><select id="canEditPdo">${mappings.map((item) => `<option value="${item}" ${item === entry.pdo_mapping ? "selected" : ""}>${item}</option>`).join("")}</select></div>
      <div class="can-field"><label>Default</label><input id="canEditDefault" value="${escapeAttr(String(entry.default ?? ""))}"></div>
      <div class="can-field full"><label>Description</label><textarea id="canEditDescription" rows="3">${escapeHtml(entry.description || "")}</textarea></div>
    </div>
    <div class="can-actions"><button class="btn" id="canSaveEntry" type="button">Apply Object Change</button><button class="btn" id="canDeleteEntry" type="button">Delete Object</button></div>`;
    $("canSaveEntry")?.addEventListener("click", saveEntry);
    $("canDeleteEntry")?.addEventListener("click", deleteEntry);
  }

  async function saveEntry() {
    const entry = selectedEntry();
    if (!entry) return;
    const replacement = {
      index: $("canEditIndex")?.value || entry.index_hex,
      subindex: clamp($("canEditSub")?.value, 0, 255, entry.subindex || 0),
      name: $("canEditName")?.value || entry.name,
      data_type: $("canEditType")?.value || entry.data_type,
      access: $("canEditAccess")?.value || entry.access,
      pdo_mapping: $("canEditPdo")?.value || entry.pdo_mapping,
      default: $("canEditDefault")?.value || "",
      description: $("canEditDescription")?.value || "",
    };
    state.project.entries = (state.project.entries || []).filter((item) => item.key !== entry.key && `${Number(item.index).toString(16).toUpperCase().padStart(4,"0")}:${Number(item.subindex || 0).toString(16).toUpperCase().padStart(2,"0")}` !== entry.key);
    state.project.entries.push(replacement);
    state.selectedKey = `${Number.parseInt(String(replacement.index), 0).toString(16).toUpperCase().padStart(4, "0")}:${Number(replacement.subindex).toString(16).toUpperCase().padStart(2, "0")}`;
    await normalize();
  }

  async function deleteEntry() {
    const entry = selectedEntry();
    if (!entry) return;
    if (entry.index < 0x2000) {
      renderValidation({ errors: ["Communication-profile objects are generated/kept for safety; edit application objects in 0x2000+ range."], warnings: [] });
      return;
    }
    state.project.entries = (state.project.entries || []).filter((item) => item.key !== entry.key);
    state.selectedKey = "2000:00";
    await normalize();
  }

  async function addObject() {
    const entries = state.project.entries || [];
    let index = 0x2000;
    const used = new Set(entries.map((entry) => Number.parseInt(String(entry.index), 0)));
    while (used.has(index)) index += 1;
    entries.push({ index: hex(index), subindex: 0, name: `Application object ${hex(index)}`, data_type: "UNSIGNED16", access: "rw", default: "0", pdo_mapping: "none" });
    state.project.entries = entries;
    state.selectedKey = `${index.toString(16).toUpperCase().padStart(4, "0")}:00`;
    await normalize();
  }

  function renderPdos() {
    const host = $("canPdoGrid");
    if (!host) return;
    const project = state.normalized || state.project;
    host.innerHTML = (project.pdos || []).map((pdo, idx) => {
      const bytes = Math.min(8, Math.max(0, Number(pdo.total_bytes || 0)));
      const bar = Array.from({ length: 8 }, (_, i) => `<span class="${i < bytes ? "filled" : ""}" title="byte ${i}"></span>`).join("");
      const maps = (pdo.mappings || []).map((m) => `<div class="can-map-row"><code>${m.key}</code><span>${escapeHtml(m.name || "")}</span><strong>${m.bit_length}</strong></div>`).join("");
      return `<div class="can-pdo-card">
        <div class="can-panel-header"><h3>${escapeHtml(pdo.name)}</h3><span class="can-pill ${pdo.direction === "rx" ? "rpdo" : "tpdo"}">${pdo.direction.toUpperCase()}PDO${pdo.number}</span></div>
        <div class="can-muted">COB-ID <code>${pdo.cob_id_hex || hex(pdo.cob_id, 8)}</code> - transmission ${pdo.transmission_type} - ${pdo.total_bits || 0}/64 bits</div>
        <div class="can-bytebar" aria-label="PDO byte occupancy">${bar}</div>
        <div class="can-map-list">${maps || `<span class="can-muted">No mappings.</span>`}</div>
        <div class="can-actions"><button class="btn" type="button" data-can-pdo-add="${idx}">Add selected object</button><button class="btn" type="button" data-can-pdo-clear="${idx}">Clear</button></div>
      </div>`;
    }).join("");
    host.querySelectorAll("[data-can-pdo-add]").forEach((button) => button.addEventListener("click", async () => {
      const entry = selectedEntry();
      if (!entry) return;
      const pdo = state.project.pdos[Number(button.dataset.canPdoAdd || 0)];
      pdo.mappings = pdo.mappings || [];
      pdo.mappings.push({ index: entry.index_hex || hex(entry.index), subindex: entry.subindex || 0, bit_length: entry.bit_length || entry.storage_bits || 16 });
      await normalize();
    }));
    host.querySelectorAll("[data-can-pdo-clear]").forEach((button) => button.addEventListener("click", async () => {
      const pdo = state.project.pdos[Number(button.dataset.canPdoClear || 0)];
      pdo.mappings = [];
      await normalize();
    }));
  }

  function renderStats() {
    const host = $("canStats");
    if (!host) return;
    const project = state.normalized || state.project;
    const validation = project.validation || { errors: [], warnings: [], object_count: 0, pdo_count: 0 };
    host.innerHTML = `<div class="can-stat"><span>Objects</span><strong>${validation.object_count || (project.entries || []).length}</strong></div>
      <div class="can-stat"><span>PDOs</span><strong>${validation.pdo_count || (project.pdos || []).length}</strong></div>
      <div class="can-stat"><span>Issues</span><strong>${(validation.errors || []).length}/${(validation.warnings || []).length}</strong></div>`;
  }

  function renderValidation(validation) {
    const host = $("canValidation");
    if (!host) return;
    const data = validation || (state.normalized && state.normalized.validation) || { errors: [], warnings: [] };
    const errors = data.errors || [];
    const warnings = data.warnings || [];
    if (!errors.length && !warnings.length) {
      host.innerHTML = `<div class="can-validation-item ok">No blocking issues found by static validation.</div>`;
      return;
    }
    host.innerHTML = [...errors.map((item) => `<div class="can-validation-item error">ERROR: ${escapeHtml(item)}</div>`), ...warnings.map((item) => `<div class="can-validation-item warning">WARNING: ${escapeHtml(item)}</div>`)].join("");
  }

  async function generateArtifacts() {
    collectDeviceFields();
    try {
      const response = await api("/api/canopen/artifacts", state.project);
      state.artifacts = response.files || {};
      state.normalized = response.project;
      renderArtifacts();
      renderValidation(state.normalized.validation);
    } catch (error) {
      renderValidation({ errors: [error.message], warnings: [] });
    }
  }

  function renderArtifacts() {
    const list = $("canArtifactList");
    if (!list) return;
    const names = Object.keys(state.artifacts || {}).sort();
    list.innerHTML = names.length ? names.map((name) => `<div class="can-artifact-row"><span>${escapeHtml(name)}</span><span class="can-muted">${(state.artifacts[name] || "").length} chars</span></div>`).join("") : `<span class="can-muted">Generate artifacts to preview EDS/DCF/CANopenNode/Zephyr files.</span>`;
    const out = $("canOutputText");
    if (out && names.length) out.value = state.artifacts["eds/device.eds"] || state.artifacts[names[0]] || "";
  }

  async function exportEds() {
    collectDeviceFields();
    const response = await api("/api/canopen/export-eds", state.project);
    state.normalized = response.project;
    const out = $("canOutputText");
    if (out) out.value = response.text || "";
    renderAll();
  }

  async function exportDcf() {
    collectDeviceFields();
    const response = await api("/api/canopen/export-dcf", state.project);
    state.normalized = response.project;
    const out = $("canOutputText");
    if (out) out.value = response.text || "";
    renderAll();
  }

  async function exportXdd() {
    collectDeviceFields();
    const response = await api("/api/canopen/export-xdd", state.project);
    state.normalized = response.project;
    const out = $("canOutputText");
    if (out) out.value = response.text || "";
    renderAll();
  }

  async function exportXdc() {
    collectDeviceFields();
    const response = await api("/api/canopen/export-xdc", state.project);
    state.normalized = response.project;
    const out = $("canOutputText");
    if (out) out.value = response.text || "";
    renderAll();
  }

  async function importEds() {
    const text = $("canOutputText")?.value || "";
    if (!text.trim()) {
      renderValidation({ errors: ["Paste EDS/DCF text into the output box before importing."], warnings: [] });
      return;
    }
    const project = await api("/api/canopen/import-eds", { text });
    state.project = project;
    state.normalized = project;
    state.selectedKey = (project.entries && project.entries[0] && project.entries[0].key) || "1000:00";
    hydrateDeviceFields(project);
    renderAll();
  }

  async function importXdd() {
    const text = $("canOutputText")?.value || "";
    if (!text.trim()) {
      renderValidation({ errors: ["Paste XDD/XDC XML text into the output box before importing."], warnings: [] });
      return;
    }
    const project = await api("/api/canopen/import-xdd", { text });
    state.project = project;
    state.normalized = project;
    state.selectedKey = (project.entries && project.entries[0] && project.entries[0].key) || "1000:00";
    hydrateDeviceFields(project);
    renderAll();
  }

  async function applyProfileTemplate() {
    collectDeviceFields();
    const template = $("canProfileTemplate")?.value || "communication-minimal";
    try {
      const project = await api("/api/canopen/apply-profile", { ...state.project, profile_template: template });
      state.project = project;
      state.normalized = project;
      state.selectedKey = (project.entries || []).find((entry) => Number(entry.index) >= 0x6000)?.key || state.selectedKey;
      hydrateDeviceFields(project);
      renderAll();
    } catch (error) {
      renderValidation({ errors: [error.message], warnings: [] });
    }
  }

  async function showNetworkReport() {
    collectDeviceFields();
    try {
      const response = await api("/api/canopen/network-report", { network: { name: `${state.project.name || "CANopen"} network`, devices: [state.project] } });
      const out = $("canOutputText");
      if (out) out.value = response.text || "";
    } catch (error) {
      renderValidation({ errors: [error.message], warnings: [] });
    }
  }

  function downloadBundle() {
    collectDeviceFields();
    fetch("/api/canopen/bundle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.project),
    }).then((response) => {
      if (!response.ok) throw new Error("Bundle generation failed");
      return response.blob();
    }).then((blob) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "canopen-editor-bundle.zip";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }).catch((error) => renderValidation({ errors: [error.message], warnings: [] }));
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
  }
  function escapeAttr(value) { return escapeHtml(value).replace(/`/g, "&#96;"); }

  function renderAll() {
    renderRanges();
    renderStats();
    renderTable();
    renderEntryEditor();
    renderPdos();
    renderValidation();
    renderArtifacts();
  }

  async function init() {
    if (!root() || state.initialized) return;
    state.initialized = true;
    try {
      state.capabilities = await api("/api/canopen/capabilities");
    } catch (_err) {
      state.capabilities = { data_types: { UNSIGNED16: {}, UNSIGNED32: {}, INTEGER32: {}, VISIBLE_STRING: {} }, access_types: ["ro", "rw", "wo", "const"], pdo_mapping: ["none", "rpdo", "tpdo", "both"], object_ranges: [] };
    }
    hydrateDeviceFields(state.project);
    ["canName", "canDeviceName", "canProfile", "canNodeId", "canBitrate", "canVendorName", "canVendorNumber", "canProductNumber", "canRevisionNumber", "canSerialNumber", "canHeartbeat", "canSyncPeriod"].forEach((id) => $(id)?.addEventListener("change", normalize));
    $("canSearch")?.addEventListener("input", renderTable);
    $("canAddObject")?.addEventListener("click", addObject);
    $("canValidate")?.addEventListener("click", normalize);
    $("canSample")?.addEventListener("click", async () => { state.project = defaultProject(); hydrateDeviceFields(state.project); await normalize(); });
    $("canExportEds")?.addEventListener("click", exportEds);
    $("canExportDcf")?.addEventListener("click", exportDcf);
    $("canExportXdd")?.addEventListener("click", exportXdd);
    $("canExportXdc")?.addEventListener("click", exportXdc);
    $("canImportEds")?.addEventListener("click", importEds);
    $("canImportXdd")?.addEventListener("click", importXdd);
    $("canApplyProfile")?.addEventListener("click", applyProfileTemplate);
    $("canNetworkReport")?.addEventListener("click", showNetworkReport);
    $("canGenerateArtifacts")?.addEventListener("click", generateArtifacts);
    $("canDownloadBundle")?.addEventListener("click", downloadBundle);
    await normalize();
  }

  window.CanopenEditor = { render: init, state, normalize, generateArtifacts };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
