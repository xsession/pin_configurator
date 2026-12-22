(() => {
  "use strict";

  const STORAGE_KEY = "pin-configurator.fpga-bringup.v1";
  const state = {
    initialized: false,
    bitstreamPath: "",
    bitstreamName: "",
    inspection: null,
    artifacts: {},
    loopbacks: [],
    planTimer: null,
  };

  const $ = (selector) => document.querySelector(selector);
  const byId = (id) => document.getElementById(id);
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));

  function appendLog(text, kind = "") {
    const log = byId("fpgaLog");
    if (!log) return;
    const prefix = kind === "cmd" ? "> " : kind === "err" ? "ERROR: " : kind === "ok" ? "OK: " : "";
    log.textContent += `${prefix}${text}\n`;
    log.scrollTop = log.scrollHeight;
  }

  function setStatus(text, ok = false) {
    const pill = byId("fpgaLiveStatus");
    if (!pill) return;
    pill.textContent = text;
    pill.classList.toggle("ok", ok);
  }

  function value(id) { return byId(id)?.value?.trim() || ""; }
  function checked(id) { return Boolean(byId(id)?.checked); }
  function numberValue(id, fallback = 0) {
    const raw = value(id);
    if (!raw) return fallback;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function collectConfig(extra = {}) {
    return {
      backend: "openfpgaloader",
      vendor: value("fpgaVendor") || "generic",
      fpga_part: value("fpgaPart"),
      board: value("fpgaBoard"),
      cable: value("fpgaCable"),
      jtag_frequency: numberValue("fpgaJtagFreq", 0),
      chain_index: numberValue("fpgaChainIndex", 0),
      tool_path: value("fpgaToolPath"),
      usb_serial: value("fpgaUsbSerial"),
      busdev_num: value("fpgaBusDev"),
      vid: value("fpgaVid"),
      pid: value("fpgaPid"),
      pins: value("fpgaPins"),
      bitstream: state.bitstreamPath,
      flash_offset: value("fpgaFlashOffset") || "0x0",
      target_flash: value("fpgaTargetFlash"),
      external_flash: checked("fpgaExternalFlash"),
      verify: checked("fpgaVerify"),
      reset_after: checked("fpgaResetAfter"),
      read_register: value("fpgaRegister"),
      clock_pin: value("fpgaClockPin"),
      clock_hz: numberValue("fpgaClockHz", 50_000_000),
      led_pin: value("fpgaLedPin"),
      reset_pin: value("fpgaResetPin"),
      reset_active_low: value("fpgaResetPolarity") !== "high",
      io_standard: value("fpgaIoStandard") || "LVCMOS33",
      loopbacks: state.loopbacks.map((pair) => ({ ...pair })),
      ...extra,
    };
  }

  async function apiJson(url, options = {}) {
    const response = await fetch(url, options);
    let payload;
    try { payload = await response.json(); } catch { payload = {}; }
    if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
    return payload;
  }

  function renderTools(tools = {}) {
    const root = byId("fpgaToolGrid");
    if (!root) return;
    const preferred = ["openFPGALoader", "vivado", "quartus_pgm", "yosys", "nextpnr_xilinx", "nextpnr_ecp5", "nextpnr_gowin", "nextpnr_ice40"];
    root.innerHTML = preferred.map((name) => {
      const item = tools[name] || { available: false, version: "", path: "" };
      return `<div class="fpga-tool ${item.available ? "ok" : "missing"}" title="${esc(item.path || "not found")}">
        <strong><span class="fpga-tool-dot"></span>${esc(name)}</strong>
        <span>${esc(item.available ? (item.version || item.path || "available") : "not found")}</span>
      </div>`;
    }).join("");
  }

  async function refreshTools() {
    try {
      setStatus("checking tools");
      const data = await apiJson("/api/fpga/tools");
      renderTools(data.tools || {});
      const live = data.tools?.openFPGALoader?.available;
      setStatus(live ? "programmer ready" : "programmer missing", Boolean(live));
      appendLog(live ? `openFPGALoader: ${data.tools.openFPGALoader.path}` : "openFPGALoader not found on PATH; command planning remains available.", live ? "ok" : "err");
    } catch (error) {
      setStatus("tool check failed");
      appendLog(error.message, "err");
    }
  }

  function renderInspection(info) {
    const root = byId("fpgaImageCard");
    if (!root) return;
    if (!info) {
      root.innerHTML = '<span class="fpga-muted">No configuration image loaded.</span>';
      return;
    }
    const sizeKiB = Number(info.size || 0) / 1024;
    root.innerHTML = `<strong>${esc(state.bitstreamName || info.name || "image")}</strong>
      <div class="fpga-image-meta">${esc(info.format || "configuration image")} - ${sizeKiB.toFixed(1)} KiB</div>
      <div class="fpga-image-meta">SHA-256 ${esc(info.sha256 || "")}</div>`;
  }

  async function uploadBitstream(file) {
    const form = new FormData();
    form.append("bitstream", file, file.name);
    setStatus("uploading image");
    appendLog(`Loading image: ${file.name}`);
    const response = await fetch("/api/fpga/upload-bitstream", { method: "POST", body: form });
    let data;
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) throw new Error(data.error || `Upload failed (${response.status})`);
    state.bitstreamPath = data.path || "";
    state.bitstreamName = data.name || file.name;
    state.inspection = data.inspection || null;
    const display = byId("fpgaBitstreamDisplay");
    if (display) display.value = state.bitstreamName;
    renderInspection(state.inspection);
    appendLog(`${state.bitstreamName}: ${state.inspection?.format || "image"}, SHA-256 ${state.inspection?.sha256 || "unknown"}`, "ok");
    setStatus("image ready", true);
    saveState();
    schedulePlan();
  }

  function renderPlan(data) {
    const root = byId("fpgaPlan");
    if (!root) return;
    const commands = Array.isArray(data?.commands) ? data.commands : [];
    const rows = commands.map((item) => `<div class="fpga-plan-row"><span class="op">${esc(item.operation)}</span><code>${esc(item.available ? item.display : item.error || "unavailable")}</code></div>`).join("");
    const warnings = (data?.warnings || []).map((warning) => `<div class="fpga-warning">${esc(warning)}</div>`).join("");
    root.innerHTML = rows || '<span class="fpga-muted">No plan available.</span>';
    if (warnings) root.insertAdjacentHTML("beforeend", warnings);
  }

  async function refreshPlan() {
    try {
      const data = await apiJson("/api/fpga/plan", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(collectConfig()),
      });
      renderPlan(data);
    } catch (error) {
      const root = byId("fpgaPlan");
      if (root) root.innerHTML = `<div class="fpga-warning">${esc(error.message)}</div>`;
    }
  }

  function schedulePlan() {
    clearTimeout(state.planTimer);
    state.planTimer = setTimeout(() => void refreshPlan(), 300);
  }

  async function execute(operation) {
    if ((operation === "program_sram" || operation === "program_flash") && !state.bitstreamPath) {
      appendLog("Select a configuration image first.", "err");
      return;
    }
    if (operation === "program_flash") {
      const confirmed = await window.askSure("Program nonvolatile FPGA configuration memory now?\nConfirm the detected FPGA, flash device, image, and configuration mode before continuing.", "Program", true);
      if (!confirmed) return;
    }
    const config = collectConfig({ operation, confirm_destructive: operation === "program_flash" });
    try {
      setStatus(`${operation} running`);
      appendLog((await plannedCommand(operation)) || operation, "cmd");
      const result = await apiJson("/api/fpga/execute", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(config),
      });
      if (result.stdout) appendLog(result.stdout.trim());
      if (result.stderr) appendLog(result.stderr.trim(), result.ok ? "" : "err");
      if (result.parsed?.devices?.length) appendLog(`Detected devices: ${result.parsed.devices.map((item) => item.idcode || item.name).join(", ")}`, "ok");
      if (result.parsed?.flashes?.length) appendLog(`Flash: ${result.parsed.flashes.join(" | ")}`, "ok");
      setStatus(result.ok ? `${operation} passed` : `${operation} failed`, Boolean(result.ok));
      appendLog(`return code ${result.returncode ?? "timeout"}`, result.ok ? "ok" : "err");
    } catch (error) {
      setStatus(`${operation} failed`);
      appendLog(error.message, "err");
    }
  }

  async function plannedCommand(operation) {
    try {
      const data = await apiJson("/api/fpga/plan", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(collectConfig()) });
      return data.commands?.find((item) => item.operation === operation)?.display || "";
    } catch { return ""; }
  }

  function renderLoopbacks() {
    const root = byId("fpgaLoopbacks");
    if (!root) return;
    if (!state.loopbacks.length) {
      root.innerHTML = '<span class="fpga-muted">No loopback pairs. Add only pins that are physically safe to loop externally.</span>';
      return;
    }
    root.innerHTML = state.loopbacks.map((pair, index) => `<div class="fpga-loopback" data-index="${index}">
      <input data-loop-field="input_pin" value="${esc(pair.input_pin)}" placeholder="input pin">
      <span class="arrow">-&gt;</span>
      <input data-loop-field="output_pin" value="${esc(pair.output_pin)}" placeholder="output pin">
      <button class="btn fpga-btn-small fpga-danger" type="button" data-loop-remove="${index}" aria-label="Remove loopback pair">x</button>
    </div>`).join("");
    root.querySelectorAll("input[data-loop-field]").forEach((input) => input.addEventListener("input", (event) => {
      const row = event.target.closest(".fpga-loopback");
      const index = Number(row?.dataset.index);
      if (!Number.isInteger(index) || !state.loopbacks[index]) return;
      state.loopbacks[index][event.target.dataset.loopField] = event.target.value.trim();
      saveState(); schedulePlan();
    }));
    root.querySelectorAll("[data-loop-remove]").forEach((button) => button.addEventListener("click", () => {
      state.loopbacks.splice(Number(button.dataset.loopRemove), 1);
      renderLoopbacks(); saveState(); schedulePlan();
    }));
  }

  function renderArtifacts(files = {}) {
    state.artifacts = files;
    const root = byId("fpgaArtifactList");
    if (!root) return;
    const names = Object.keys(files).sort();
    if (!names.length) {
      root.innerHTML = '<span class="fpga-muted">No artifact preview generated.</span>';
      return;
    }
    root.innerHTML = names.map((name) => `<div class="fpga-artifact"><span>${esc(name)}</span><span>${new Blob([String(files[name] ?? "")]).size} B</span></div>`).join("");
  }

  async function generateArtifacts() {
    try {
      setStatus("generating bundle");
      const data = await apiJson("/api/fpga/artifacts", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(collectConfig()) });
      renderArtifacts(data.files || {});
      setStatus("bundle ready", true);
      appendLog(`Generated ${Object.keys(data.files || {}).length} bring-up artifacts.`, "ok");
    } catch (error) {
      setStatus("bundle failed"); appendLog(error.message, "err");
    }
  }

  async function downloadBundle() {
    try {
      setStatus("building zip");
      const response = await fetch("/api/fpga/bundle", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(collectConfig()) });
      if (!response.ok) {
        let data = {}; try { data = await response.json(); } catch {}
        throw new Error(data.error || `Bundle generation failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = "fpga-bringup-bundle.zip"; document.body.appendChild(anchor); anchor.click(); anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      setStatus("bundle downloaded", true);
      appendLog(`FPGA bring-up bundle: ${(blob.size / 1024).toFixed(1)} KiB`, "ok");
    } catch (error) {
      setStatus("bundle failed"); appendLog(error.message, "err");
    }
  }

  function saveState() {
    const ids = ["fpgaVendor","fpgaPart","fpgaBoard","fpgaCable","fpgaJtagFreq","fpgaChainIndex","fpgaToolPath","fpgaUsbSerial","fpgaBusDev","fpgaVid","fpgaPid","fpgaPins","fpgaFlashOffset","fpgaTargetFlash","fpgaClockPin","fpgaClockHz","fpgaLedPin","fpgaResetPin","fpgaIoStandard","fpgaResetPolarity"];
    const data = { values:{}, checks:{}, bitstreamPath:state.bitstreamPath, bitstreamName:state.bitstreamName, inspection:state.inspection, loopbacks:state.loopbacks };
    ids.forEach((id) => { if (byId(id)) data.values[id] = byId(id).value; });
    ["fpgaExternalFlash","fpgaVerify","fpgaResetAfter"].forEach((id) => { if (byId(id)) data.checks[id] = byId(id).checked; });
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(data)); } catch {}
  }

  function loadState() {
    try {
      const data = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (!data) return;
      Object.entries(data.values || {}).forEach(([id, val]) => { if (byId(id)) byId(id).value = val; });
      Object.entries(data.checks || {}).forEach(([id, val]) => { if (byId(id)) byId(id).checked = Boolean(val); });
      state.bitstreamPath = data.bitstreamPath || "";
      state.bitstreamName = data.bitstreamName || "";
      state.inspection = data.inspection || null;
      state.loopbacks = Array.isArray(data.loopbacks) ? data.loopbacks.slice(0,16) : [];
      if (byId("fpgaBitstreamDisplay")) byId("fpgaBitstreamDisplay").value = state.bitstreamName;
      renderInspection(state.inspection);
    } catch {}
  }

  function wireEvents() {
    byId("fpgaRefreshTools")?.addEventListener("click", () => void refreshTools());
    byId("fpgaChooseBitstream")?.addEventListener("click", () => byId("fpgaBitstreamFile")?.click());
    if (typeof bindPathBrowseButton === "function") {
      bindPathBrowseButton("#fpgaBrowseTool", "#fpgaToolPath", { dialogKind: "open-file", title: "openFPGALoader executable" });
    }
    byId("fpgaBitstreamFile")?.addEventListener("change", (event) => {
      const file = event.target.files?.[0];
      if (file) void uploadBitstream(file).catch((error) => { setStatus("image failed"); appendLog(error.message, "err"); });
      event.target.value = "";
    });
    document.querySelectorAll("[data-fpga-operation]").forEach((button) => button.addEventListener("click", () => void execute(button.dataset.fpgaOperation)));
    byId("fpgaReadRegister")?.addEventListener("click", () => void execute("read_register"));
    byId("fpgaClearLog")?.addEventListener("click", () => { if (byId("fpgaLog")) byId("fpgaLog").textContent = ""; });
    byId("fpgaAddLoopback")?.addEventListener("click", () => { if (state.loopbacks.length < 16) state.loopbacks.push({input_pin:"",output_pin:""}); renderLoopbacks(); saveState(); });
    byId("fpgaGenerateArtifacts")?.addEventListener("click", () => void generateArtifacts());
    byId("fpgaDownloadBundle")?.addEventListener("click", () => void downloadBundle());

    const root = byId("fpgaBringupRoot");
    root?.querySelectorAll("input:not([type=file]), select").forEach((element) => {
      element.addEventListener("change", () => { saveState(); schedulePlan(); });
      element.addEventListener("input", () => { saveState(); schedulePlan(); });
    });
  }

  function init() {
    if (state.initialized || !byId("fpgaBringupRoot")) return;
    state.initialized = true;
    loadState();
    renderLoopbacks();
    wireEvents();
    void refreshTools();
    void refreshPlan();
  }

  function render() {
    init();
    schedulePlan();
  }

  window.FpgaBringup = { init, render, collectConfig, refreshTools, refreshPlan, generateArtifacts };
  document.addEventListener("DOMContentLoaded", init);
})();
