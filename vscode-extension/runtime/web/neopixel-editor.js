(() => {
  "use strict";

  const STORAGE_KEY = "pin-configurator-neopixel-pattern-v2";
  const DEFAULT_COLORS = ["#ff9d00", "#0011ff", "#ffffff"];
  const state = {
    initialized: false,
    capabilities: null,
    frameIndex: 0,
    preview: null,
    artifacts: null,
    segments: [
      {
        id: 0, name: "Main", start: 0, stop: 60, startY: 0, stopY: 1, enabled: true, selected: true,
        reverse: false, mirror: false, effect: "rainbow", palette: "rainbow",
        speed: 128, intensity: 128, brightness: 255, grouping: 1, spacing: 0, offset: 0,
        colors: [...DEFAULT_COLORS]
      }
    ],
    customPalettes: []
  };

  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value ?? "").replace(/[&<>'"]/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;","\"":"&quot;"}[ch]));
  const clamp = (value, min, max, fallback) => {
    const number = Number(value);
    if (!Number.isFinite(number)) return fallback;
    return Math.max(min, Math.min(max, Math.round(number)));
  };

  async function apiJson(url, options) {
    const response = await fetch(url, options);
    let data = {};
    try { data = await response.json(); } catch {}
    if (!response.ok) throw new Error(data.error || `${url} failed (${response.status})`);
    return data;
  }

  function setStatus(text, ok=false) {
    const el = $("neoStatus");
    if (!el) return;
    el.textContent = text;
    el.classList.toggle("ok", ok);
  }

  function isMatrix() {
    return ($("neoLayout")?.value || "strip") === "matrix";
  }

  function colorOptions() {
    const palettes = state.capabilities?.palettes || [];
    return palettes.map((p) => `<option value="${esc(p.id)}">${esc(p.name || p.id)}</option>`).join("");
  }

  function effectOptions() {
    const effects = state.capabilities?.effects || [];
    return effects.map((fx) => `<option value="${esc(fx.id)}">${esc(fx.name || fx.id)}${fx.matrix_only ? " (2D)" : ""}</option>`).join("");
  }

  function presetOptions() {
    const presets = state.capabilities?.matrix_presets || [];
    return presets.map((p) => `<option value="${esc(p.id)}">${esc(p.name || p.id)}</option>`).join("");
  }

  function ledCountFromGeometry() {
    if (!isMatrix()) return clamp($("neoLedCount")?.value, 1, 4096, 60);
    const width = clamp($("neoMatrixWidth")?.value, 1, 128, 16);
    const height = clamp($("neoMatrixHeight")?.value, 1, 128, 16);
    const count = Math.min(4096, width * height);
    if ($("neoLedCount")) $("neoLedCount").value = String(count);
    return count;
  }

  function collectProject() {
    const layout = $("neoLayout")?.value || "strip";
    return {
      name: $("neoName")?.value || "NeoPixel Pattern",
      description: $("neoDescription")?.value || "",
      driver: $("neoDriver")?.value || "zephyr",
      layout,
      matrix_preset: $("neoMatrixPreset")?.value || (layout === "matrix" ? "custom" : "strip"),
      matrix_width: clamp($("neoMatrixWidth")?.value, 1, 128, 16),
      matrix_height: clamp($("neoMatrixHeight")?.value, 1, 128, 16),
      matrix_orientation: $("neoMatrixOrientation")?.value || "horizontal",
      matrix_serpentine: Boolean($("neoMatrixSerpentine")?.checked),
      matrix_first_led: $("neoMatrixFirstLed")?.value || "top-left",
      led_count: ledCountFromGeometry(),
      brightness: clamp($("neoBrightness")?.value, 0, 255, 160),
      fps: clamp($("neoFps")?.value, 1, 120, 30),
      power_limit_ma: clamp($("neoPowerLimit")?.value, 0, 200000, 0),
      chipset: $("neoChipset")?.value || "ws2812b",
      color_order: $("neoColorOrder")?.value || "grb",
      data_pin: $("neoDataPin")?.value || "",
      clock_pin: $("neoClockPin")?.value || "",
      segments: state.segments.map((segment, index) => ({...segment, id: index})),
      custom_palettes: state.customPalettes
    };
  }

  function applyProject(project) {
    if (!project || typeof project !== "object") return;
    if ($("neoName")) $("neoName").value = project.name || "NeoPixel Pattern";
    if ($("neoDescription")) $("neoDescription").value = project.description || "";
    if ($("neoDriver")) $("neoDriver").value = project.driver || "zephyr";
    if ($("neoLayout")) $("neoLayout").value = project.layout || "strip";
    if ($("neoMatrixPreset")) $("neoMatrixPreset").value = project.matrix_preset || (project.layout === "matrix" ? "custom" : "strip");
    if ($("neoMatrixWidth")) $("neoMatrixWidth").value = project.matrix_width || project.width || 16;
    if ($("neoMatrixHeight")) $("neoMatrixHeight").value = project.matrix_height || project.height || 16;
    if ($("neoMatrixOrientation")) $("neoMatrixOrientation").value = project.matrix_orientation || "horizontal";
    if ($("neoMatrixSerpentine")) $("neoMatrixSerpentine").checked = project.matrix_serpentine !== false;
    if ($("neoMatrixFirstLed")) $("neoMatrixFirstLed").value = project.matrix_first_led || "top-left";
    if ($("neoLedCount")) $("neoLedCount").value = project.led_count || 60;
    if ($("neoBrightness")) $("neoBrightness").value = project.brightness ?? 160;
    if ($("neoFps")) $("neoFps").value = project.fps || 30;
    if ($("neoPowerLimit")) $("neoPowerLimit").value = project.power_limit_ma || 0;
    if ($("neoChipset")) $("neoChipset").value = project.chipset || "ws2812b";
    if ($("neoColorOrder")) $("neoColorOrder").value = project.color_order || "grb";
    if ($("neoDataPin")) $("neoDataPin").value = project.data_pin || "";
    if ($("neoClockPin")) $("neoClockPin").value = project.clock_pin || "";
    state.segments = Array.isArray(project.segments) && project.segments.length ? project.segments.map((segment, index) => ({...segment, id:index, colors: segment.colors || [...DEFAULT_COLORS]})) : state.segments;
    state.customPalettes = Array.isArray(project.custom_palettes) ? project.custom_palettes : [];
    updateLayoutUi();
    renderSegments();
    saveState();
    void refreshPreview();
  }

  function saveState() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(collectProject())); } catch {}
  }

  function loadState() {
    try {
      const data = JSON.parse(localStorage.getItem(STORAGE_KEY) || localStorage.getItem("pin-configurator-neopixel-pattern-v1") || "null");
      if (data) applyProject(data);
    } catch {}
  }

  function updateLayoutUi() {
    const matrix = isMatrix();
    document.querySelectorAll("[data-neo-matrix-only]").forEach((el) => { el.hidden = !matrix; });
    if ($("neoLedCount")) {
      $("neoLedCount").readOnly = matrix;
      if (matrix) ledCountFromGeometry();
    }
    const hint = $("neoGeometryHint");
    if (hint) {
      const project = collectProject();
      hint.textContent = matrix
        ? `${project.matrix_width} x ${project.matrix_height} = ${project.led_count} pixels, ${project.matrix_orientation}, ${project.matrix_serpentine ? "serpentine" : "progressive"}, first LED ${project.matrix_first_led}`
        : `${project.led_count} pixels in one linear strip`;
    }
  }

  function segmentTemplate(segment, index) {
    const colors = segment.colors || [...DEFAULT_COLORS];
    const matrix = isMatrix();
    return `<div class="neo-segment" data-index="${index}">
      <div class="neo-segment-head">
        <strong>${esc(segment.name || `Segment ${index + 1}`)}</strong><span class="spacer"></span>
        <label class="neo-muted"><input type="checkbox" data-field="enabled" ${segment.enabled !== false ? "checked" : ""}> on</label>
        <button class="btn neo-btn-small neo-danger" type="button" data-remove="${index}" ${state.segments.length <= 1 ? "disabled" : ""}>Remove</button>
      </div>
      <div class="neo-segment-body">
        <div class="neo-field full"><label>Name</label><input aria-label="Name" data-field="name" value="${esc(segment.name || "")}"></div>
        <div class="neo-field"><label>${matrix ? "Start X" : "Start"}</label><input aria-label="${matrix ? "Start X" : "Start"}" data-field="start" type="number" min="0" value="${esc(segment.start ?? 0)}"></div>
        <div class="neo-field"><label>${matrix ? "Stop X" : "Stop"}</label><input aria-label="${matrix ? "Stop X" : "Stop"}" data-field="stop" type="number" min="1" value="${esc(segment.stop ?? 60)}"></div>
        <div class="neo-field" ${matrix ? "" : "hidden"}><label>Start Y</label><input aria-label="Start Y" data-field="startY" type="number" min="0" value="${esc(segment.startY ?? 0)}"></div>
        <div class="neo-field" ${matrix ? "" : "hidden"}><label>Stop Y</label><input aria-label="Stop Y" data-field="stopY" type="number" min="1" value="${esc(segment.stopY ?? 1)}"></div>
        <div class="neo-field"><label>Effect</label><select aria-label="Effect" data-field="effect">${effectOptions()}</select></div>
        <div class="neo-field"><label>Palette</label><select aria-label="Palette" data-field="palette">${colorOptions()}</select></div>
        <div class="neo-field"><label>Speed</label><input aria-label="Speed" data-field="speed" type="range" min="0" max="255" value="${esc(segment.speed ?? 128)}"></div>
        <div class="neo-field"><label>Intensity</label><input aria-label="Intensity" data-field="intensity" type="range" min="0" max="255" value="${esc(segment.intensity ?? 128)}"></div>
        <div class="neo-field"><label>Segment brightness</label><input aria-label="Segment brightness" data-field="brightness" type="range" min="0" max="255" value="${esc(segment.brightness ?? 255)}"></div>
        <div class="neo-field"><label>Grouping</label><input aria-label="Grouping" data-field="grouping" type="number" min="1" max="255" value="${esc(segment.grouping ?? 1)}"></div>
        <div class="neo-field"><label>Spacing</label><input aria-label="Spacing" data-field="spacing" type="number" min="0" max="255" value="${esc(segment.spacing ?? 0)}"></div>
        <div class="neo-field"><label>Offset</label><input aria-label="Offset" data-field="offset" type="number" value="${esc(segment.offset ?? 0)}"></div>
        <div class="neo-field"><label>Primary</label><input aria-label="Primary" data-color="0" type="color" value="${esc(colors[0] || "#ff9d00")}"></div>
        <div class="neo-field"><label>Secondary</label><input aria-label="Secondary" data-color="1" type="color" value="${esc(colors[1] || "#0011ff")}"></div>
        <div class="neo-field"><label>Tertiary</label><input aria-label="Tertiary" data-color="2" type="color" value="${esc(colors[2] || "#ffffff")}"></div>
        <label class="neo-muted"><input data-field="reverse" type="checkbox" ${segment.reverse ? "checked" : ""}> reverse X / direction</label>
        <label class="neo-muted"><input data-field="mirror" type="checkbox" ${segment.mirror ? "checked" : ""}> mirror X</label>
      </div>
    </div>`;
  }

  function renderSegments() {
    const root = $("neoSegments");
    if (!root) return;
    root.innerHTML = state.segments.map(segmentTemplate).join("");
    root.querySelectorAll(".neo-segment").forEach((card) => {
      const index = Number(card.dataset.index);
      const segment = state.segments[index];
      card.querySelectorAll("[data-field]").forEach((input) => {
        const field = input.dataset.field;
        if (input.tagName === "SELECT") input.value = segment[field] || input.value;
        input.addEventListener("input", () => updateSegment(index, field, input));
        input.addEventListener("change", () => updateSegment(index, field, input));
      });
      card.querySelectorAll("[data-color]").forEach((input) => {
        input.addEventListener("input", () => {
          const slot = Number(input.dataset.color);
          state.segments[index].colors = state.segments[index].colors || [...DEFAULT_COLORS];
          state.segments[index].colors[slot] = input.value;
          schedulePreview();
        });
      });
      card.querySelector("[data-remove]")?.addEventListener("click", () => {
        if (state.segments.length <= 1) return;
        state.segments.splice(index, 1);
        renderSegments();
        schedulePreview();
      });
    });
  }

  function updateSegment(index, field, input) {
    const segment = state.segments[index];
    if (!segment) return;
    if (input.type === "checkbox") segment[field] = input.checked;
    else if (["start", "stop", "startY", "stopY", "speed", "intensity", "brightness", "grouping", "spacing", "offset"].includes(field)) segment[field] = Number(input.value);
    else segment[field] = input.value;
    schedulePreview();
  }

  let previewTimer = null;
  function schedulePreview() {
    updateLayoutUi();
    saveState();
    if (previewTimer) clearTimeout(previewTimer);
    previewTimer = setTimeout(() => void refreshPreview(), 160);
  }

  function renderMatrix(frame) {
    const root = $("neoMatrixPreview");
    if (!root) return;
    const matrix = frame?.matrix;
    if (!matrix) {
      root.innerHTML = '<span class="neo-muted">Switch layout to Matrix to see a 2D panel simulation.</span>';
      root.style.gridTemplateColumns = "";
      return;
    }
    const cells = [];
    for (let y = 0; y < matrix.grid.length; y++) {
      for (let x = 0; x < matrix.grid[y].length; x++) {
        const color = matrix.grid[y][x];
        const index = matrix.indices?.[y]?.[x] ?? -1;
        cells.push(`<span class="neo-matrix-cell" title="x ${x * matrix.cell_stride}, y ${y * matrix.cell_stride}, physical LED ${index}" style="background:${esc(color)}"><small>${esc(index)}</small></span>`);
      }
    }
    root.style.gridTemplateColumns = `repeat(${matrix.sample_width}, minmax(8px, 1fr))`;
    root.innerHTML = cells.join("");
  }

  function renderPreview(data) {
    state.preview = data;
    const frames = data?.frames || [];
    const frame = frames[state.frameIndex % Math.max(1, frames.length)] || frames[0];
    renderMatrix(frame);
    const strip = $("neoLedStrip");
    if (strip) {
      const leds = (frame?.leds || []).slice(0, 512);
      strip.innerHTML = leds.map((color, i) => `<span class="neo-led" title="LED sample ${i}" style="background:${esc(color)}; color:${esc(color)}"></span>`).join("") || '<span class="neo-muted">No LEDs rendered.</span>';
    }
    const timeline = $("neoTimeline");
    if (timeline) {
      timeline.innerHTML = frames.map((item, index) => {
        const samples = (item.leds || []).filter((_, i) => i % Math.max(1, Math.floor((item.leds || []).length / 6)) === 0).slice(0, 6);
        return `<button class="neo-frame-chip ${index === state.frameIndex ? "active" : ""}" type="button" data-frame="${index}" aria-label="Show frame ${index + 1}">${samples.map((color) => `<span style="background:${esc(color)}"></span>`).join("")}</button>`;
      }).join("");
      timeline.querySelectorAll("[data-frame]").forEach((button) => button.addEventListener("click", () => { state.frameIndex = Number(button.dataset.frame); renderPreview(state.preview); }));
    }
    const summary = data?.summary || {};
    const project = data?.project || collectProject();
    const meta = $("neoPreviewMeta");
    if (meta) {
      const layoutLine = project.layout === "matrix"
        ? `<dt>Matrix</dt><dd>${esc(project.matrix_width)} x ${esc(project.matrix_height)} (${esc(project.matrix_orientation)}, ${project.matrix_serpentine ? "serpentine" : "progressive"})</dd>`
        : `<dt>Layout</dt><dd>linear strip</dd>`;
      meta.innerHTML = `<dl class="neo-kv">
        <dt>Frames</dt><dd>${esc(summary.frame_count ?? frames.length)}</dd>
        ${layoutLine}
        <dt>Preview colors</dt><dd>${esc(summary.unique_preview_colors ?? 0)}</dd>
        <dt>Full-white current</dt><dd>${esc(summary.estimated_full_white_ma ?? 0)} mA estimate</dd>
      </dl>${(summary.warnings || []).map((warning) => `<div class="neo-warning">${esc(warning)}</div>`).join("")}`;
    }
  }

  async function refreshPreview() {
    try {
      setStatus("rendering");
      const project = collectProject();
      const data = await apiJson("/api/neopixel/preview", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({...project, frames: 12})});
      state.frameIndex = Math.min(state.frameIndex, Math.max(0, (data.frames || []).length - 1));
      renderPreview(data);
      setStatus("preview ready", true);
    } catch (error) {
      setStatus("preview failed");
      const meta = $("neoPreviewMeta");
      if (meta) meta.innerHTML = `<div class="neo-warning">${esc(error.message)}</div>`;
    }
  }

  function renderArtifacts(files) {
    const root = $("neoArtifactList");
    if (!root) return;
    const names = Object.keys(files || {}).sort();
    if (!names.length) {
      root.innerHTML = '<span class="neo-muted">No artifacts generated.</span>';
      return;
    }
    root.innerHTML = names.map((name) => `<div class="neo-artifact"><span>${esc(name)}</span><span>${new Blob([String(files[name] ?? "")]).size} B</span></div>`).join("");
  }

  async function generateArtifacts() {
    try {
      setStatus("generating files");
      const data = await apiJson("/api/neopixel/artifacts", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(collectProject())});
      state.artifacts = data.files || {};
      renderArtifacts(state.artifacts);
      setStatus("files ready", true);
    } catch (error) {
      setStatus("artifact failed");
      renderArtifacts({"error.txt": error.message});
    }
  }

  async function downloadBundle() {
    try {
      setStatus("building zip");
      const response = await fetch("/api/neopixel/bundle", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(collectProject())});
      if (!response.ok) {
        let data = {}; try { data = await response.json(); } catch {}
        throw new Error(data.error || `Bundle generation failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = isMatrix() ? "neopixel-matrix-pattern-bundle.zip" : "neopixel-pattern-bundle.zip";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      setStatus("bundle downloaded", true);
    } catch (error) {
      setStatus("bundle failed");
      renderArtifacts({"bundle-error.txt": error.message});
    }
  }

  async function exportWled() {
    try {
      const data = await apiJson("/api/neopixel/wled-state", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(collectProject())});
      if ($("neoWledJson")) $("neoWledJson").value = JSON.stringify(data, null, 2);
      setStatus("WLED JSON exported", true);
    } catch (error) {
      setStatus("WLED export failed");
      if ($("neoWledJson")) $("neoWledJson").value = error.message;
    }
  }

  async function importWled() {
    try {
      const raw = $("neoWledJson")?.value || "{}";
      const stateJson = JSON.parse(raw);
      const project = await apiJson("/api/neopixel/import-wled", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({state: stateJson})});
      applyProject(project);
      setStatus("WLED JSON imported", true);
    } catch (error) {
      setStatus("WLED import failed");
      const meta = $("neoPreviewMeta");
      if (meta) meta.innerHTML = `<div class="neo-warning">${esc(error.message)}</div>`;
    }
  }

  async function loadCapabilities() {
    if (state.capabilities) return;
    try {
      state.capabilities = await apiJson("/api/neopixel/capabilities");
    } catch {
      state.capabilities = {
        effects: [{id:"solid", name:"Solid"}, {id:"rainbow", name:"Rainbow"}, {id:"plasma2d", name:"2D Plasma", matrix_only:true}],
        palettes: [{id:"default", name:"Default"}, {id:"rainbow", name:"Rainbow"}],
        matrix_presets: [{id:"strip", name:"Linear strip", layout:"strip"}, {id:"8x8", name:"8 x 8 panel", layout:"matrix", width:8, height:8}]
      };
    }
    const preset = $("neoMatrixPreset");
    if (preset) preset.innerHTML = presetOptions();
  }

  function applyMatrixPreset() {
    const id = $("neoMatrixPreset")?.value || "custom";
    const preset = (state.capabilities?.matrix_presets || []).find((item) => item.id === id);
    if (!preset) return;
    if (preset.layout === "strip") {
      if ($("neoLayout")) $("neoLayout").value = "strip";
      if ($("neoLedCount")) $("neoLedCount").value = preset.width || 60;
    } else {
      if ($("neoLayout")) $("neoLayout").value = "matrix";
      if ($("neoMatrixWidth")) $("neoMatrixWidth").value = preset.width || 16;
      if ($("neoMatrixHeight")) $("neoMatrixHeight").value = preset.height || 16;
      if ($("neoMatrixOrientation")) $("neoMatrixOrientation").value = preset.orientation || "horizontal";
      if ($("neoMatrixFirstLed")) $("neoMatrixFirstLed").value = preset.first_led || "top-left";
      if ($("neoMatrixSerpentine")) $("neoMatrixSerpentine").checked = preset.serpentine !== false;
    }
    updateLayoutUi();
    renderSegments();
    schedulePreview();
  }

  function wireEvents() {
    ["neoName","neoDescription","neoDriver","neoLedCount","neoBrightness","neoFps","neoPowerLimit","neoChipset","neoColorOrder","neoDataPin","neoClockPin","neoLayout","neoMatrixWidth","neoMatrixHeight","neoMatrixOrientation","neoMatrixSerpentine","neoMatrixFirstLed"].forEach((id) => {
      const el = $(id);
      el?.addEventListener("input", () => { updateLayoutUi(); renderSegments(); schedulePreview(); });
      el?.addEventListener("change", () => { updateLayoutUi(); renderSegments(); schedulePreview(); });
    });
    $("neoMatrixPreset")?.addEventListener("change", applyMatrixPreset);
    $("neoAddSegment")?.addEventListener("click", () => {
      const project = collectProject();
      if (project.layout === "matrix") {
        state.segments.push({id:state.segments.length, name:`Layer ${state.segments.length + 1}`, start:0, stop:project.matrix_width, startY:0, stopY:project.matrix_height, enabled:true, selected:false, reverse:false, mirror:false, effect:"solid", palette:"default", speed:128, intensity:128, brightness:255, grouping:1, spacing:0, offset:0, colors:["#ffffff", "#000000", "#ffffff"]});
      } else {
        const last = state.segments[state.segments.length - 1] || {stop:0};
        const start = Math.min(project.led_count - 1, Number(last.stop || 0));
        const stop = Math.min(project.led_count, Math.max(start + 1, start + Math.max(1, Math.floor(project.led_count / 4))));
        state.segments.push({id:state.segments.length, name:`Segment ${state.segments.length + 1}`, start, stop, startY:0, stopY:1, enabled:true, selected:false, reverse:false, mirror:false, effect:"solid", palette:"default", speed:128, intensity:128, brightness:255, grouping:1, spacing:0, offset:0, colors:["#ffffff", "#000000", "#ffffff"]});
      }
      renderSegments();
      schedulePreview();
    });
    $("neoRenderPreview")?.addEventListener("click", () => void refreshPreview());
    $("neoGenerateArtifacts")?.addEventListener("click", () => void generateArtifacts());
    $("neoDownloadBundle")?.addEventListener("click", () => void downloadBundle());
    $("neoExportWled")?.addEventListener("click", () => void exportWled());
    $("neoImportWled")?.addEventListener("click", () => void importWled());
  }

  async function init() {
    if (state.initialized || !$("neopixelEditorRoot")) return;
    state.initialized = true;
    await loadCapabilities();
    renderSegments();
    wireEvents();
    updateLayoutUi();
    loadState();
    await refreshPreview();
  }

  function render() {
    void init();
    if (state.initialized) schedulePreview();
  }

  window.NeopixelEditor = { init, render, collectProject, refreshPreview, generateArtifacts };
  document.addEventListener("DOMContentLoaded", () => void init());
})();
