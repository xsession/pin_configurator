// FPGA pins: which signal of a design is on which ball or lead of the package, with I/O standards, pulls, drive, slew and
// the clocks. The one place for it: a workspace here, and the Pins page of openhdl_designer (it shows fpga-pins.html).
//   const page = FpgaPins.mount(element, { base, onChange(document), status(text), files })
//   page.set(document); page.get()
// document: { name, top, device: {family, part, package}, signals: [{name, direction}], pins, clocks, other, modules }
(() => {
"use strict";
const C = typeof module === "object" ? require("./fpga-constraints.js") : window.FpgaConstraints;
const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const up = (text) => String(text ?? "").toUpperCase(), same = (a, b) => up(a) === up(b);
const FAMILIES = ["Cyclone IV E", "Cyclone V", "MAX 10", "Arria 10", "Artix-7", "Spartan-6", "Spartan-7", "Gowin"];
const STANDARDS = ["LVCMOS33", "LVCMOS25", "LVCMOS18", "LVCMOS15", "LVCMOS12", "LVTTL", "LVDS", "SB_LVCMOS", "3.3-V LVTTL", "3.3-V LVCMOS", "2.5 V", "1.8 V"];
const ROWS = "ABCDEFGHJKLMNPRTUVWY";
const blank = () => ({ name: "design", top: "", device: { family: "", part: "", package: "" }, signals: [], pins: [], clocks: [] });

// ── what needs no page ───────────────────────────────────────────────────
/** Pins of a package known only by its shape, e.g. "BGA 16x16" or "QFP 144". */
function shapePins(shape) {
  const bga = /(\d+)\s*x\s*(\d+)/i.exec(shape || ""), row = (i) => (i < 20 ? ROWS[i] : `A${ROWS[i - 20]}`);
  if (bga) return Array.from({ length: Math.min(40, bga[1]) }, (_, r) => Array.from({ length: Math.min(60, bga[2]) }, (_, c) => ({ name: `${row(r)}${c + 1}`, bank: "", function: "", kind: "" }))).flat();
  return Array.from({ length: Math.min(1000, Number(/(\d+)/.exec(shape || "")?.[1] || 0)) }, (_, i) => ({ name: String(i + 1), bank: "", function: "", kind: "" }));
}
const unpack = (text) => (text || "").split(" ").filter(Boolean).map((p) => { const [name, bank = "", fn = "", kind = ""] = p.split("|"); return { name, bank, function: fn, kind }; });
/** The supply that an I/O standard needs, in volts; 0 when it is not known. */
function volts(standard) {
  const s = up(standard), direct = /(\d\.\d+)[\s-]*V/.exec(s), cmos = /(?:LVCMOS|HSTL|SSTL|HSUL)_?(\d\d)(?!\d)/.exec(s);
  if (direct) return Number(direct[1]);
  if (cmos) return Number(`${cmos[1][0]}.${cmos[1][1]}`) || 0;
  const long = /(?:SSTL|HSTL|HSUL)_?(\d)(\d{2})/.exec(s);
  return long ? Number(`${long[1]}.${long[2]}`) : /^LVTTL/.test(s) ? 3.3 : 0;
}
/** What is wrong: [{level, text, port}]. */
function check(doc, pins) {
  const out = [], byName = new Map(pins.map((p) => [up(p.name), p])), at = new Map(), banks = new Map(), known = new Set(doc.signals.map((s) => s.name));
  for (const a of doc.pins) {
    if (doc.signals.length && !known.has(a.port)) out.push({ level: "warning", port: a.port, text: `${a.port} is no signal of ${doc.top || "the design"}` });
    if (!a.location) continue;
    const pin = byName.get(up(a.location)), other = at.get(up(a.location));
    if (other) out.push({ level: "error", port: a.port, text: `${other} and ${a.port} are both on ${a.location}` });
    at.set(up(a.location), a.port);
    if (!pin && pins.length) out.push({ level: "error", port: a.port, text: `${a.location} (${a.port}) is no user pin of this package` });
    const v = volts(a.ioStandard);
    if (pin?.bank && v) { const b = banks.get(pin.bank); if (b && b.v !== v) out.push({ level: "error", port: a.port, text: `Bank ${pin.bank}: ${b.port} needs ${b.v} V and ${a.port} needs ${v} V, a bank has one supply` }); else if (!b) banks.set(pin.bank, { v, port: a.port }); }
  }
  for (const k of doc.clocks) {
    const pin = byName.get(up(doc.pins.find((p) => p.port === k.port)?.location));
    if (!(k.periodNs > 0)) out.push({ level: "error", port: k.port, text: `Clock ${k.name} has no period` });
    if (!k.port) out.push({ level: "warning", text: `Clock ${k.name} is on no signal` });
    else if (pin && !pin.kind && pins.some((p) => p.kind === "clock")) out.push({ level: "warning", port: k.port, text: `${k.port} is a clock, and ${pin.name} is no clock pin` });
  }
  return out;
}
/** "led[7:0] output" → one entry a bit. */
function bits(name, direction, msb, lsb) {
  if (msb === undefined) return [{ name, direction }];
  const a = Number(msb), b = Number(lsb), from = Math.min(a, b), n = Math.min(1024, Math.abs(a - b) + 1);
  return Array.from({ length: n }, (_, i) => ({ name: `${name}[${from + i}]`, direction }));
}
/** Signals typed one a line: name, name[7:0], with "output", "inout" or "input" behind it. */
function typedSignals(text) {
  return text.split(/[\n,;]+/).flatMap((line) => { const m = /^\s*([A-Za-z_]\w*)\s*(?:\[\s*(\d+)\s*(?::\s*(\d+)\s*)?\])?\s*(input|output|inout|in|out)?\s*$/i.exec(line); return m ? (m[2] !== undefined && m[3] === undefined ? [{ name: `${m[1]}[${m[2]}]`, direction: way(m[4]) }] : bits(m[1], way(m[4]), m[2], m[3])) : []; });
}
const way = (d) => ({ in: "input", out: "output" }[String(d || "").toLowerCase()] || String(d || "input").toLowerCase());
/** The ports of the last module of a Verilog file, or of the last entity of a VHDL file. */
function sourceSignals(text) {
  const vhdl = /\bentity\s+\w+\s+is\b/i.test(text), clean = vhdl ? text.replace(/--.*$/gm, "") : text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  const size = (range) => { const m = vhdl ? /\(\s*(\d+)\s+(?:down)?to\s+(\d+)\s*\)/i.exec(range || "") : /\[\s*(\d+)\s*:\s*(\d+)\s*\]/.exec(range || ""); return m ? [m[1], m[2]] : []; };
  if (vhdl) {
    const last = [...clean.matchAll(/\bentity\s+(\w+)\s+is\b([\s\S]*?)\bend\b/gi)].pop(), ports = /\bport\s*\(([\s\S]*)\)\s*;/i.exec(last?.[2] || "");
    return { top: last?.[1] || "", signals: (ports?.[1] || "").split(";").flatMap((d) => { const m = /^\s*(?:signal\s+)?([\w\s,]+?)\s*:\s*(in|out|inout|buffer)\s+([\s\S]+)$/i.exec(d); return m ? m[1].split(",").flatMap((n) => bits(n.trim(), way(m[2] === "buffer" ? "out" : m[2]), ...size(m[3]))) : []; }) };
  }
  const last = [...clean.matchAll(/\bmodule\s+(\w+)([\s\S]*?)\bendmodule\b/g)].pop(), signals = []; let direction = "", range = "";
  if (!last) return { top: "", signals };
  const head = /^\s*(?:import[^;]*;\s*)*(?:#\s*\((?:[^()]|\([^()]*\))*\)\s*)?\(([\s\S]*?)\)\s*;/.exec(last[2]);
  const read = (item) => { const m = /^\s*(?:(input|output|inout)\b)?\s*((?:(?:wire|reg|logic|signed|var|tri)\b\s*)*)(\[[^\]]*\])?\s*(\w+)/.exec(item); if (!m || (!m[1] && !direction)) return; if (m[1]) { direction = m[1]; range = m[3] || ""; } else if (m[3]) range = m[3]; signals.push(...bits(m[4], direction, ...size(range))); };
  if (/\b(input|output|inout)\b/.test(head?.[1] || "")) head[1].split(",").forEach(read);
  else for (const m of last[2].matchAll(/^\s*(input|output|inout)\b([^;]*);/gm)) { direction = ""; `${m[1]} ${m[2]}`.split(",").forEach(read); }
  return { top: last[1], signals };
}
/** A project file of openhdl_designer as a document. */
function fromProject(project) {
  const top = (project.modules || []).find((m) => m.id === project.top || m.name === project.top) || project.modules?.[0], c = project.constraints || {};
  const ports = [...(top?.ports || []), ...(project.debug?.probe?.enabled ? [{ name: "dbg_rx", direction: "input" }, { name: "dbg_tx", direction: "output" }] : [])];
  return { ...blank(), name: project.name || "design", top: top?.name || "", device: { family: "", part: "", package: "", ...c.device }, pins: c.pins || [], clocks: c.clocks || [], ...(c.other ? { other: c.other } : {}),
    modules: (project.modules || []).map(({ name, language, external }) => ({ name, language, external })), signals: ports.flatMap((p) => (/^\d+$/.test(p.width || "") && Number(p.width) > 1 ? bits(p.name, p.direction, Number(p.width) - 1, 0) : [{ name: p.name, direction: p.direction }])) };
}
const constraintsOf = (doc) => ({ device: doc.device, pins: doc.pins, clocks: doc.clocks, ...(doc.other?.length ? { other: doc.other } : {}) });
const text = (doc, format) => C.generateConstraints({ name: doc.name || "design", top: doc.top, modules: doc.modules || (doc.top ? [{ name: doc.top, language: "systemverilog", external: true }] : []), constraints: constraintsOf(doc) }, format);
/** The format of the family's own tool. */
const formatFor = (family) => (/ice40/i.test(family) ? "pcf" : /-nx|avant|crosslink|certus/i.test(family) ? "pdc" : /ecp5|machxo|lattice/i.test(family) ? "lpf" : /artix|kintex|virtex|zynq|spartan-?7|xc7/i.test(family) ? "xdc" : /spartan|xc[36]/i.test(family) ? "ucf" : /gowin|gw\d/i.test(family) ? "cst" : "qsf");
/** A constraint file read into a document: what it says goes over what is there. */
function merge(doc, source, format) {
  const read = C.parsePinFile(source, format), taken = new Set(read.pins.map((p) => p.port)), signals = [...doc.signals], have = new Set(signals.map((s) => s.name));
  if (!doc.signals.length) for (const p of read.pins) if (!have.has(p.port)) { have.add(p.port); signals.push({ name: p.port, direction: "" }); }
  return { ...doc, signals, pins: [...doc.pins.filter((p) => !taken.has(p.port)), ...read.pins], clocks: read.clocks.length ? read.clocks : doc.clocks, device: read.device ? { ...doc.device, ...Object.fromEntries(Object.entries(read.device).filter(([, v]) => v)) } : doc.device,
    ...(read.other ? { other: [...(doc.other || []).filter((o) => o.format !== format), ...read.other] } : {}) };
}

// ── the page ─────────────────────────────────────────────────────────────
function mount(root, { base = "", onChange = () => {}, status = () => {}, embedded = false } = {}) {
  let doc = blank(), pins = [], families = [], note = "", row = "", undo = [], redo = [], format = "", loaded = "", filter = "", drag = null;
  root.classList.add("fp"); root.tabIndex = -1;
  root.innerHTML = `
    <div class="fp-bar">
      <label>Family <input data-dev="family" list="fp-families" placeholder="iCE40, ECP5, Artix-7…"></label><datalist id="fp-families"></datalist>
      <label>Device <input data-dev="part" list="fp-parts" placeholder="part"></label><datalist id="fp-parts"></datalist>
      <label>Package <input data-dev="package" list="fp-packages" placeholder="package"></label><datalist id="fp-packages"></datalist>
      <span class="fp-note" data-out="note"></span><span class="fp-grow"></span>
      <button type="button" class="btn" data-do="undo" title="Undo (Ctrl+Z)" aria-label="Undo">↶</button><button type="button" class="btn" data-do="redo" title="Redo (Ctrl+Y)" aria-label="Redo">↷</button>
      <button type="button" class="btn" data-do="import" title="Read a constraint file: QSF, SDC, XDC, PCF, LPF, UCF, CST or PDC">Import…</button>
      <select data-do="format" aria-label="File format">${Object.entries(C.constraintFormats).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select>
      <button type="button" class="btn" data-do="export">Export</button>
    </div>
    <div class="fp-body">
      <section class="fp-package" aria-label="Package"><div class="fp-head"><b>Top view</b> <span data-out="used"></span><span class="fp-legend"><i class="free"></i>free <i class="used"></i>used <i class="clock"></i>clock pin</span></div><div class="fp-chip" data-out="chip"></div><p class="fp-hint" data-out="hint"></p></section>
      <div class="fp-split" role="separator" aria-orientation="vertical" tabindex="0" title="Drag to resize"></div>
      <section class="fp-table" aria-label="Signals"><div class="fp-head"><b data-out="title"></b> <span data-out="left"></span><span class="fp-grow"></span><input data-do="filter" placeholder="Find a signal" aria-label="Find a signal">${embedded ? "" : '<button type="button" class="btn" data-do="signals">Signals…</button>'}</div>
        <div data-out="problems"></div><div class="fp-scroll" data-out="rows"></div></section>
    </div>
    <datalist id="fp-free"></datalist><datalist id="fp-standards">${STANDARDS.map((s) => `<option value="${s}">`).join("")}</datalist>
    <dialog class="fp-dialog" data-out="signals"><form method="dialog"><h3>Signals of the design</h3>
      <p>One a line: <code>clk</code>, <code>led[7:0] output</code>, <code>sda inout</code>. Or take them out of a Verilog or VHDL file.</p>
      <textarea rows="14" spellcheck="false" aria-label="Signals"></textarea>
      <div class="fp-buttons"><button type="button" class="btn" data-do="source">From a source file…</button><span class="fp-grow"></span><button class="btn" value="cancel">Cancel</button><button class="btn btn-accent" value="ok">Take over</button></div></form></dialog>`;
  const out = (name) => root.querySelector(`[data-out="${name}"]`), say = (t) => status(t);
  const entry = (port) => doc.pins.find((p) => p.port === port), owner = (pin) => doc.pins.find((p) => same(p.location, pin))?.port;
  const family = () => families.find((f) => same(f.family, doc.device.family)), partOf = () => Object.keys(family()?.parts || {}).find((p) => same(p, doc.device.part));

  function change(next, told) { undo.push(doc); if (undo.length > 200) undo.shift(); redo = []; doc = { ...doc, ...next }; after(); if (told) say(told); }
  function after() { render(); void device(); onChange(get()); }
  function get() { return structuredClone(doc); }
  function set(next, { keepUndo = false } = {}) { if (keepUndo) undo.push(doc); else undo = []; redo = []; doc = { ...blank(), ...structuredClone(next || {}) }; doc.device = { family: "", part: "", package: "", ...doc.device }; row = doc.signals.some((s) => s.name === row) ? row : ""; format = formatFor(doc.device.family); render(); void device(); }
  function assign(port, patch, told) {
    const next = { ...(entry(port) || { port }), ...patch };
    for (const k of Object.keys(next)) if (next[k] === undefined || next[k] === "") delete next[k];
    const at = doc.pins.findIndex((p) => p.port === port), list = [...doc.pins];
    if (Object.keys(next).length < 2) { if (at >= 0) list.splice(at, 1); } else if (at >= 0) list[at] = next; else list.push(next);
    change({ pins: list }, told);
  }
  async function device() {
    const f = family(), part = partOf(), pack = f && part && f.parts[part].find((p) => same(p, doc.device.package)), key = pack ? `${f.file}|${part}|${pack}` : `shape|${doc.device.package}`;
    if (key === loaded) return;
    loaded = key;
    if (pack) {
      try { const data = await table(f.file); if (loaded !== key) return; pins = unpack(data.parts[part][pack]); note = `${pins.length} user pins (${f.source})`; } catch { pins = []; note = "The pin table could not be read"; loaded = ""; }
    } else { pins = /bga|qfp|\dx\d|^\s*\d+\s*$/i.test(doc.device.package) && !f ? shapePins(doc.device.package) : []; note = pins.length ? `${pins.length} pins drawn from the shape; functions and banks are not known` : f && doc.device.package ? `${doc.device.package} is not in the table of ${f.family}` : "Choose a device from the lists, or type a shape: BGA 16x16, QFP 144"; }
    render();
  }
  const tables = new Map(), table = (file) => { if (!tables.has(file)) tables.set(file, fetch(`${base}fpga-parts/${file}`).then((r) => { if (!r.ok) throw new Error(file); return r.json(); }).catch((e) => { tables.delete(file); throw e; })); return tables.get(file); };

  function render() {
    const problems = check(doc, pins), bad = new Map(problems.map((p) => [p.port, p])), placed = doc.signals.filter((s) => entry(s.name)?.location).length, focus = document.activeElement, keep = root.contains(focus) && focus.dataset.cell ? [focus.dataset.cell, focus.closest("tr")?.dataset.row, focus.closest("tr")?.dataset.clock] : null, scroll = out("rows").scrollTop;
    for (const input of root.querySelectorAll("[data-dev]")) if (input !== focus) input.value = doc.device[input.dataset.dev] || "";
    const f = family(), part = partOf(), options = (list) => list.map((v) => `<option value="${esc(v)}">`).join("");
    root.querySelector("#fp-families").innerHTML = options([...new Set([...families.map((x) => x.family), ...FAMILIES])]);
    root.querySelector("#fp-parts").innerHTML = options(Object.keys(f?.parts || {}));
    root.querySelector("#fp-packages").innerHTML = options(part ? f.parts[part] : f ? [] : ["BGA 16x16", "BGA 22x22", "QFP 100", "QFP 144"]);
    root.querySelector("#fp-free").innerHTML = pins.filter((p) => !owner(p.name)).slice(0, 500).map((p) => `<option value="${esc(p.name)}">${esc([p.function, p.bank && `bank ${p.bank}`].filter(Boolean).join(", "))}</option>`).join("");
    out("note").textContent = note; root.querySelector('[data-do="format"]').value = format || "qsf";
    root.querySelector('[data-do="undo"]').disabled = !undo.length; root.querySelector('[data-do="redo"]').disabled = !redo.length;
    out("used").textContent = pins.length ? `${pins.filter((p) => owner(p.name)).length} of ${pins.length} pins used` : "";
    out("title").textContent = doc.top ? `Signals of ${doc.top}` : "Signals";
    out("left").textContent = !doc.signals.length ? "" : placed === doc.signals.length ? "all placed" : `${doc.signals.length - placed} of ${doc.signals.length} not placed`;
    out("hint").textContent = !pins.length ? "" : row ? `Click a free pin to place ${row}${entry(row)?.location ? ` (now on ${entry(row).location})` : ""}. Drag a used pin to move it, onto another used one to swap.` : "Choose a signal, then click a pin. Drag a used pin to move it.";
    out("problems").innerHTML = problems.length ? `<details class="fp-problems"${problems.some((p) => p.level === "error") ? " open" : ""}><summary>${problems.length} to look at</summary>${problems.slice(0, 60).map((p) => `<button type="button" class="${p.level}" data-go="${esc(p.port || "")}">${esc(p.text)}</button>`).join("")}</details>` : "";
    chip(bad); rows(bad);
    out("rows").scrollTop = scroll;
    if (keep) { const line = [...root.querySelectorAll("tr[data-row], tr[data-clock]")].find((t) => (keep[1] !== undefined ? t.dataset.row === keep[1] : t.dataset.clock === keep[2])); line?.querySelector(`[data-cell="${keep[0]}"]`)?.focus({ preventScroll: true }); }
  }
  function chip(bad) {
    if (!pins.length) { out("chip").innerHTML = `<p class="fp-empty">${esc(note)}</p>`; return; }
    const at = row && entry(row)?.location, cell = (p, x, y, w, h, round) => {
      const signal = owner(p.name), tip = [p.name, p.function, p.bank && `bank ${p.bank}`, signal && `→ ${signal}`].filter(Boolean).join("  ");
      return `<g class="fp-pin${signal ? " used" : ""}${p.kind ? ` ${p.kind}` : ""}${bad.has(signal) && signal ? " bad" : ""}${same(at, p.name) && at ? " chosen" : ""}" data-pin="${esc(p.name)}"><title>${esc(tip)}</title>${round ? `<circle cx="${x}" cy="${y}" r="${w / 2}"/>` : `<rect x="${x - w / 2}" y="${y - h / 2}" width="${w}" height="${h}" rx="1.5"/>`}${w >= 15 || h >= 15 ? `<text x="${x}" y="${y + 3}" text-anchor="middle"${h > w ? ` transform="rotate(-90 ${x} ${y})"` : ""}>${esc(signal ? signal.replace(/\[(\d+)\]$/, "$1").slice(0, 4) : round ? "" : p.name.replace(/^P/i, ""))}</text>` : ""}</g>`;
    };
    if (pins.every((p) => /^P?\d+$/i.test(p.name))) {
      // leads around a square, pin 1 top left, against the clock
      const no = (p) => Number(p.name.replace(/^P/i, "")), most = Math.max(...pins.map(no)), count = [...[8, 14, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 64, 68, 72, 80, 84, 88, 100, 112, 120, 128, 132, 144, 160, 176, 208, 216, 240, 256, 304]].find((n) => n >= most && n % 4 === 0) || Math.ceil(most / 4) * 4, side = count / 4, step = 17, size = (side + 1) * step, m = 46, all = 2 * m + size;
      out("chip").innerHTML = `<svg viewBox="0 0 ${all} ${all}" style="max-width:${Math.max(420, all)}px" role="img" aria-label="Package, top view"><rect class="fp-case" x="${m}" y="${m}" width="${size}" height="${size}" rx="4"/><circle class="fp-one" cx="${m + 12}" cy="${m + 12}" r="4"/>`
        + pins.map((p) => { const n = no(p) - 1, s = Math.floor(n / side), k = m + step * (n % side + 1), l = 30; return s === 0 ? cell(p, m - l / 2 - 3, k, l, 13) : s === 1 ? cell(p, k, m + size + l / 2 + 3, 13, l) : s === 2 ? cell(p, m + size + l / 2 + 3, all - k, l, 13) : cell(p, all - k, m - l / 2 - 3, 13, l); }).join("") + "</svg>";
      return;
    }
    const letters = [...new Set(pins.map((p) => p.name.replace(/\d+$/, "")))].sort((a, b) => a.length - b.length || (a < b ? -1 : 1)), columns = Math.max(...pins.map((p) => Number(/\d+$/.exec(p.name)?.[0] || 1))), step = 26;
    out("chip").innerHTML = `<svg viewBox="0 0 ${(columns + 1.5) * step} ${(letters.length + 1.5) * step}" style="max-width:${(columns + 1.5) * step}px" role="img" aria-label="Package, top view"><rect class="fp-case" x="${step * .9}" y="${step * .9}" width="${columns * step + step * .2}" height="${letters.length * step + step * .2}" rx="4"/>`
      + Array.from({ length: columns }, (_, c) => `<text class="fp-axis" x="${(c + 1.5) * step}" y="${step * .6}" text-anchor="middle">${c + 1}</text>`).join("") + letters.map((l, i) => `<text class="fp-axis" x="${step * .45}" y="${(i + 1.5) * step + 3}" text-anchor="middle">${esc(l)}</text>`).join("")
      + pins.map((p) => cell(p, (Number(/\d+$/.exec(p.name)?.[0] || 1) + .5) * step, (letters.indexOf(p.name.replace(/\d+$/, "")) + 1.5) * step, step * .74, step * .74, true)).join("") + "</svg>";
  }
  const pick = (cell, value, list, label) => `<select data-cell="${cell}" aria-label="${label}"><option value=""></option>${list.map((v) => `<option${v === value ? " selected" : ""}>${v}</option>`).join("")}</select>`;
  function rows(bad) {
    const byName = new Map(pins.map((p) => [up(p.name), p])), extra = doc.pins.filter((p) => !doc.signals.some((s) => s.name === p.port)).map((p) => ({ name: p.port, direction: "" })), wanted = up(filter);
    const list = [...doc.signals, ...extra].filter((s) => up(s.name).includes(wanted));
    out("rows").innerHTML = (list.length ? `<table><thead><tr><th>Signal</th><th></th><th>Pin</th><th>Function</th><th>I/O standard</th><th>Pull</th><th>mA</th><th>Slew</th><th></th></tr></thead><tbody>${list.map((s) => {
      const a = entry(s.name) || {}, p = byName.get(up(a.location)), wrong = bad.get(s.name), it = esc(s.name);
      return `<tr data-row="${it}" class="${row === s.name ? "chosen" : ""}${wrong ? ` ${wrong.level}` : ""}"${wrong ? ` title="${esc(wrong.text)}"` : ""}><td class="mono">${it}</td><td class="dim">${esc({ input: "in", output: "out" }[s.direction] || s.direction)}</td><td><input data-cell="location" class="mono" list="fp-free" value="${esc(a.location)}" aria-label="Pin of ${it}" spellcheck="false"></td><td class="dim fn" title="${esc(p?.function || "")}">${esc([p?.bank && `B${p.bank}`, p?.function].filter(Boolean).join(" "))}</td>`
        + `<td><input data-cell="ioStandard" list="fp-standards" value="${esc(a.ioStandard)}" placeholder="default" aria-label="I/O standard of ${it}"></td><td>${pick("pull", a.pull, ["none", "up", "down", "keeper"], `Pull of ${it}`)}</td><td><input data-cell="drive" value="${esc(a.drive)}" inputmode="numeric" aria-label="Drive of ${it}"></td><td>${pick("slew", a.slew, ["slow", "fast"], `Slew of ${it}`)}</td><td>${entry(s.name) ? `<button type="button" data-cell="clear" title="Take ${it} off" aria-label="Take ${it} off">×</button>` : ""}</td></tr>`;
    }).join("")}</tbody></table>` : `<p class="fp-empty">${filter ? "No signal has this in its name." : embedded ? "The top module has no ports." : "No signals yet. Import a constraint file, open a project, or type them in under Signals…"}</p>`)
      + `<div class="fp-head"><b>Clocks</b><span class="fp-grow"></span><button type="button" class="btn" data-do="clock">Add a clock</button></div>`
      + (doc.clocks.length ? `<table><thead><tr><th>Name</th><th>Signal</th><th>Period, ns</th><th>MHz</th><th>High, %</th><th></th></tr></thead><tbody>${doc.clocks.map((k, i) => `<tr data-clock="${i}"><td><input data-cell="name" class="mono" value="${esc(k.name)}" aria-label="Clock name"></td><td><select data-cell="port" aria-label="Clock signal"><option value=""></option>${[...new Set([...doc.signals.filter((s) => s.direction !== "output").map((s) => s.name), k.port].filter(Boolean))].map((n) => `<option${n === k.port ? " selected" : ""}>${esc(n)}</option>`).join("")}</select></td><td><input data-cell="periodNs" value="${k.periodNs || ""}" inputmode="decimal" aria-label="Period in ns"></td><td><input data-cell="mhz" value="${k.periodNs > 0 ? Number((1000 / k.periodNs).toFixed(4)) : ""}" inputmode="decimal" aria-label="Frequency in MHz"></td><td><input data-cell="dutyPercent" value="${k.dutyPercent ?? 50}" inputmode="decimal" aria-label="High time in percent"></td><td><button type="button" data-cell="drop" aria-label="Remove clock ${esc(k.name)}">×</button></td></tr>`).join("")}</tbody></table>` : "");
  }
  /** Puts a signal on a pin; when the pin is used, the two change places. */
  function put(port, pin) {
    const from = entry(port)?.location, other = owner(pin);
    if (other === port) return;
    if (!other) return assign(port, { location: pin }, `${port} is on ${pin}.`);
    const pins_ = doc.pins.filter((p) => p.port !== port && p.port !== other), { location: _, ...rest } = entry(other);
    if (from || Object.keys(rest).length > 1) pins_.push(from ? { ...rest, location: from } : rest);
    change({ pins: [...pins_, { ...(entry(port) || { port }), location: pin }] }, from ? `${port} and ${other} have changed places.` : `${port} is on ${pin}; ${other} has no pin now.`);
  }
  function choose(name) { row = name; render(); root.querySelector("tr.chosen")?.scrollIntoView({ block: "nearest" }); }
  function click(pin) {
    const used = owner(pin);
    if (used) return choose(used === row ? "" : used);
    if (!row) return say(`${pin} is free. Choose a signal first.`);
    const now = row, i = doc.signals.findIndex((s) => s.name === now), fresh = !entry(now)?.location;
    put(now, pin);
    if (fresh) choose(doc.signals.slice(i + 1).find((s) => !entry(s.name)?.location)?.name || now);          // the next one that has no pin
  }
  const download = (name, content) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([content], { type: "text/plain" })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
  const choice = (accept) => new Promise((done) => { const input = document.createElement("input"); input.type = "file"; input.accept = accept; input.onchange = async () => done(input.files[0] ? { name: input.files[0].name, text: await input.files[0].text() } : null); input.click(); });
  function importText(name, content) {
    const kind = /\.(\w+)$/.exec(name)?.[1].toLowerCase(), known = C.constraintFormats[kind] ? kind : undefined, next = merge(doc, content, known), n = next.pins.filter((p) => p.location).length;
    if (!next.pins.length && !next.clocks.length) return say(`${name}: no pins or clocks were found.`);
    if (known) format = known;
    change(next, `${name}: ${n} pins and ${next.clocks.length} clocks.`);
  }
  const act = {
    undo() { if (undo.length) { redo.push(doc); doc = undo.pop(); after(); } }, redo() { if (redo.length) { undo.push(doc); doc = redo.pop(); after(); } },
    async import() { const f = await choice(".qsf,.xdc,.pcf,.lpf,.ucf,.sdc,.cst,.pdc"); if (f) importText(f.name, f.text); },
    export() { download(`${(doc.name || "design").replace(/[^\w.-]+/g, "_")}.${format || "qsf"}`, text(doc, format || "qsf")); },
    clock() { change({ clocks: [...doc.clocks, { name: `clk${doc.clocks.length}`, port: doc.signals.find((s) => /clk|clock/i.test(s.name) && s.direction !== "output" && !doc.clocks.some((k) => k.port === s.name))?.name || "", periodNs: 20 }] }); },
    signals() {
      const dialog = out("signals"), area = dialog.querySelector("textarea"); area.value = doc.signals.map((s) => [s.name, s.direction].filter(Boolean).join(" ")).join("\n"); dialog.returnValue = ""; dialog.showModal(); area.focus();
      dialog.onclose = () => { if (dialog.returnValue === "ok") { const signals = [...new Map(typedSignals(area.value).map((s) => [s.name, s])).values()]; change({ signals, ...(dialog.dataset.top ? { top: dialog.dataset.top } : {}) }, `${signals.length} signals.`); } delete dialog.dataset.top; };
    },
    async source() { const f = await choice(".v,.sv,.vhd,.vhdl"); if (!f) return; const got = sourceSignals(f.text), dialog = out("signals"); if (!got.signals.length) return say(`${f.name}: no ports with plain widths were found.`); dialog.dataset.top = got.top; dialog.querySelector("textarea").value = got.signals.map((s) => `${s.name} ${s.direction}`).join("\n"); },
  };
  root.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-do]"), go = event.target.closest("[data-go]"), cell = event.target.closest("button[data-cell]"), line = event.target.closest("tr[data-row]");
    if (button) void act[button.dataset.do]?.();
    else if (go) { filter = ""; root.querySelector('[data-do="filter"]').value = ""; choose(go.dataset.go); }
    else if (cell?.dataset.cell === "clear") change({ pins: doc.pins.filter((p) => p.port !== cell.closest("tr").dataset.row) });
    else if (cell) change({ clocks: doc.clocks.filter((_, i) => i !== Number(cell.closest("tr").dataset.clock)) });
    else if (line && line.dataset.row !== row) { row = line.dataset.row; for (const t of root.querySelectorAll("tr[data-row]")) t.classList.toggle("chosen", t === line); chip(new Map(check(doc, pins).map((p) => [p.port, p]))); out("hint").textContent = pins.length ? `Click a free pin to place ${row}.` : ""; }
  });
  root.addEventListener("change", (event) => {
    const t = event.target, value = t.value.trim();
    if (t.dataset.dev) return change({ device: { ...doc.device, [t.dataset.dev]: value } }), void (format = formatFor(doc.device.family), root.querySelector('[data-do="format"]').value = format);
    if (t.dataset.do === "format") { format = value; return; }
    const line = t.closest("tr"), cell = t.dataset.cell;
    if (!line || !cell) return;
    if (line.dataset.row !== undefined) {
      if (cell === "drive" && value && !/^\d+$/.test(value)) { say("The drive is a number of mA."); t.value = entry(line.dataset.row)?.drive || ""; return; }
      return assign(line.dataset.row, { [cell]: cell === "location" ? up(value).replace(/^PIN_/, "") : value });
    }
    const number = Number(value.replace(",", ".")), patch = cell === "mhz" ? { periodNs: number > 0 ? Number((1000 / number).toFixed(6)) : 0 } : cell === "periodNs" ? { periodNs: number > 0 ? number : 0 } : cell === "dutyPercent" ? { dutyPercent: number > 0 && number < 100 ? number : 50 } : { [cell]: value };
    change({ clocks: doc.clocks.map((k, i) => (i === Number(line.dataset.clock) ? { ...k, ...patch } : k)) });
  });
  root.addEventListener("input", (event) => { if (event.target.dataset.do === "filter") { filter = event.target.value.trim(); rows(new Map(check(doc, pins).map((p) => [p.port, p]))); } });
  root.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.target.closest("textarea, dialog")) return;
    const key = event.key.toLowerCase(), what = key === "z" && !event.shiftKey ? "undo" : key === "y" || key === "z" ? "redo" : "";
    if (what && !(event.target.matches("input") && event.target.value !== event.target.defaultValue)) { event.preventDefault(); event.stopPropagation(); act[what](); }
  });
  // a pin dragged onto another; a click is a drag that went nowhere
  const under = (event) => document.elementFromPoint(event.clientX, event.clientY)?.closest?.(".fp-pin")?.dataset.pin;
  out("chip").addEventListener("pointerdown", (event) => { const pin = event.target.closest(".fp-pin")?.dataset.pin; if (pin && !event.button) { drag = { pin, x: event.clientX, y: event.clientY, far: false }; event.preventDefault(); } });
  const move = (event) => { if (!drag) return; drag.far ||= Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 6; if (!drag.far || !owner(drag.pin)) return; const over = under(event); for (const g of root.querySelectorAll(".fp-pin")) g.classList.toggle("over", g.dataset.pin === over && over !== drag.pin); };
  const drop = (event) => { if (!drag) return; const { pin, far } = drag, over = under(event); drag = null; root.querySelectorAll(".over").forEach((g) => g.classList.remove("over")); if (!far) click(pin); else if (over && over !== pin && owner(pin)) put(owner(pin), over); };
  document.addEventListener("pointermove", move); document.addEventListener("pointerup", drop); document.addEventListener("pointercancel", () => { drag = null; });
  // the bar between the two halves
  const split = root.querySelector(".fp-split"), body = root.querySelector(".fp-body"), size = (part) => { body.style.setProperty("--fp-left", `${Math.min(75, Math.max(20, part))}%`); };
  split.addEventListener("pointerdown", (event) => { split.setPointerCapture(event.pointerId); split.onpointermove = (e) => { const r = body.getBoundingClientRect(); size((e.clientX - r.left) / r.width * 100); }; });
  split.addEventListener("pointerup", () => { split.onpointermove = null; });
  split.addEventListener("keydown", (event) => { const step = { ArrowLeft: -3, ArrowRight: 3 }[event.key]; if (step) size((parseFloat(body.style.getPropertyValue("--fp-left")) || 45) + step); });
  fetch(`${base}fpga-parts/index.json`).then((r) => r.json()).then((list) => { families = list; loaded = ""; void device().then(render); }).catch(() => say("The device tables could not be read."));
  set(doc);
  return { set, get, importText, choose, get pins() { return pins; }, get problems() { return check(doc, pins); }, text: (f = format) => text(doc, f) };
}
const FpgaPins = { mount, blank, check, volts, shapePins, unpack, typedSignals, sourceSignals, fromProject, constraintsOf, merge, text, formatFor };
if (typeof module === "object") module.exports = FpgaPins; else window.FpgaPins = FpgaPins;
})();
