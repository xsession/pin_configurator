/*
 * System Configurator views: an SVG memory map editor (linker MEMORY regions) and a clock tree editor.
 *
 * Both edit the imported settings (tabs.system of a .zpinproj written by OpenOCD Studio) in place: a region's
 * ORIGIN/LENGTH item, a clock key (.ioc), a #pragma config, a #define. OpenOCD Studio's "Write back to project"
 * puts the changed values into the project's own files. A clock setting the project does not set yet can be
 * added (.ioc key, #pragma config); register writes and #defines can only be changed where they already are.
 *
 *   window.SystemViews.memory(container, settings, onChange)
 *   window.SystemViews.clock(container, settings, onChange)
 */
(function () {
  "use strict";

  const SVG = "http://www.w3.org/2000/svg";

  // ── small helpers ───────────────────────────────────────────────────────
  function svg(tag, attrs, parent) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    if (parent) parent.append(node);
    return node;
  }
  function text(parent, x, y, content, attrs) {
    const node = svg("text", { x, y, ...(attrs || {}) }, parent);
    node.textContent = content;
    return node;
  }
  function el(tag, cls, content) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (content !== undefined) node.textContent = content;
    return node;
  }

  /** 0x..., decimal, 36K, 1M, 0x000800, 11.111L (C suffixes) */
  function parseNum(value) {
    if (value === undefined || value === null) return undefined;
    const t = String(value).trim().replace(/[uUlL]+$/, "");
    let m = /^0x([0-9a-f]+)$/i.exec(t);
    if (m) return parseInt(m[1], 16);
    m = /^(\d+)\s*([KkMm])$/.exec(t);
    if (m) return parseInt(m[1], 10) * (/[Kk]/.test(m[2]) ? 1024 : 1024 * 1024);
    m = /^-?\d+(\.\d+)?$/.exec(t);
    if (m) return Number(t);
    return undefined;
  }

  /** Write `n` the way `like` was written: 36K stays K, 0x000800 keeps its width and case, decimal stays decimal. */
  function formatLike(like, n) {
    const t = String(like || "").trim();
    if (/^\d+\s*[Kk]$/.test(t) && n % 1024 === 0) return `${n / 1024}K`;
    if (/^\d+\s*[Mm]$/.test(t) && n % (1024 * 1024) === 0) return `${n / (1024 * 1024)}M`;
    if (/^\d+$/.test(t)) return String(n);
    const m = /^0([xX])([0-9a-fA-F]+)$/.exec(t);
    const upper = m ? /[A-F]/.test(m[2]) && !/[a-f]/.test(m[2]) : false;
    const width = m && m[2].length > 1 && m[2].startsWith("0") ? m[2].length : 0;
    let hex = n.toString(16);
    if (upper) hex = hex.toUpperCase();
    if (width) hex = hex.padStart(width, "0");
    return `0${m ? m[1] : "x"}${hex}`;
  }

  function hex(n) { return `0x${n.toString(16).toUpperCase()}`; }
  function bytes(n) {
    if (n >= 1024 * 1024 && n % (1024 * 1024) === 0) return `${n / (1024 * 1024)} MiB`;
    if (n >= 1024 && n % 1024 === 0) return `${n / 1024} KiB`;
    if (n >= 1024) return `${(n / 1024).toFixed(1)} KiB`;
    return `${n} B`;
  }
  function hz(f) {
    if (f === undefined || !isFinite(f)) return "—";
    if (f >= 1e6) return `${+(f / 1e6).toFixed(3)} MHz`;
    if (f >= 1e3) return `${+(f / 1e3).toFixed(3)} kHz`;
    return `${+f.toFixed(3)} Hz`;
  }
  function seconds(s) {
    if (!isFinite(s)) return "—";
    if (s >= 1) return `${+s.toFixed(2)} s`;
    if (s >= 1e-3) return `${+(s * 1e3).toFixed(2)} ms`;
    return `${+(s * 1e6).toFixed(1)} µs`;
  }

  // ── settings access shared by both views ───────────────────────────────
  function access(settings, onChange) {
    const items = settings.items;
    const editable = (item) => item && !item.readOnly;
    /** The item a key names: the .ioc key, the #pragma config key, the #define or register name. */
    function find(key) {
      const all = items.filter((i) => i.source.key === key || i.name === key);
      return all.find(editable) || all[0];
    }
    function get(key, fallback) {
      const item = find(key);
      return item ? item.value : fallback;
    }
    /** Change a value; add the setting when the project does not have it and it can be added. */
    function set(key, value, how) {
      const item = find(key);
      if (item) {
        if (item.readOnly) return false;
        item.value = String(value);
      } else {
        const anchor = how && how.kind === "pragma" ? items.filter((i) => i.source.kind === "pragma" && !i.added).at(-1)
          : how && how.kind === "ioc" ? items.find((i) => i.source.kind === "ioc") : undefined;
        if (!anchor) return false;
        items.push({
          id: `added:${how.kind}:${key}`, group: how.group || "clock", name: key, value: String(value), original: "", added: true,
          help: "added here; written into the project on Write back",
          source: { kind: how.kind, file: anchor.source.file, line: anchor.source.line, text: anchor.source.text, key },
        });
      }
      onChange();
      return true;
    }
    /** Can `key` be changed (it is in the project and editable) or added? */
    function can(key, how) {
      const item = find(key);
      if (item) return editable(item);
      if (how && how.kind === "pragma") return items.some((i) => i.source.kind === "pragma");
      if (how && how.kind === "ioc") return items.some((i) => i.source.kind === "ioc");
      return false;
    }
    return { find, get, set, can };
  }

  // ═══════════════════════════════════════════════════════════════════════
  // Memory map
  // ═══════════════════════════════════════════════════════════════════════

  let memSelected = null; // region key

  function memoryRegions(settings) {
    const spaces = new Map(); // "file|PAGE0" -> { file, page, regions: Map }
    for (const item of settings.items) {
      if (item.source.kind !== "linker") continue;
      const m = /^linker:(.*):(?:(PAGE\d+)\.)?([^.:]+)\.(origin|length)$/.exec(item.id);
      if (!m) continue;
      const file = m[1], region = m[3], field = m[4];
      let page = m[2] || "";
      // XC16 / avr-gcc: data memory is its own address space (attributes with !x, or the name says so)
      if (!page && /\.gld$/i.test(file)) {
        const attrs = /\(([^)]*)\)\s*:/.exec(item.source.text || "")?.[1] || "";
        page = /!\s*x|^\s*a?\s*!/.test(attrs) || /^(data|sfr|ram)$/i.test(region) ? "data space" : "program space";
      }
      const spaceKey = `${file}|${page}`;
      if (!spaces.has(spaceKey)) spaces.set(spaceKey, { file, page, regions: new Map() });
      const regions = spaces.get(spaceKey).regions;
      if (!regions.has(region)) regions.set(region, { key: `${spaceKey}|${region}`, name: region, file, page });
      regions.get(region)[field] = item;
    }
    const out = [];
    for (const space of spaces.values()) {
      const list = [...space.regions.values()]
        .filter((r) => r.origin && r.length)
        .map((r) => ({ ...r, start: parseNum(r.origin.value), size: parseNum(r.length.value) }))
        .filter((r) => r.start !== undefined && r.size !== undefined)
        .sort((a, b) => a.start - b.start || b.size - a.size);
      if (list.length) out.push({ ...space, list });
    }
    return out;
  }

  // The images that share one flash. The linker file or the region says which is which; with no word about it, the
  // image at the lowest address is the bootloader, for it is the one that starts.
  const ROLES = {
    boot: { label: "Bootloader", fill: "var(--mauve)" },
    app: { label: "Application", fill: "var(--green)" },
    record: { label: "Image record", fill: "var(--yellow)" },
    params: { label: "Parameters", fill: "var(--teal)" },
  };

  function roleByName(region) {
    const said = (text) => {
      if (/param|nvm|nvs|eeprom|storage|calib|settings/i.test(text)) return "params";
      if (/meta|commit|record|trailer|header|manifest|signature/i.test(text)) return "record";
      if (/boot|loader|(^|[_-])bl([_\-.\d]|$)/i.test(text)) return "boot";
      if (/app|slot|firmware|image/i.test(text)) return "app";
      return null;
    };
    return said(region.name) || said(region.file.split("/").pop());
  }

  /** The flash of all linker files in one map, or null when the project has a single image. */
  function flashLayout(spaces) {
    const seen = new Map();
    for (const space of spaces) {
      if (space.page && space.page !== "program space" && space.page !== "PAGE0") continue;
      for (const r of space.list) {
        if (regionKind(r.name) === "ram" || r.start >= 0x20000000 && r.start < 0x40000000) continue;
        const key = `${r.name}|${r.start}|${r.size}`;
        if (!seen.has(key)) seen.set(key, { ...r, role: roleByName(r) });
      }
    }
    const list = [...seen.values()].sort((a, b) => a.start - b.start || b.size - a.size);
    const several = new Set(list.map((r) => r.file)).size > 1;
    if (!list.some((r) => r.role === "boot") && several) {
      const first = list.find((r) => !r.role || r.role === "app");
      const other = first && list.find((r) => r.file !== first.file && r.start > first.start);
      if (other) for (const r of list) if (r.file === first.file && (!r.role || r.role === "app")) r.role = "boot";
    }
    if (!list.some((r) => r.role === "boot")) return null;
    for (const r of list) r.role = r.role || "app";
    if (!list.some((r) => r.role === "app")) return null;
    const problems = [];
    list.forEach((a, i) => list.slice(i + 1).forEach((b) => {
      const shared = Math.min(a.start + a.size, b.start + b.size) - Math.max(a.start, b.start);
      if (shared > 0 && a.file !== b.file) {
        problems.push(`${ROLES[a.role].label} ${a.name} and ${ROLES[b.role].label.toLowerCase()} ${b.name} share ${bytes(shared)} from ${hex(Math.max(a.start, b.start))}: programming one destroys the other.`);
      }
    }));
    return { file: "Flash of the chip", page: "", list, problems };
  }

  function regionKind(name) {
    const n = name.toUpperCase();
    if (/RAM|DATA|^M[01]$|^L\d|DRAM|SRAM|CCM|DTCM|ITCM|STACK|HEAP|EBSS|ESYSMEM|USB_RAM|^RAM/.test(n.replace(/PARAM|PROGRAM/g, ""))) return "ram";
    if (/FLASH|PROGRAM|ROM|BEGIN|BOOT|OTP|CSM|FPUTABLES|IQTABLES|RESET|VECT|IVT|AIVT/.test(n)) return "rom";
    if (/^APP|SLOT|IMAGE|PARAM|META/.test(n)) return "rom";
    return "other";
  }
  const KIND_FILL = { ram: "var(--blue)", rom: "var(--peach)", other: "var(--fg-dim)" };
  const KIND_LABEL = { ram: "RAM", rom: "flash / ROM / vectors", other: "other (config words, peripherals)" };

  function memory(container, settings, onChange) {
    container.replaceChildren();
    const api = access(settings, onChange);
    const spaces = memoryRegions(settings);
    if (!spaces.length) {
      container.append(el("p", "sysv-empty", "No linker MEMORY regions in this project. A project with its own linker file (.ld, .gld, .cmd) shows its memory map here."));
      const ramCard = ramFunctionsCard(settings, [], () => memory(container, settings, onChange), onChange);
      if (ramCard) container.append(ramCard);
      return;
    }
    const wrap = el("div", "sysv-mem");
    const maps = el("div", "sysv-mem-maps");
    const side = el("div", "sysv-mem-side");
    wrap.append(maps, side);
    container.append(wrap);

    const legend = el("div", "sysv-legend");
    for (const kind of ["ram", "rom", "other"]) {
      const chip = el("span", "sysv-legend-item");
      const sw = el("span", "sysv-swatch");
      sw.style.background = KIND_FILL[kind];
      chip.append(sw, KIND_LABEL[kind]);
      legend.append(chip);
    }
    const bad = el("span", "sysv-legend-item");
    const badSw = el("span", "sysv-swatch sysv-swatch-bad");
    bad.append(badSw, "overlap");
    legend.append(bad);
    maps.append(legend);

    const all = spaces.flatMap((s) => s.list);
    if (!memSelected || !all.some((r) => r.key === memSelected)) memSelected = all[0].key;

    const redraw = () => memory(container, settings, onChange);

    const tags = sectionTags(settings);
    const layout = flashLayout(spaces);
    if (layout) {
      const title = el("div", "sysv-mem-title", "Flash of the chip: bootloader and application");
      maps.append(title);
      const names = el("div", "sysv-legend");
      for (const role of Object.keys(ROLES)) {
        const parts = layout.list.filter((r) => r.role === role);
        if (!parts.length) continue;
        const chip = el("span", "sysv-legend-item");
        const sw = el("span", "sysv-swatch");
        sw.style.background = ROLES[role].fill;
        chip.append(sw, `${ROLES[role].label} ${hex(parts[0].start)}, ${bytes(parts.reduce((sum, r) => sum + r.size, 0))}`);
        names.append(chip);
      }
      maps.append(names);
      maps.append(drawSpace(layout, redraw, api, onChange));
    }
    for (const space of spaces) {
      space.tags = tags;
      const title = el("div", "sysv-mem-title", `${space.file.split("/").pop()}${space.page ? ` · ${space.page}` : ""}`);
      title.title = space.file;
      maps.append(title);
      maps.append(drawSpace(space, redraw, api, onChange));
    }

    // Details of the selected region
    const region = all.find((r) => r.key === memSelected);
    side.append(regionEditor(region, all, redraw, onChange));
    side.append(memProblems(spaces, layout));
    const ramCard = ramFunctionsCard(settings, all, redraw, onChange);
    if (ramCard) side.append(ramCard);
  }

  /** One address space as a vertical bar: blocks sized by log2(size), gaps between them marked, overlaps red. */
  function drawSpace(space, redraw, api, onChange) {
    const W = 560, barX = 150, barW = 250;
    const blocks = [];
    let y = 8;
    let prevEnd = null;
    const ends = [];
    for (const r of space.list) {
      const end = r.start + r.size;
      if (prevEnd !== null && r.start > prevEnd) {
        blocks.push({ gap: true, start: prevEnd, size: r.start - prevEnd, y, h: 16 });
        y += 16;
      }
      const overlap = ends.some((e) => e.end > r.start && e.start < end);
      const h = Math.max(24, Math.min(120, 8 + 7 * Math.log2(Math.max(r.size, 2))));
      blocks.push({ r, y, h, overlap });
      ends.push({ start: r.start, end });
      y += h + 2;
      prevEnd = prevEnd === null ? end : Math.max(prevEnd, end);
    }
    const H = y + 8;
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", class: "sysv-mem-svg", role: "img" });
    svg("title", {}, root).textContent = `Memory regions of ${space.file}${space.page ? ` ${space.page}` : ""}`;
    const defs = svg("defs", {}, root);
    const pat = svg("pattern", { id: "sysvGap", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    svg("line", { x1: 0, y1: 0, x2: 0, y2: 6, stroke: "var(--border)", "stroke-width": 2 }, pat);

    for (const b of blocks) {
      if (b.gap) {
        svg("rect", { x: barX, y: b.y + 2, width: barW, height: b.h - 4, fill: "url(#sysvGap)", opacity: 0.8 }, root);
        text(root, barX + barW + 10, b.y + b.h / 2 + 4, `gap ${bytes(b.size)}`, { class: "sysv-mem-gap" });
        continue;
      }
      const r = b.r;
      const kind = regionKind(r.name);
      const selected = r.key === memSelected;
      const changed = r.origin.value !== r.origin.original || r.length.value !== r.length.original;
      const g = svg("g", { class: `sysv-mem-block${selected ? " selected" : ""}`, tabindex: 0, role: "button", "aria-label": `${r.role ? `${ROLES[r.role].label} ` : ""}${r.name} ${hex(r.start)} ${bytes(r.size)}` }, root);
      svg("rect", {
        x: barX, y: b.y, width: barW, height: b.h, rx: 4,
        fill: r.role ? ROLES[r.role].fill : KIND_FILL[kind], "fill-opacity": selected ? 0.95 : 0.7,
        stroke: b.overlap ? "var(--red)" : selected ? "var(--fg)" : "var(--bg)", "stroke-width": b.overlap || selected ? 2 : 1,
      }, g);
      if (b.overlap) svg("rect", { x: barX, y: b.y, width: barW, height: b.h, rx: 4, fill: "var(--red)", "fill-opacity": 0.35 }, g);
      text(g, barX + 10, b.y + Math.min(b.h / 2 + 4, 17), `${r.role ? `${ROLES[r.role].label} · ` : ""}${r.name}${changed ? " •" : ""}`, { class: "sysv-mem-name" });
      if (b.h >= 38) text(g, barX + 10, b.y + 33, bytes(r.size), { class: "sysv-mem-size" });
      // RAM function sections that load from / run in this region
      const here = (space.tags || []).filter((t) => t.region === r.name && (!t.file || t.file === r.file));
      here.forEach((t, i) => {
        const label = `${t.section} ${t.field === "run" ? "runs here" : "loaded here"}`;
        const w = 9 + label.length * 6.2;
        const tx = barX + barW - w - 6, ty = b.y + 5 + i * 17;
        if (ty + 14 > b.y + b.h) return;
        svg("rect", { x: tx, y: ty, width: w, height: 14, rx: 7, class: `sysv-mem-tag ${t.field}` }, g);
        text(g, tx + w / 2, ty + 10.5, label, { class: "sysv-mem-tagtext", "text-anchor": "middle" });
      });
      // addresses on the left: start at the top, end at the bottom
      text(root, barX - 8, b.y + 11, hex(r.start), { class: "sysv-mem-addr", "text-anchor": "end" });
      if (b.h >= 30) text(root, barX - 8, b.y + b.h - 3, hex(r.start + r.size - 1), { class: "sysv-mem-addr sysv-dim", "text-anchor": "end" });
      // size on the right
      text(root, barX + barW + 10, b.y + Math.min(b.h / 2 + 4, 17), bytes(r.size), { class: "sysv-mem-side-size" });
      const select = () => { memSelected = r.key; redraw(); };
      g.addEventListener("click", select);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); } });

      // Drag handle on the bottom edge: drag to resize (LENGTH), in steps that keep the size aligned.
      if (!r.length.readOnly) {
        const handle = svg("rect", { x: barX + barW / 2 - 22, y: b.y + b.h - 5, width: 44, height: 8, rx: 3, class: "sysv-mem-handle" }, root);
        svg("title", {}, handle).textContent = "Drag to change the length";
        handle.addEventListener("pointerdown", (e) => {
          e.preventDefault();
          e.stopPropagation();
          memSelected = r.key;
          handle.setPointerCapture(e.pointerId);
          const startY = e.clientY;
          const startSize = r.size;
          const align = Math.max(2, 2 ** Math.max(1, Math.floor(Math.log2(startSize)) - 5));
          const tip = text(root, barX + barW / 2, b.y + b.h + 16, "", { class: "sysv-mem-tip", "text-anchor": "middle" });
          let size = startSize;
          const move = (ev) => {
            const dy = ev.clientY - startY;
            size = Math.max(align, Math.round((startSize * Math.pow(2, dy / 60)) / align) * align);
            tip.textContent = `${bytes(size)} (${hex(size)})`;
          };
          const up = () => {
            handle.removeEventListener("pointermove", move);
            handle.removeEventListener("pointerup", up);
            if (size !== startSize) r.length.value = formatLike(r.length.original || r.length.value, size);
            onChange();
            redraw();
          };
          handle.addEventListener("pointermove", move);
          handle.addEventListener("pointerup", up);
        });
      }
    }
    return root;
  }

  /** RAM function sections (load/run region items) from the settings. */
  function sectionTags(settings) {
    const out = [];
    for (const item of settings.items) {
      const m = /^section:(.*):(.+)\.(run|load)$/.exec(item.id);
      if (m) out.push({ file: m[1], section: m[2], field: m[3], region: item.value, item });
    }
    return out;
  }

  /** The functions in RAM, the ones that could move there, and where the RAM function section loads and runs. */
  function ramFunctionsCard(settings, all, redraw, onChange) {
    const funcs = settings.items.filter((i) => i.source.kind === "ramfunc");
    const tags = sectionTags(settings);
    if (!funcs.length && !tags.length) return null;
    const box = el("div", "sysv-card");
    box.append(el("h4", "", "RAM functions"));
    box.append(el("div", "sysv-dim", "Code copied from flash to RAM at start-up: faster, and it runs while the flash is erased or programmed."));
    if (tags.length) {
      const form = el("div", "sysv-form");
      for (const t of tags) {
        form.append(el("label", "", `${t.section} ${t.field === "run" ? "runs in" : "loads from"}`));
        const select = document.createElement("select");
        select.className = "sysv-ctl";
        const regions = new Set([...(t.item.options || []), ...all.filter((r) => r.file === t.file).map((r) => r.name), t.item.value]);
        for (const name of regions) {
          const o = document.createElement("option");
          o.value = name;
          o.textContent = name;
          select.append(o);
        }
        select.value = t.item.value;
        select.disabled = Boolean(t.item.readOnly);
        select.title = t.item.help || "";
        select.addEventListener("change", () => { t.item.value = select.value; onChange(); redraw(); });
        form.append(select);
        form.append(el("span", "sysv-was", t.item.value !== t.item.original ? `was ${t.item.original}` : ""));
      }
      box.append(form);
    }
    const inRam = funcs.filter((f) => f.value === "RAM");
    const list = el("ul", "sysv-ramlist");
    for (const f of inRam) {
      const li = el("li", f.value !== f.original ? "changed" : "");
      const name = el("span", "sysv-fn", `${f.name}()`);
      name.title = `${f.source.file}:${f.source.line}\n${f.help || ""}`;
      const out = el("button", "btn sysv-mini", "→ flash");
      out.type = "button";
      out.title = "Run it from flash: the RAM marker is taken off on Write back";
      out.addEventListener("click", () => { f.value = "flash"; onChange(); redraw(); });
      li.append(name, el("span", "sysv-dim", f.value !== f.original ? " moved here" : ` ${f.source.file.split("/").pop()}`), out);
      list.append(li);
    }
    if (!inRam.length) list.append(el("li", "sysv-dim", "No function runs from RAM."));
    box.append(list);
    const movedOut = funcs.filter((f) => f.value === "flash" && f.original === "RAM");
    if (movedOut.length) box.append(el("div", "sysv-was", `to flash on Write back: ${movedOut.map((f) => f.name).join(", ")}`));
    const candidates = funcs.filter((f) => f.value === "flash" && f.original === "flash");
    if (candidates.length) {
      const row = el("div", "sysv-actions");
      const select = document.createElement("select");
      select.className = "sysv-ctl";
      select.setAttribute("aria-label", "Function to run from RAM");
      for (const f of candidates.sort((a, b) => a.name.localeCompare(b.name))) {
        const o = document.createElement("option");
        o.value = f.id;
        o.textContent = `${f.name}()  · ${f.source.file.split("/").pop()}`;
        select.append(o);
      }
      const add = el("button", "btn", "Run from RAM");
      add.type = "button";
      add.title = (funcs.find((f) => f.source.newMarker) || {}).source?.newMarker
        ? `Write back puts ${funcs.find((f) => f.source.newMarker).source.newMarker.replace(/\w+(?=,)/, "<name>")} before the definition` : "";
      add.addEventListener("click", () => {
        const f = funcs.find((x) => x.id === select.value);
        if (f) { f.value = "RAM"; onChange(); redraw(); }
      });
      row.append(select, add);
      box.append(row);
    }
    return box;
  }

  function regionEditor(region, all, redraw, onChange) {
    const box = el("div", "sysv-card");
    if (!region) return box;
    box.append(el("h4", "", region.name));
    const kind = regionKind(region.name);
    box.append(el("div", "sysv-dim", `${KIND_LABEL[kind]} · ${region.file.split("/").pop()}${region.page ? ` ${region.page}` : ""} line ${region.origin.source.line}`));
    const form = el("div", "sysv-form");
    const row = (label, item, help) => {
      const l = el("label", "", label);
      const input = document.createElement("input");
      input.type = "text";
      input.value = item.value;
      input.disabled = Boolean(item.readOnly);
      input.title = help;
      input.addEventListener("change", () => {
        if (parseNum(input.value) === undefined) { input.classList.add("bad"); return; }
        item.value = input.value.trim();
        onChange();
        redraw();
      });
      const was = el("span", "sysv-was", item.value !== item.original ? `was ${item.original}` : "");
      form.append(l, input, was);
    };
    row("Origin", region.origin, "ORIGIN: start address");
    row("Length", region.length, "LENGTH: size in bytes (0x..., decimal, or K/M)");
    // End address, editable: changes the length
    const endLabel = el("label", "", "End (last byte)");
    const endInput = document.createElement("input");
    endInput.type = "text";
    endInput.value = hex(region.start + region.size - 1);
    endInput.disabled = Boolean(region.length.readOnly);
    endInput.addEventListener("change", () => {
      const end = parseNum(endInput.value);
      if (end === undefined || end < region.start) { endInput.classList.add("bad"); return; }
      region.length.value = formatLike(region.length.original || region.length.value, end - region.start + 1);
      onChange();
      redraw();
    });
    form.append(endLabel, endInput, el("span", "", ""));
    box.append(form);

    // Quick actions: grow into the gap after it / shrink to leave room, split-free like nRF Connect's editor.
    const actions = el("div", "sysv-actions");
    const next = all.filter((r) => r.file === region.file && r.page === region.page && r.start > region.start).sort((a, b) => a.start - b.start)[0];
    const end = region.start + region.size;
    if (next && next.start > end && regionKind(next.name) === kind && !region.length.readOnly) {
      const grow = el("button", "btn", `Grow into the ${bytes(next.start - end)} gap`);
      grow.type = "button";
      grow.addEventListener("click", () => { region.length.value = formatLike(region.length.original || region.length.value, next.start - region.start); onChange(); redraw(); });
      actions.append(grow);
    }
    if (next && next.start < end && !region.length.readOnly) {
      const fit = el("button", "btn", `Shrink to end before ${next.name}`);
      fit.type = "button";
      fit.addEventListener("click", () => { region.length.value = formatLike(region.length.original || region.length.value, next.start - region.start); onChange(); redraw(); });
      actions.append(fit);
    }
    const changed = region.origin.value !== region.origin.original || region.length.value !== region.length.original;
    if (changed) {
      const undo = el("button", "btn", "Undo this region");
      undo.type = "button";
      undo.addEventListener("click", () => { region.origin.value = region.origin.original; region.length.value = region.length.original; onChange(); redraw(); });
      actions.append(undo);
    }
    if (actions.childElementCount) box.append(actions);
    return box;
  }

  function memProblems(spaces, layout) {
    const box = el("div", "sysv-card");
    box.append(el("h4", "", "Checks"));
    const list = el("ul", "sysv-checks");
    let count = 0;
    for (const space of spaces) {
      const regions = space.list;
      for (let i = 0; i < regions.length; i++) {
        for (let j = i + 1; j < regions.length; j++) {
          const a = regions[i], b = regions[j];
          if (a.start < b.start + b.size && b.start < a.start + a.size) {
            const li = el("li", "bad", `${a.name} and ${b.name} overlap (${hex(Math.max(a.start, b.start))}–${hex(Math.min(a.start + a.size, b.start + b.size) - 1)})`);
            list.append(li);
            count++;
          }
        }
      }
    }
    for (const r of spaces.flatMap((s) => s.list)) {
      if (r.size <= 0) { list.append(el("li", "bad", `${r.name}: length is 0`)); count++; }
    }
    // two regions of one file that overlap are listed above already
    for (const problem of layout?.problems || []) { list.append(el("li", "bad", problem)); count++; }
    if (!count) list.append(el("li", "good", layout ? "No overlapping regions; bootloader and application are apart." : "No overlapping regions."));
    box.append(list);
    box.append(el("p", "sysv-dim", "Drag a block's bottom handle to resize it, or type the values. Regions the chip has in silicon (flash, RAM sizes) are not checked: keep them inside the part's memory."));
    return box;
  }

  // ═══════════════════════════════════════════════════════════════════════
  // Clock tree
  // ═══════════════════════════════════════════════════════════════════════

  const local = { posc: 8e6 }; // values the project does not hold (crystal frequency), kept on this page only

  const divOf = (value, fallback) => {
    const m = /DIV(\d+)$/i.exec(String(value || ""));
    return m ? Number(m[1]) : fallback;
  };

  // STM32: the families whose .ioc keys (RCC.PLLM/PLLN/PLLR...) this model knows, with the datasheet limits.
  const STM32 = {
    G0: { sys: 64e6, vco: [64e6, 344e6], pllIn: [2.66e6, 16e6], m: 8, n: [8, 86], r: [2, 8], p: [2, 32], q: [2, 8], sysOut: "R", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APBCLKDivider", "PCLK", 64e6]] },
    G4: { sys: 170e6, vco: [96e6, 344e6], pllIn: [2.66e6, 16e6], m: 16, n: [8, 127], r: [2, 8], p: [2, 31], q: [2, 8], sysOut: "R", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APB1CLKDivider", "PCLK1", 170e6], ["RCC.APB2CLKDivider", "PCLK2", 170e6]] },
    L4: { sys: 80e6, vco: [64e6, 344e6], pllIn: [4e6, 16e6], m: 8, n: [8, 86], r: [2, 8], p: [7, 17], q: [2, 8], sysOut: "R", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APB1CLKDivider", "PCLK1", 80e6], ["RCC.APB2CLKDivider", "PCLK2", 80e6]] },
    WB: { sys: 64e6, vco: [96e6, 344e6], pllIn: [2.66e6, 16e6], m: 8, n: [6, 127], r: [2, 8], p: [2, 32], q: [2, 8], sysOut: "R", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APB1CLKDivider", "PCLK1", 64e6], ["RCC.APB2CLKDivider", "PCLK2", 64e6]] },
    F4: { sys: 168e6, vco: [100e6, 432e6], pllIn: [1e6, 2e6], m: 63, n: [50, 432], r: [2, 7], p: [2, 8], q: [2, 15], sysOut: "P", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APB1CLKDivider", "PCLK1", 42e6], ["RCC.APB2CLKDivider", "PCLK2", 84e6]] },
    F7: { sys: 216e6, vco: [100e6, 432e6], pllIn: [1e6, 2e6], m: 63, n: [50, 432], r: [2, 7], p: [2, 8], q: [2, 15], sysOut: "P", ahbKey: "RCC.AHBCLKDivider", apb: [["RCC.APB1CLKDivider", "PCLK1", 54e6], ["RCC.APB2CLKDivider", "PCLK2", 108e6]] },
  };

  function stm32Tree(S, device) {
    const fam = String(device || "").toUpperCase().replace(/^STM32/, "").slice(0, 2);
    const L = STM32[fam];
    if (!L) return { unsupported: `STM32${fam}: this family's clock tree is not modelled yet (G0, G4, L4, WB, F4, F7 are). Its .ioc clock keys are in the System workspace, Settings.` };
    const ioc = { kind: "ioc", group: "clock" };
    const hsi = parseNum(S.get("RCC.HSI_VALUE", "16000000")) || 16e6;
    const hse = parseNum(S.get("RCC.HSE_VALUE", "8000000")) || 8e6;
    const pllSrc = S.get("RCC.PLLSourceVirtual", fam === "F4" || fam === "F7" ? "RCC_PLLSOURCE_HSI" : "RCC_PLLSOURCE_HSI");
    const pllIn = /HSE/.test(pllSrc) ? hse : hsi;
    const m = divOf(S.get("RCC.PLLM", "RCC_PLLM_DIV1"), Number(S.get("RCC.PLLM", "1")) || 1);
    const n = Number(S.get("RCC.PLLN", "8")) || 8;
    const r = divOf(S.get("RCC.PLLR", "RCC_PLLR_DIV2"), 2);
    const p = divOf(S.get("RCC.PLLP", "RCC_PLLP_DIV2"), 2);
    const q = divOf(S.get("RCC.PLLQ", "RCC_PLLQ_DIV2"), 2);
    const ref = pllIn / m, vco = ref * n;
    const outR = vco / r, outP = vco / p, outQ = vco / q;
    const pllSys = L.sysOut === "R" ? outR : outP;
    const sysSrc = S.get("RCC.SYSCLKSource", "RCC_SYSCLKSOURCE_HSI");
    const sysclk = /PLL/.test(sysSrc) ? pllSys : /HSE/.test(sysSrc) ? hse : hsi;
    const ahbDiv = divOf(S.get(L.ahbKey, "RCC_SYSCLK_DIV1"), 1);
    const hclk = sysclk / ahbDiv;
    const range = (v, [lo, hi]) => (v < lo || v > hi ? `outside ${hz(lo)}–${hz(hi)}` : undefined);
    const nodes = [], edges = [];
    const usesPll = /PLL/.test(sysSrc);
    nodes.push({ id: "hsi", col: 0, row: 0, title: "HSI RC", freq: hsi, kind: "source" });
    nodes.push({ id: "hse", col: 0, row: 2, title: "HSE crystal", freq: hse, kind: "source",
      control: { type: "number", value: hse, unit: "Hz", disabled: !S.can("RCC.HSE_VALUE", ioc), set: (v) => S.set("RCC.HSE_VALUE", String(Math.round(v)), ioc) } });
    nodes.push({ id: "pllsrc", col: 1, row: 1, title: "PLL source", kind: "mux", freq: pllIn,
      control: { type: "select", value: /HSE/.test(pllSrc) ? "RCC_PLLSOURCE_HSE" : "RCC_PLLSOURCE_HSI", options: [["RCC_PLLSOURCE_HSI", "HSI"], ["RCC_PLLSOURCE_HSE", "HSE"]],
        disabled: !S.can("RCC.PLLSourceVirtual", ioc), set: (v) => S.set("RCC.PLLSourceVirtual", v, ioc) } });
    nodes.push({ id: "m", col: 2, row: 1, title: "/ M", kind: "div", freq: ref, bad: usesPll ? range(ref, L.pllIn) : undefined,
      control: { type: "select", value: `RCC_PLLM_DIV${m}`, options: Array.from({ length: L.m }, (_, i) => [`RCC_PLLM_DIV${i + 1}`, `/${i + 1}`]),
        disabled: !S.can("RCC.PLLM", ioc), set: (v) => S.set("RCC.PLLM", v, ioc) } });
    nodes.push({ id: "n", col: 3, row: 1, title: "× N (VCO)", kind: "mul", freq: vco, bad: usesPll ? range(vco, L.vco) : undefined,
      control: { type: "number", value: n, min: L.n[0], max: L.n[1], disabled: !S.can("RCC.PLLN", ioc), set: (v) => S.set("RCC.PLLN", String(Math.round(v)), ioc) } });
    const divSel = (key, prefix, lim, cur) => ({ type: "select", value: `${prefix}${cur}`, options: Array.from({ length: lim[1] - lim[0] + 1 }, (_, i) => [`${prefix}${lim[0] + i}`, `/${lim[0] + i}`]), disabled: !S.can(key, ioc), set: (v) => S.set(key, v, ioc) });
    nodes.push({ id: "p", col: 4, row: 0, title: "/ P", kind: "div", freq: outP, control: divSel("RCC.PLLP", "RCC_PLLP_DIV", L.p, p), note: L.sysOut === "P" ? "→ SYSCLK" : "PLLPCLK" });
    nodes.push({ id: "q", col: 4, row: 1, title: "/ Q", kind: "div", freq: outQ, control: divSel("RCC.PLLQ", "RCC_PLLQ_DIV", L.q, q), note: "PLLQCLK (USB, RNG...)" });
    nodes.push({ id: "r", col: 4, row: 2, title: "/ R", kind: "div", freq: outR, control: divSel("RCC.PLLR", "RCC_PLLR_DIV", L.r, r), note: L.sysOut === "R" ? "→ SYSCLK" : "PLLRCLK",
      bad: L.sysOut === "R" && usesPll && outR > L.sys ? `over ${hz(L.sys)}` : undefined });
    nodes.push({ id: "sysmux", col: 5, row: 1, title: "SYSCLK source", kind: "mux", freq: sysclk, bad: sysclk > L.sys ? `SYSCLK over ${hz(L.sys)}` : undefined,
      control: { type: "select", value: sysSrc, options: [["RCC_SYSCLKSOURCE_HSI", "HSI"], ["RCC_SYSCLKSOURCE_HSE", "HSE"], ["RCC_SYSCLKSOURCE_PLLCLK", "PLL"]],
        disabled: !S.can("RCC.SYSCLKSource", ioc), set: (v) => S.set("RCC.SYSCLKSource", v, ioc) } });
    nodes.push({ id: "ahb", col: 6, row: 1, title: "AHB prescaler", kind: "div", freq: hclk, note: "HCLK",
      control: { type: "select", value: `RCC_SYSCLK_DIV${ahbDiv}`, options: [1, 2, 4, 8, 16, 64, 128, 256, 512].map((d) => [`RCC_SYSCLK_DIV${d}`, `/${d}`]),
        disabled: !S.can(L.ahbKey, ioc), set: (v) => S.set(L.ahbKey, v, ioc) } });
    L.apb.forEach(([key, label, max], i) => {
      const d = divOf(S.get(key, "RCC_HCLK_DIV1"), 1);
      const f = hclk / d;
      nodes.push({ id: `apb${i}`, col: 7, row: i * 2, title: `APB${L.apb.length > 1 ? i + 1 : ""} prescaler`, kind: "div", freq: f, note: `${label} · timers ${hz(d === 1 ? f : 2 * f)}`,
        bad: f > max ? `over ${hz(max)}` : undefined,
        control: { type: "select", value: `RCC_HCLK_DIV${d}`, options: [1, 2, 4, 8, 16].map((x) => [`RCC_HCLK_DIV${x}`, `/${x}`]), disabled: !S.can(key, ioc), set: (v) => S.set(key, v, ioc) } });
      edges.push(["ahb", `apb${i}`, true]);
    });
    edges.push(["hsi", "pllsrc", !/HSE/.test(pllSrc)], ["hse", "pllsrc", /HSE/.test(pllSrc)], ["pllsrc", "m", true], ["m", "n", true],
      ["n", "p", true], ["n", "q", true], ["n", "r", true],
      [L.sysOut === "R" ? "r" : "p", "sysmux", usesPll], ["hsi", "sysmux", /HSI/.test(sysSrc)], ["hse", "sysmux", /HSE/.test(sysSrc)], ["sysmux", "ahb", true]);
    // Independent watchdog from LSI
    const lsi = parseNum(S.get("RCC.LSI_VALUE", "32000")) || 32000;
    const iwdgPre = S.find("IWDG.Prescaler");
    if (iwdgPre || S.find("IWDG.Reload")) {
      const pre = divOf(S.get("IWDG.Prescaler", "IWDG_PRESCALER_4"), 4);
      const reload = parseNum(S.get("IWDG.Reload", "4095")) ?? 4095;
      nodes.push({ id: "lsi", col: 0, row: 4, title: "LSI RC", freq: lsi, kind: "source" });
      nodes.push({ id: "iwdg", col: 2, row: 4, title: "IWDG", kind: "wdt", freq: lsi / pre, note: `timeout ${seconds(((reload + 1) * pre) / lsi)}`,
        control: { type: "select", value: `IWDG_PRESCALER_${pre}`, options: [4, 8, 16, 32, 64, 128, 256].map((x) => [`IWDG_PRESCALER_${x}`, `/${x}`]), disabled: !S.can("IWDG.Prescaler", ioc), set: (v) => S.set("IWDG.Prescaler", v, ioc) } });
      edges.push(["lsi", "iwdg", true]);
    }
    return {
      nodes, edges,
      summary: [["SYSCLK", sysclk, sysclk > L.sys], ["HCLK", hclk], ["VCO", vco, usesPll && !!range(vco, L.vco)]],
      notes: ["CubeMX recomputes its own …Freq_Value figures when the .ioc is opened; generate code there after the write-back."],
    };
  }

  // Microchip dsPIC33/PIC24 oscillator: FRC 7.37 MHz, PLL N1/M/N2, FCY = FOSC/2; watchdog from LPRC.
  function dspicTree(S, settings) {
    const dev = String(settings.device || "").toUpperCase();
    const eSeries = /33E|33C|33CH|24E|33EP|24EP/.test(dev);
    const L = eSeries ? { fin: [0.8e6, 8e6], vco: [120e6, 340e6], fosc: 140e6, label: "dsPIC33E/PIC24E" } : { fin: [0.8e6, 8e6], vco: [100e6, 200e6], fosc: 80e6, label: "dsPIC33F/PIC24H" };
    const pragma = { kind: "pragma", group: "clock" };
    const wdtHow = { kind: "pragma", group: "watchdog" };
    const frc = 7.37e6;
    const fnosc = S.get("FNOSC", "FRC");
    const has = (k) => !!S.find(k);
    const reg = (k, fallback) => (has(k) ? parseNum(S.get(k)) : fallback);
    const pllpre = reg("CLKDIVbits.PLLPRE", 0) ?? 0;
    const pllfbd = reg("PLLFBD", eSeries ? 0x30 : 0x30) ?? 0x30;
    const pllpost = reg("CLKDIVbits.PLLPOST", 1) ?? 1;
    const n1 = pllpre + 2, mm = pllfbd + 2, n2 = pllpost === 0 ? 2 : pllpost === 1 ? 4 : 8;
    const usesPri = /^PRI/.test(fnosc);
    const fin = usesPri ? local.posc : frc;
    const fref = fin / n1, fvco = fref * mm, fpll = fvco / n2;
    const fosc = /PLL/.test(fnosc) ? fpll : fnosc === "PRI" ? local.posc : fnosc === "LPRC" ? 32000 : fnosc === "SOSC" ? 32768 : fnosc === "FRCDIV16" ? frc / 16 : frc;
    const fcy = fosc / 2;
    const usesPll = /PLL/.test(fnosc);
    const range = (v, [lo, hi]) => (v < lo || v > hi ? `outside ${hz(lo)}–${hz(hi)}` : undefined);
    const regControl = (key, value, min, max, map) => has(key) && S.can(key)
      ? { type: "number", value, min, max, set: (v) => S.set(key, String(Math.round(v))) }
      : { type: "static", value: `${map} · reset value`, title: "the code does not write it: the reset value applies" };
    const nodes = [
      { id: "frc", col: 0, row: 0, title: "FRC", freq: frc, kind: "source" },
      { id: "posc", col: 0, row: 2, title: `Primary (${S.get("POSCMD", "NONE")})`, freq: local.posc, kind: "source", note: "crystal: not in the project",
        control: { type: "number", value: local.posc, unit: "Hz", local: true, set: (v) => { local.posc = v; } } },
      { id: "n1", col: 1, row: 1, title: "PLLPRE (N1)", kind: "div", freq: fref, bad: usesPll ? range(fref, L.fin) : undefined,
        control: regControl("CLKDIVbits.PLLPRE", pllpre, 0, 31, `N1 = ${n1}`) },
      { id: "m", col: 2, row: 1, title: "PLLFBD (M)", kind: "mul", freq: fvco, bad: usesPll ? range(fvco, L.vco) : undefined,
        control: regControl("PLLFBD", pllfbd, 0, 511, `M = ${mm}`), note: "VCO" },
      { id: "n2", col: 3, row: 1, title: "PLLPOST (N2)", kind: "div", freq: fpll,
        control: has("CLKDIVbits.PLLPOST") && S.can("CLKDIVbits.PLLPOST")
          ? { type: "select", value: String(pllpost), options: [["0", "/2"], ["1", "/4"], ["3", "/8"]], set: (v) => S.set("CLKDIVbits.PLLPOST", v) }
          : { type: "static", value: `N2 = ${n2} · reset value`, title: "the code does not write it: the reset value applies" } },
      { id: "fnosc", col: 4, row: 1, title: "FNOSC", kind: "mux", freq: fosc, bad: fosc > L.fosc ? `FOSC over ${hz(L.fosc)}` : undefined, note: "FOSC",
        control: { type: "select", value: fnosc, options: ["FRC", "FRCPLL", "PRI", "PRIPLL", "SOSC", "LPRC", "FRCDIV16", "FRCDIVN"].map((x) => [x, x]),
          disabled: !S.can("FNOSC", pragma), set: (v) => S.set("FNOSC", v, pragma) } },
      { id: "fcy", col: 5, row: 1, title: "FCY = FOSC/2", kind: "out", freq: fcy, note: `instruction clock${has("FCY") ? ` · FCY define ${S.get("FCY")}` : ""}`,
        bad: has("FCY") && Math.abs(parseNum(S.get("FCY")) - fcy) > fcy * 0.005 ? `the FCY define says ${hz(parseNum(S.get("FCY")))}` : undefined,
        action: has("FCY") && S.can("FCY") && Math.abs(parseNum(S.get("FCY")) - fcy) > fcy * 0.005
          ? { label: "Set the FCY define to this", run: () => S.set("FCY", `${Math.round(fcy)}UL`) } : undefined },
    ];
    const edges = [["frc", "n1", usesPll && !usesPri], ["posc", "n1", usesPll && usesPri], ["n1", "m", true], ["m", "n2", true], ["n2", "fnosc", usesPll],
      ["frc", "fnosc", fnosc === "FRC" || fnosc === "FRCDIV16" || fnosc === "FRCDIVN"], ["posc", "fnosc", fnosc === "PRI"], ["fnosc", "fcy", true]];
    // Watchdog: LPRC 32 kHz / WDTPRE / WDTPOST
    const on = S.get("FWDTEN", "ON");
    const pre = S.get("WDTPRE", "PR128");
    const post = S.get("WDTPOST", "PS32768");
    const preN = Number(/\d+/.exec(pre)?.[0] || 128), postN = Number(/\d+/.exec(post)?.[0] || 32768);
    nodes.push({ id: "lprc", col: 0, row: 4, title: "LPRC", freq: 32000, kind: "source" });
    nodes.push({ id: "wdtpre", col: 1, row: 4, title: "WDTPRE", kind: "div", freq: 32000 / preN,
      control: { type: "select", value: pre, options: [["PR32", "/32"], ["PR128", "/128"]], disabled: !S.can("WDTPRE", wdtHow), set: (v) => S.set("WDTPRE", v, wdtHow) } });
    nodes.push({ id: "wdtpost", col: 2, row: 4, title: "WDTPOST", kind: "div", freq: 32000 / preN / postN,
      control: { type: "select", value: post, options: [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768].map((x) => [`PS${x}`, `/${x}`]), disabled: !S.can("WDTPOST", wdtHow), set: (v) => S.set("WDTPOST", v, wdtHow) } });
    nodes.push({ id: "wdt", col: 3, row: 4, title: "Watchdog (FWDTEN)", kind: "wdt", note: on === "ON" ? `timeout ≈ ${seconds((preN * postN) / 32000)}` : "off (software can start it)",
      control: { type: "select", value: on, options: [["ON", "ON"], ["OFF", "OFF"]], disabled: !S.can("FWDTEN", wdtHow), set: (v) => S.set("FWDTEN", v, wdtHow) } });
    edges.push(["lprc", "wdtpre", true], ["wdtpre", "wdtpost", true], ["wdtpost", "wdt", on === "ON"]);
    return {
      nodes, edges,
      summary: [["FOSC", fosc, fosc > L.fosc], ["FCY", fcy], ...(usesPll ? [["VCO", fvco, !!range(fvco, L.vco)]] : [])],
      notes: [
        `${L.label} limits: PLL input ${hz(L.fin[0])}–${hz(L.fin[1])}, VCO ${hz(L.vco[0])}–${hz(L.vco[1])}, FOSC up to ${hz(L.fosc)}.`,
        "PLLPRE / PLLFBD / PLLPOST are register writes: they can be changed where the code writes them; a project that leaves them at reset shows the reset values.",
        "A #pragma config the project does not have yet (e.g. WDTPOST) is added after its last #pragma config on Write back.",
      ],
    };
  }

  // TI C2000 (F2802x/3x/5x/6x/2833x): OSCCLK × PLLCR / DIVSEL from the device_support #defines, LSPCLK, watchdog.
  function c2000Tree(S, settings) {
    const dev = String(settings.device || "").toUpperCase();
    const L = /2833|2823/.test(dev) ? { osc: 30e6, max: 150e6, pllcr: 10, osclabel: "XCLKIN 30 MHz" }
      : /2834/.test(dev) ? { osc: 30e6, max: 300e6, pllcr: 10, osclabel: "XCLKIN 30 MHz" }
      : /2806/.test(dev) ? { osc: 10e6, max: 90e6, pllcr: 18, osclabel: "INTOSC1 10 MHz" }
      : /2805/.test(dev) ? { osc: 10e6, max: 60e6, pllcr: 12, osclabel: "INTOSC1 10 MHz" }
      : { osc: 10e6, max: 60e6, pllcr: 12, osclabel: "INTOSC1 10 MHz" };
    const has = (k) => !!S.find(k);
    const pllcr = parseNum(S.get("DSP28_PLLCR", "0")) ?? 0;
    const divsel = parseNum(S.get("DSP28_DIVSEL", "2")) ?? 2;
    const div = divsel <= 1 ? 4 : divsel === 2 ? 2 : 1;
    const pllOut = pllcr ? L.osc * pllcr : L.osc;
    const sysclk = pllOut / div;
    const lospcpItem = S.find("LOSPCP.all");
    const lospcp = lospcpItem ? parseNum(lospcpItem.value) ?? 2 : 2;
    const lsDiv = lospcp === 0 ? 1 : 2 * lospcp;
    const cpuRate = has("CPU_RATE") ? parseNum(S.get("CPU_RATE")) : undefined;
    const cpuFromRate = cpuRate ? 1e9 / cpuRate : undefined;
    const nodes = [
      { id: "osc", col: 0, row: 1, title: "OSCCLK", freq: L.osc, kind: "source", note: L.osclabel },
      { id: "pll", col: 1, row: 1, title: "PLLCR (×)", kind: "mul", freq: pllOut, note: pllcr ? `× ${pllcr}` : "bypassed (0)",
        control: has("DSP28_PLLCR") && S.can("DSP28_PLLCR")
          ? { type: "select", value: String(pllcr), options: Array.from({ length: L.pllcr + 1 }, (_, i) => [String(i), i ? `× ${i}` : "0 (bypass)"]), set: (v) => S.set("DSP28_PLLCR", v) }
          : { type: "static", value: "DSP28_PLLCR not found" } },
      { id: "div", col: 2, row: 1, title: "DIVSEL", kind: "div", freq: sysclk, bad: sysclk > L.max ? `SYSCLK over ${hz(L.max)}` : undefined, note: `/ ${div}`,
        control: has("DSP28_DIVSEL") && S.can("DSP28_DIVSEL")
          ? { type: "select", value: String(divsel), options: [["0", "/4 (0)"], ["1", "/4 (1)"], ["2", "/2"], ["3", "/1"]], set: (v) => S.set("DSP28_DIVSEL", v) }
          : { type: "static", value: "DSP28_DIVSEL not found" } },
      { id: "sys", col: 3, row: 1, title: "SYSCLKOUT", kind: "out", freq: sysclk, note: "CPU clock" },
      { id: "ls", col: 4, row: 0, title: "LOSPCP", kind: "div", freq: sysclk / lsDiv, note: "LSPCLK (SCI, SPI, McBSP)",
        control: lospcpItem && !lospcpItem.readOnly
          ? { type: "select", value: String(lospcp), options: Array.from({ length: 8 }, (_, i) => [formatLike(lospcpItem.original || lospcpItem.value, i), `/${i === 0 ? 1 : 2 * i}`]), set: (v) => { lospcpItem.value = v; } }
          : { type: "static", value: `/${lsDiv} (reset)` } },
      { id: "cpurate", col: 4, row: 2, title: "CPU_RATE", kind: "out", freq: cpuFromRate,
        note: cpuRate ? `${cpuRate} ns per cycle` : "not defined",
        bad: cpuFromRate && Math.abs(cpuFromRate - sysclk) > sysclk * 0.01 ? "DELAY_US will be off: CPU_RATE does not match SYSCLKOUT" : undefined,
        action: cpuFromRate && S.can("CPU_RATE") && Math.abs(cpuFromRate - sysclk) > sysclk * 0.01
          ? { label: "Match SYSCLKOUT", run: () => S.set("CPU_RATE", `${(1e9 / sysclk).toFixed(3)}L`) } : undefined },
    ];
    const edges = [["osc", "pll", true], ["pll", "div", true], ["div", "sys", true], ["sys", "ls", true], ["sys", "cpurate", true]];
    // Watchdog: OSCCLK / 512 / WDPS, 8-bit counter; WDCR bit 6 WDDIS
    const wdcr = S.find("WDCR");
    if (wdcr) {
      const v = parseNum(wdcr.value) ?? 0;
      const wdps = v & 7;
      const wdclk = L.osc / 512 / (wdps <= 1 ? 1 : 2 ** (wdps - 1));
      const disabled = (v & 0x40) !== 0;
      nodes.push({ id: "wd", col: 1, row: 3, title: "Watchdog", kind: "wdt", freq: wdclk,
        note: disabled ? "disabled (WDDIS)" : `timeout ≈ ${seconds(256 / wdclk)}`,
        control: !wdcr.readOnly
          ? { type: "select", value: disabled ? "off" : "on", options: [["on", "enabled"], ["off", "disabled (WDDIS)"]],
            set: (x) => { const n = x === "off" ? (v | 0x40) : (v & ~0x40); wdcr.value = formatLike(wdcr.original || wdcr.value, (n | 0x28) & 0xff); } }
          : { type: "static", value: wdcr.value } });
      edges.push(["osc", "wd", !disabled]);
    }
    return {
      nodes, edges,
      summary: [["SYSCLKOUT", sysclk, sysclk > L.max], ["LSPCLK", sysclk / lsDiv]],
      notes: [
        `${dev || "C2000"}: OSCCLK ${hz(L.osc)}, SYSCLKOUT up to ${hz(L.max)}. DSP28_PLLCR / DSP28_DIVSEL are #defines of the device_support headers (InitSysCtrl → InitPll).`,
        "Watchdog: WDCR writes keep WDCHK = 101 (0x28) as the hardware needs.",
      ],
    };
  }

  /** Is there anything to draw: clock settings of a chip whose tree is modelled? */
  function hasClockTree(settings) {
    if (!(settings.items || []).some((i) => (i.group || "other") === "clock")) return false;
    if (settings.family === "stm32") return Boolean(STM32[String(settings.device || "").toUpperCase().replace(/^STM32/, "").slice(0, 2)]);
    return ["dspic33", "pic24", "c2000"].includes(settings.family);
  }

  function clock(container, settings, onChange) {
    container.replaceChildren();
    let tree;
    const redraw = () => clock(container, settings, onChange);
    const S = access(settings, () => { onChange(); redraw(); });
    if (settings.family === "stm32") tree = stm32Tree(S, settings.device);
    else if (settings.family === "dspic33" || settings.family === "pic24") tree = dspicTree(S, settings);
    else if (settings.family === "c2000") tree = c2000Tree(S, settings);
    else tree = { unsupported: `No clock tree model for ${settings.family}${settings.device ? ` (${settings.device})` : ""}: its clock settings are in the System workspace, Settings.` };
    if (tree.unsupported) {
      container.append(el("p", "sysv-empty", tree.unsupported));
      return;
    }
    drawClockTree(container, tree, redraw);
    const added = settings.items.filter((i) => i.added);
    if (added.length) container.querySelector(".sysv-notes").append(el("li", "", `Added here, written on Write back: ${added.map((i) => `${i.name} = ${i.value}`).join(", ")}`));
  }

  /** Draws `{nodes, edges, summary, notes}`, whoever worked it out: a project's own settings or a Zephyr clock tree. */
  function drawClockTree(container, tree, redraw = () => {}) {
    const chips = el("div", "sysv-chips");
    for (const [label, f, bad] of tree.summary) {
      const chip = el("span", `sysv-chip${bad ? " bad" : ""}`);
      chip.append(el("b", "", label), ` ${hz(f)}`);
      chips.append(chip);
    }
    container.append(chips);

    const CW = 206, NW = 172, NH = 64, RH = 88, X0 = 12, Y0 = 14;
    const cols = Math.max(...tree.nodes.map((n) => n.col)) + 1;
    const rows = Math.max(...tree.nodes.map((n) => n.row)) + 1;
    const W = X0 * 2 + (cols - 1) * CW + NW, H = Y0 * 2 + (rows - 1) * RH + NH + 18;
    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "sysv-clk-svg", role: "img" });
    svg("title", {}, root).textContent = "Clock tree";
    const pos = new Map(tree.nodes.map((n) => [n.id, { x: X0 + n.col * CW, y: Y0 + n.row * RH }]));

    // Edges first (under the nodes)
    for (const [from, to, active] of tree.edges) {
      const a = pos.get(from), b = pos.get(to);
      if (!a || !b) continue;
      const x1 = a.x + NW, y1 = a.y + NH / 2, x2 = b.x, y2 = b.y + NH / 2;
      // Next column: an S curve. Further: along the source's row, then into the target, so it passes between the boxes
      const span = Math.round((x2 - x1) / CW);
      const d = span <= 1 || y1 === y2
        ? `M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`
        : (() => {
          const lane = y1 < y2 ? b.y - 10 : b.y + NH + 10; // above or below the target's row
          const xl = x2 - 18;
          return `M${x1},${y1} C${x1 + 30},${y1} ${x1 + 30},${lane} ${x1 + 60},${lane} L${xl - 20},${lane} C${xl},${lane} ${xl},${y2} ${x2},${y2}`;
        })();
      svg("path", { d, class: `sysv-edge${active ? " active" : ""}` }, root);
    }

    for (const n of tree.nodes) {
      const p = pos.get(n.id);
      const g = svg("g", { class: `sysv-node ${n.kind}${n.bad ? " bad" : ""}${n.off ? " off" : ""}` }, root);
      svg("rect", { x: p.x, y: p.y, width: NW, height: NH, rx: n.kind === "mux" ? 14 : 6 }, g);
      const freqText = n.freq === undefined ? "" : hz(n.freq);
      const room = Math.floor((NW - 20 - freqText.length * 6.8) / 6.4);
      const shown = n.title.length > room ? `${n.title.slice(0, Math.max(3, room - 1))}…` : n.title;
      text(g, p.x + 8, p.y + 14, shown, { class: "sysv-node-title" }).append(Object.assign(document.createElementNS(SVG, "title"), { textContent: n.title }));
      text(g, p.x + NW - 8, p.y + 14, freqText, { class: `sysv-node-freq${n.bad ? " bad" : ""}`, "text-anchor": "end" });
      // the control, as HTML inside the SVG
      if (n.control) {
        const fo = svg("foreignObject", { x: p.x + 6, y: p.y + 20, width: NW - 12, height: 24 }, g);
        const c = n.control;
        let input;
        if (c.type === "select") {
          input = document.createElement("select");
          for (const [value, label] of c.options) {
            const o = document.createElement("option");
            o.value = value;
            o.textContent = label;
            input.append(o);
          }
          if (![...input.options].some((o) => o.value === c.value)) {
            const o = document.createElement("option");
            o.value = c.value;
            o.textContent = c.value;
            input.append(o);
          }
          input.value = c.value;
          input.addEventListener("change", () => { c.set(input.value); if (c.local) redraw(); });
        } else if (c.type === "number") {
          input = document.createElement("input");
          input.type = "number";
          input.value = String(c.value);
          if (c.min !== undefined) input.min = String(c.min);
          if (c.max !== undefined) input.max = String(c.max);
          input.addEventListener("change", () => {
            const v = Number(input.value);
            if (!isFinite(v) || (c.min !== undefined && v < c.min) || (c.max !== undefined && v > c.max)) { input.classList.add("bad"); return; }
            c.set(v);
            if (c.local) redraw();
          });
        } else {
          input = el("span", "sysv-static", c.value);
          if (c.title) input.title = c.title;
        }
        input.className = `${input.className || ""} sysv-ctl`.trim();
        input.setAttribute("aria-label", c.label || n.title);
        if (c.label) input.title = c.label;
        if (c.disabled) { input.disabled = true; input.title = "not in the project and cannot be added here"; }
        fo.append(input);
      }
      const note = n.bad || n.note;
      if (note) text(g, p.x + 8, p.y + NH - 6, note.length > 32 ? `${note.slice(0, 31)}…` : note, { class: `sysv-node-note${n.bad ? " bad" : ""}` }).append(Object.assign(document.createElementNS(SVG, "title"), { textContent: note }));
      if (n.action) {
        const btn = svg("g", { class: "sysv-node-action", tabindex: 0, role: "button" }, root);
        svg("rect", { x: p.x, y: p.y + NH + 3, width: NW, height: 16, rx: 4 }, btn);
        text(btn, p.x + NW / 2, p.y + NH + 15, n.action.label, { "text-anchor": "middle" });
        btn.addEventListener("click", () => n.action.run());
        btn.addEventListener("keydown", (e) => { if (e.key === "Enter") n.action.run(); });
      }
    }
    const scroller = el("div", "sysv-clk-scroll");
    scroller.append(root);
    container.append(scroller);

    const list = el("ul", "sysv-notes");
    for (const note of tree.notes || []) list.append(el("li", "", note));
    container.append(list);
  }

  window.SystemViews = { memory, clock, hasClockTree, drawClockTree, parseNum, formatLike, memoryRegions, flashLayout };
})();
