// KiCad schematics (.kicad_sch, KiCad 6 and later): read what is connected to the microcontroller, and write changed
// connections, added and removed parts back into the same files. The files are edited in place: what is not concerned
// stays as it is, to the byte. Every result is read again and compared before it is handed out (see write).
//   read({path: text}, rootPath)          the design: parts with their pins and nets, over all sheets
//   chips(design)                         what may be the microcontroller, the likeliest first
//   links(design, ref)                    at which of its pins each pin of the other parts is
//   write(files, rootPath, wish)          new texts of the files that change
// It has no page and no server in it: web/kicad-link.js is the page's side.
(function (scope) {
  "use strict";
  const GRID = 1.27, near = (n) => Math.round(n * 1000) / 1000, at = (x, y) => `${Math.round(x * 1000)},${Math.round(y * 1000)}`;
  const quote = (s) => `"${String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n")}"`;
  const plain = (name) => String(name ?? "").replace(/~\{([^}]*)\}/g, "$1").replace(/^~$/, "").trim();
  const SUPPLY = /^([+-]?\d+(v\d*|\.\d+v?)|[+-]?(v(cc|dd|ss|ee|bat|bus|in|sys|ref|pp|aa)|(a|d|p|s)?gnd|(a|d)?vdd|(a|d)?vss|batt?))\w*$/i;
  const uuid = () => (scope.crypto?.randomUUID ? scope.crypto.randomUUID() : "xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx".replace(/x/g, () => Math.floor(Math.random() * 16).toString(16)));

  // ── S-expressions, with the place of each in the text ────────────────────
  function parse(text) {
    const stack = [], n = text.length; let i = 0, root = null;
    while (i < n) {
      const c = text[i];
      if (c === " " || c === "\n" || c === "\r" || c === "\t") i++;
      else if (c === "(") { const node = { a: i++, b: 0, v: [] }; if (stack.length) stack[stack.length - 1].v.push(node); stack.push(node); }
      else if (c === ")") { const node = stack.pop(); if (!node) throw new Error("not a KiCad file: a bracket too many"); node.b = ++i; if (!stack.length) { root = node; break; } }
      else {
        const a = i; let s = "";
        if (c === '"') {
          i++;
          while (i < n && text[i] !== '"') { if (text[i] === "\\") { i++; s += text[i] === "n" ? "\n" : text[i]; } else s += text[i]; i++; }
          i++;
        } else { while (i < n && !/[\s()]/.test(text[i])) i++; s = text.slice(a, i); }
        if (!stack.length) throw new Error("not a KiCad schematic");
        stack[stack.length - 1].v.push({ a, b: i, s });
      }
    }
    if (!root) throw new Error("not a whole KiCad file: a bracket is missing");
    return root;
  }
  const head = (node) => node.v?.[0]?.s;
  const all = (node, name) => node.v.filter((x) => x.v && head(x) === name);
  const one = (node, name) => node.v.find((x) => x.v && head(x) === name);
  const word = (node, name, n = 1) => one(node, name)?.v[n]?.s;
  const nums = (node, name) => (one(node, name)?.v.slice(1) || []).map((x) => Number(x.s));
  const property = (node, ...names) => all(node, "property").find((p) => names.includes(p.v[1]?.s))?.v[2]?.s;

  // ── one file ─────────────────────────────────────────────────────────────
  const LABELS = { label: "local", hierarchical_label: "hier", global_label: "global" };
  function sheet(text) {
    const root = parse(text);
    if (head(root) !== "kicad_sch") throw new Error("this is no KiCad schematic");
    const version = Number(word(root, "version") || 0), library = new Map(), out = { root, version, uuid: word(root, "uuid") || "", wires: [], junctions: [], labels: [], symbols: [], sheets: [], crosses: [], buses: all(root, "bus").length, library, paper: one(root, "paper")?.v.slice(1).map((x) => x.s) || ["A4"] };
    for (const s of all(one(root, "lib_symbols") || { v: [] }, "symbol")) {
      const pins = [];
      for (const part of all(s, "symbol")) {
        const [, unit, style] = /_(\d+)_(\d+)$/.exec(part.v[1].s) || [0, "0", "0"];
        for (const p of all(part, "pin")) {
          const [x = 0, y = 0, turn = 0] = nums(p, "at");
          pins.push({ unit: Number(unit), style: Number(style), type: p.v[1]?.s, x, y, turn, number: word(p, "number") || "", name: plain(word(p, "name")), hidden: p.v.some((v) => v.s === "hide") || word(p, "hide") === "yes", alternates: all(p, "alternate").map((v) => v.v[1].s) });
        }
      }
      library.set(s.v[1].s, { pins, power: Boolean(one(s, "power")), local: word(s, "power") === "local", description: property(s, "Description", "ki_description") || "", node: s });
    }
    for (const w of all(root, "wire")) {
      const points = all(one(w, "pts") || { v: [] }, "xy");
      if (points.length === 2) out.wires.push({ node: w, ends: points, p: points.map((p) => [Number(p.v[1].s), Number(p.v[2].s)]) });
    }
    for (const j of all(root, "junction")) out.junctions.push({ node: j, p: nums(j, "at") });
    for (const c of all(root, "no_connect")) out.crosses.push({ node: c, p: nums(c, "at") });
    for (const name of Object.keys(LABELS)) for (const l of all(root, name)) out.labels.push({ node: l, kind: LABELS[name], name: l.v[1].s, shape: word(l, "shape") || "", p: nums(l, "at") });
    for (const s of all(root, "sheet")) out.sheets.push({ node: s, uuid: word(s, "uuid") || "", name: property(s, "Sheetname", "Sheet name") || "", file: property(s, "Sheetfile", "Sheet file") || "", pins: all(s, "pin").map((p) => ({ name: p.v[1].s, p: nums(p, "at") })), at: nums(s, "at"), size: nums(s, "size") });
    for (const s of all(root, "symbol")) {
      const lib = library.get(word(s, "lib_name")) || library.get(word(s, "lib_id")), [x = 0, y = 0, turn = 0] = nums(s, "at"), mirror = word(s, "mirror") || "", unit = Number(word(s, "unit") || 1), style = Number(word(s, "convert") || word(s, "body_style") || 1);
      const chosen = new Map(all(s, "pin").map((p) => [p.v[1]?.s, word(p, "alternate")]));
      const pins = (lib?.pins || []).filter((p) => (!p.unit || p.unit === unit) && (!p.style || p.style === style)).map((p) => {
        const c = [1, 0, -1, 0][(turn / 90) & 3], d = [0, 1, 0, -1][(turn / 90) & 3];
        let dx = p.x * c - p.y * d, dy = -(p.x * d + p.y * c), out_ = [-[1, 0, -1, 0][(p.turn / 90) & 3], -[0, 1, 0, -1][(p.turn / 90) & 3]];   // away from the body
        out_ = [out_[0] * c - out_[1] * d, -(out_[0] * d + out_[1] * c)];
        if (mirror === "x") { dy = -dy; out_[1] = -out_[1]; }
        if (mirror === "y") { dx = -dx; out_[0] = -out_[0]; }
        return { ...p, function: chosen.get(p.number) || "", p: [near(x + dx), near(y + dy)], away: out_ };
      });
      out.symbols.push({ node: s, lib, lib_id: word(s, "lib_id") || "", uuid: word(s, "uuid") || "", unit, at: [x, y], pins, value: property(s, "Value") || "", ref: property(s, "Reference") || "", footprint: property(s, "Footprint") || "", instances: one(s, "instances") });
    }
    return out;
  }

  // ── the whole design ─────────────────────────────────────────────────────
  const folder = (path) => path.replace(/[\\/][^\\/]*$/, "");
  function resolve(from, name) {
    if (/^([a-z]:)?[\\/]/i.test(name)) return name;
    const parts = folder(from).split(/[\\/]/);
    for (const p of name.split(/[\\/]/)) { if (p === "..") parts.pop(); else if (p !== ".") parts.push(p); }
    return parts.join(from.includes("\\") ? "\\" : "/");
  }
  /** The files that the sheets of this one are in: to know what to read. */
  function children(text, path) { return sheet(text).sheets.map((s) => resolve(path, s.file)); }

  function read(files, rootPath) {
    const notes = [], sheets = new Map(), pages = [], up = new Map();
    const load = (path) => { if (!sheets.has(path)) sheets.set(path, sheet(files[path])); return sheets.get(path); };
    const find = (k) => { let r = k; while (up.has(r)) r = up.get(r); while (up.has(k)) { const next = up.get(k); up.set(k, r); k = next; } return r; };
    const join = (a, b) => { a = find(a); b = find(b); if (a !== b) up.set(a, b); };
    const old = new Map();                                 // KiCad 6 keeps the references of all sheets in the first file
    const rootSheet = load(rootPath);
    for (const p of all(one(rootSheet.root, "symbol_instances") || { v: [] }, "path")) old.set(p.v[1].s, word(p, "reference"));
    (function visit(path, id, trail) {
      if (trail.includes(path)) throw new Error(`${path} is a sheet of itself`);
      if (files[path] === undefined) { notes.push(`The sheet ${path.split(/[\\/]/).pop()} could not be read.`); return; }
      const s = load(path), page = { path, id, sheet: s, n: pages.length };
      pages.push(page);
      for (const c of s.sheets) visit(resolve(path, c.file), `${id}/${c.uuid}`, [...trail, path]);
    })(rootPath, `/${rootSheet.uuid}`, []);
    if ([...sheets.values()].some((s) => s.buses)) notes.push("Buses are not followed: a signal that leaves its sheet in a bus counts as open there.");

    const parts = new Map(), labels = [];
    for (const page of pages) {
      const key = (p) => `${page.n}:${at(p[0], p[1])}`, s = page.sheet;
      page.key = key;
      for (const w of s.wires) join(key(w.p[0]), key(w.p[1]));
      for (const j of s.junctions) for (const w of s.wires) if (on(w, j.p)) join(key(j.p), key(w.p[0]));
      for (const l of s.labels) {
        for (const w of s.wires) if (on(w, l.p)) join(key(l.p), key(w.p[0]));
        join(key(l.p), l.kind === "global" ? `g:${l.name}` : `n:${page.id}:${l.name}`);
        labels.push({ ...l, page });
      }
      for (const c of s.sheets) for (const p of c.pins) join(key(p.p), `n:${page.id}/${c.uuid}:${p.name}`);
      for (const symbol of s.symbols) {
        const ref = instanceOf(symbol, page) || old.get(`${page.id.replace(/^\/[^/]*/, "")}/${symbol.uuid}`) || symbol.ref;
        if (symbol.lib?.power) {
          for (const p of symbol.pins) { const name = symbol.value || p.name; join(key(p.p), symbol.lib.local ? `n:${page.id}:${name}` : `g:${name}`); labels.push({ kind: "global", name, p: p.p, page, power: true, symbol }); }
          continue;
        }
        const id = /\?$/.test(ref) || !ref ? `${ref}${symbol.uuid}` : ref;
        const part = parts.get(id) || { ref: id, value: symbol.value, lib: symbol.lib_id, footprint: symbol.footprint, description: symbol.lib?.description || "", units: [], pins: [] };
        parts.set(id, part);
        part.units.push({ symbol, page });
        for (const p of symbol.pins) {
          if (part.pins.some((q) => q.number === p.number && q.page === page && at(...q.p) === at(...p.p))) continue;
          part.pins.push({ ...p, page, key: key(p.p) });
          if (p.hidden && p.type === "power_in" && p.name) join(key(p.p), `g:${p.name}`);
        }
      }
    }
    // a local label joins the supply symbol or global label of its name on the same sheet
    for (const l of labels) if (l.kind === "global" && labels.some((o) => o.kind === "local" && o.page === l.page && o.name === l.name)) join(`g:${l.name}`, `n:${l.page.id}:${l.name}`);
    const nets = new Map(), net = (k) => { const r = find(k); if (!nets.has(r)) nets.set(r, { id: r, pins: [], labels: [], supply: false }); return nets.get(r); };
    for (const l of labels) { const n = net(l.page.key(l.p)); n.labels.push(l); if (l.power || (l.kind === "global" && SUPPLY.test(l.name))) n.supply = true; }
    for (const part of parts.values()) for (const p of part.pins) { p.net = net(p.key); p.part = part; p.net.pins.push(p); }
    for (const n of nets.values()) {
      if (n.pins.some((p) => /^power_(in|out)$/.test(p.type)) || n.labels.some((l) => SUPPLY.test(l.name))) n.supply = true;
      n.name = (n.labels.find((l) => l.kind === "global") || n.labels.find((l) => l.kind === "hier") || n.labels[0])?.name || "";
    }
    return { files, root: rootPath, pages, parts, nets, labels, notes, net, version: Math.max(...[...sheets.values()].map((s) => s.version)) };
  }
  function on(w, p) {
    const [[x1, y1], [x2, y2]] = w.p, [x, y] = p, e = 0.002;
    return Math.abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) < e * Math.max(1, Math.hypot(x2 - x1, y2 - y1)) && x >= Math.min(x1, x2) - e && x <= Math.max(x1, x2) + e && y >= Math.min(y1, y2) - e && y <= Math.max(y1, y2) + e;
  }
  function instanceOf(symbol, page) {
    for (const project of symbol.instances ? all(symbol.instances, "project") : []) for (const p of all(project, "path")) if (p.v[1].s === page.id) return word(p, "reference");
    return "";
  }

  // ── what is what ─────────────────────────────────────────────────────────
  const PASSIVE = /^(r|c|l|fb|rn|cp|d|y|x|tp|h|mh|fid|jp|nt|bt|f|g|#\w*)\d*\??/i;
  const PART_OF_CHIP = /^(MCU|CPU|RF_Module|RF_Bluetooth|RF_WiFi|RF_ZigBee|FPGA|DSP)/i;
  function chips(design) {
    return [...design.parts.values()].filter((p) => p.pins.length >= 8 && !/^(j|cn|con|p|x)\d/i.test(p.ref)).map((p) => {
      const free = p.pins.filter((q) => q.type === "bidirectional" || q.alternates.length).length;
      return { ref: p.ref, value: p.value, lib: p.lib, pins: new Set(p.pins.map((q) => q.number)).size, score: free + (PART_OF_CHIP.test(p.lib) ? 1000 : 0) + (/stm32|nrf5|rp20|rp23|esp32|atmega|attiny|msp|pic\d|dspic|lpc|sam[dl]|efm|efr|gd32|ch32|mimx|kinetis|mk\d/i.test(`${p.lib} ${p.value}`) ? 500 : 0) };
    }).filter((p) => p.score > 5).sort((a, b) => b.score - a.score);
  }
  const resistor = (part) => part.pins.length === 2 && /^(r|fb|jp|nt|rn)\d/i.test(part.ref);

  /** [{part, pins: [{pin, at: [numbers of the chip], through}]}] of all parts that a signal connects to the chip. */
  function links(design, ref) {
    const chip = design.parts.get(ref), found = [];
    if (!chip) throw new Error(`the schematic has no ${ref}`);
    const mine = (net) => [...new Set(net.pins.filter((p) => p.part === chip).map((p) => p.number))];
    for (const part of design.parts.values()) {
      if (part === chip || PASSIVE.test(part.ref) && !/^d\d/i.test(part.ref) || !part.pins.length) continue;
      const pins = part.pins.map((pin) => {
        if (pin.net.supply) return { pin, at: [], supply: true };
        const direct = mine(pin.net);
        if (direct.length) return { pin, at: direct };
        // behind a series resistor: a LED, a termination
        const beyond = pin.net.pins.filter((p) => resistor(p.part)).map((p) => [p.part, p.part.pins.find((q) => q !== p)]).filter(([, q]) => q && !q.net.supply && mine(q.net).length);
        return beyond.length === 1 && pin.net.pins.length <= 3 ? { pin, at: mine(beyond[0][1].net), through: beyond[0][0].ref, beyond: beyond[0][1] } : { pin, at: [] };
      });
      if (pins.some((p) => p.at.length)) found.push({ part, pins });
    }
    return found.sort((a, b) => a.part.ref.localeCompare(b.part.ref, undefined, { numeric: true }));
  }

  // ── writing ──────────────────────────────────────────────────────────────
  const LABEL = { local: "label", hier: "hierarchical_label", global: "global_label" };
  function labelText(label, p, away = [1, 0]) {
    const turn = away[0] > 0 ? 0 : away[0] < 0 ? 180 : away[1] < 0 ? 90 : 270, right = turn === 180 || turn === 270;
    const shape = label.kind === "local" ? "" : ` (shape ${label.shape || "bidirectional"})`;
    return `\n  (${LABEL[label.kind]} ${quote(label.name)}${shape} (at ${p[0]} ${p[1]} ${turn})\n    (effects (font (size 1.27 1.27)) (justify ${right ? "right" : "left"}${label.kind === "local" ? " bottom" : ""}))\n    (uuid ${quote(uuid())})\n  )`;
  }
  /** One text with parts of it replaced and something added before its last bracket. */
  function patch(text, cuts, more = "") {
    let out = text;
    for (const c of [...cuts].sort((x, y) => y.a - x.a)) out = out.slice(0, c.a) + (c.text ?? "") + out.slice(c.b);
    if (!more) return out;
    const end = out.lastIndexOf(")");
    return `${out.slice(0, end).replace(/\s*$/, "")}${more}\n${out.slice(end)}`;
  }
  function gone(text, node) {                              // with the white space before it
    let a = node.a; while (a > 0 && /[ \t]/.test(text[a - 1])) a--;
    if (text[a - 1] === "\n") a -= text[a - 2] === "\r" ? 2 : 1;
    return { a, b: node.b };
  }
  const single = (design, page) => {
    if (design.pages.filter((p) => p.path === page.path).length > 1) throw new Error(`The sheet ${page.path.split(/[\\/]/).pop()} is used more than once: a change in one would change all. Change it in KiCad.`);
  };
  const pinOf = (design, ref, number) => {
    const pin = design.parts.get(ref)?.pins.find((p) => p.number === String(number));
    if (!pin) throw new Error(`${ref} has no pin ${number} in the schematic.`);
    return pin;
  };
  const others = (pin) => pin.net.pins.filter((p) => !(p.part === pin.part && p.number === pin.number));

  /** The label by which a net can be joined on a page, or null when it has none there. */
  function reach(net, page) {
    const everywhere = net.labels.find((l) => l.kind === "global");
    if (everywhere) return { kind: "global", name: everywhere.name, shape: everywhere.power ? "input" : everywhere.shape };
    const here = net.labels.find((l) => l.page === page && l.kind === "local") || net.labels.find((l) => l.page === page);
    return here ? { kind: here.kind, name: here.name, shape: here.shape } : null;
  }
  const freeName = (design, name) => { const used = new Set(design.labels.map((l) => l.name)), base = name.replace(/[^\w+.-]+/g, "_").replace(/^_+|_+$/g, "") || "SIGNAL"; if (!used.has(base)) return base; let n = 2; while (used.has(`${base}_${n}`)) n++; return `${base}_${n}`; };

  /** Takes a pin off what is connected to it: its wires end a little before it, and carry ``label`` when one is given. */
  function detach(design, pin, label) {
    const { page } = pin, s = page.sheet, text = design.files[page.path], cuts = [], here = at(...pin.p); let more = "", put = false;
    single(design, page);
    const stacked = pin.net.pins.find((p) => p !== pin && p.page === page && at(...p.p) === here && !(p.part === pin.part && p.number === pin.number));
    if (stacked) throw new Error(`${pin.part.ref} pin ${pin.number} lies directly on ${stacked.part.ref}: move them apart in KiCad first.`);
    const wires = s.wires.filter((w) => at(...w.p[0]) === here || at(...w.p[1]) === here);
    if (s.wires.some((w) => !wires.includes(w) && on(w, pin.p)) && s.junctions.some((j) => at(...j.p) === here)) throw new Error(`A wire runs through ${pin.part.ref} pin ${pin.number}: change it in KiCad.`);
    for (const l of s.labels) if (at(...l.p) === here) cuts.push(gone(text, l.node));
    for (const j of s.junctions) if (at(...j.p) === here) cuts.push(gone(text, j.node));
    for (const symbol of s.symbols) if (symbol.lib?.power && symbol.pins.some((p) => at(...p.p) === here)) throw new Error(`${pin.part.ref} pin ${pin.number} is at the supply ${symbol.value}.`);
    for (const w of wires) {
      const from = at(...w.p[0]) === here ? 0 : 1, a = w.p[from], b = w.p[1 - from], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      // what sits on the wire, by its distance from the pin
      const stops = [...s.wires.filter((x) => x !== w).flatMap((x) => x.p), ...s.labels.map((l) => l.p), ...s.junctions.map((j) => j.p), ...s.symbols.flatMap((x) => x.pins.map((p) => p.p)), ...s.sheets.flatMap((x) => x.pins.map((p) => p.p))]
        .filter((p) => at(...p) !== here && on(w, p)).map((p) => Math.hypot(p[0] - a[0], p[1] - a[1]));
      const cut = Math.min(2 * GRID, length, ...stops), end = [near(a[0] + (b[0] - a[0]) * cut / length), near(a[1] + (b[1] - a[1]) * cut / length)];
      if (cut >= length - 0.001) cuts.push(gone(text, w.node));
      else for (const k of [0, 1]) cuts.push({ a: w.ends[from].v[k + 1].a, b: w.ends[from].v[k + 1].b, text: String(end[k]) });
      if (label) { more += labelText(label, end, [Math.sign(a[0] - b[0]), Math.sign(a[1] - b[1])]); put = true; }
    }
    return { files: { ...design.files, [page.path]: patch(text, cuts, more) }, put };
  }
  /** Puts labels at pins (nothing else is at their ends but perhaps a "not connected" cross). */
  function attach(design, list) {
    const files = { ...design.files }, by = new Map();
    for (const { pin, label } of list) { single(design, pin.page); by.set(pin.page, [...(by.get(pin.page) || []), { pin, label }]); }
    for (const [page, items] of by) {
      const text = files[page.path], cuts = [];
      for (const { pin } of items) for (const c of page.sheet.crosses) if (at(...c.p) === at(...pin.p)) cuts.push(gone(text, c.node));
      files[page.path] = patch(text, cuts, items.map(({ pin, label }) => labelText(label, pin.p, pin.away)).join(""));
    }
    return files;
  }
  /** Connects ``pin`` (which is open now) with the net of ``to``. */
  function connect(design, pin, to, name, wanted) {
    const net = to.net, has = wanted && to.page === pin.page ? wanted : reach(net, pin.page);
    if (has) return attach(design, [{ pin, label: has }, ...(net.labels.some((l) => l.name === has.name && (l.page === pin.page || l.kind === "global")) ? [] : [{ pin: to, label: has }])]);
    const label = { kind: to.page === pin.page ? "local" : "global", name: freeName(design, name) };
    return attach(design, [{ pin, label }, { pin: to, label }]);
  }
  const say = (pin) => `${pin.part.ref} ${pin.name || pin.number}`;

  /**
   * wish: { chip: ref, set: [{ref, number, to: number of the chip's pin or ""}], remove: [ref],
   *         add: [{key, name, value, prefix, pins: [{name, to}], supply: {name: "GND" | "power"}}] }
   * Returns {files: only the changed ones, added: {key: ref}, notes}. Nothing else than the wish may differ in what is
   * connected afterwards, else it throws and nothing is changed.
   */
  function write(files, root, wish) {
    const notes = [], added = {}, before = read(files, root); let design = before;
    const again = (next) => { design = read(next, root); };
    const now = () => { const map = new Map(); for (const { part, pins } of links(design, wish.chip)) for (const p of pins) map.set(`${part.ref}|${p.pin.number}`, p); return map; };
    const chip = (number) => pinOf(design, wish.chip, number), touched = new Set(), touch = (ref, number) => touched.add(`${ref}|${number}`);

    for (const ref of wish.remove || []) {
      const part = design.parts.get(ref);
      if (!part) continue;
      const next = { ...design.files };
      for (const page of new Set(part.units.map((u) => u.page))) {
        single(design, page);
        const text = next[page.path], pins = part.pins.filter((p) => p.page === page), s = page.sheet;
        const bare = s.labels.filter((l) => pins.some((p) => at(...p.p) === at(...l.p)) && !s.wires.some((w) => on(w, l.p)));
        next[page.path] = patch(text, [...part.units.filter((u) => u.page === page).map((u) => u.symbol.node), ...bare.map((l) => l.node)].map((n) => gone(text, n)));
      }
      for (const p of part.pins) touch(ref, p.number);
      again(next);
    }

    // which wires move. When all that hangs on a pin of the chip goes to one other pin, the chip's end moves; else the part's
    const links_ = now(), moves = [];
    for (const w of wish.set || []) {
      const link = links_.get(`${w.ref}|${w.number}`), from = link?.at || [];
      if (w.to ? from.length === 1 && from[0] === String(w.to) : !from.length) continue;
      moves.push({ ...w, to: String(w.to || ""), from: from[0] || "", link });
    }
    const groups = new Map();
    for (const m of moves.filter((x) => x.from)) groups.set(m.from, [...(groups.get(m.from) || []), m]);
    const joins = [], leaving = new Set(moves.filter((m) => m.from).flatMap((m) => [`${m.ref}|${m.number}`, ...(m.link.beyond ? m.link.beyond.part.pins.map((p) => `${p.part.ref}|${p.number}`) : [])]));
    for (const [from, list] of groups) {
      const there = [...links_.values()].filter((l) => l.at.includes(from)), whole = there.length === list.length && list.every((m) => m.to === list[0].to) && list[0].to && !others(chip(list[0].to)).some((p) => !leaving.has(`${p.part.ref}|${p.number}`)), first = list[0];
      if (whole) {
        const pin = chip(from), wanted = reach(pin.net, pin.page), anchor = first.link.through ? first.link.beyond : pinOf(design, first.ref, first.number);
        const needs = !wanted && { kind: "local", name: freeName(design, `${first.ref}_${first.link.pin.name || first.number}`) };
        const step = detach(design, pin, needs && chip(first.to).page === pin.page ? needs : null);
        touch(wish.chip, from); touch(wish.chip, first.to);
        joins.push({ number: first.to, ref: anchor.part.ref, pin: anchor.number, name: `${first.ref}_${first.link.pin.name || first.number}`, label: wanted || (step.put ? needs : null), chipMoves: true });
        again(step.files);
      } else for (const m of list) {
        if (m.to && chip(m.to).net.supply) throw new Error(`${say(chip(m.to))} is at the supply ${chip(m.to).net.name} in KiCad.`);
        if (m.link.through) throw new Error(`${m.ref} is at ${say(chip(from))} through ${m.link.through}, and one of the two pins has other parts on it: change it in KiCad.`);
        again(detach(design, pinOf(design, m.ref, m.number)).files);
        touch(m.ref, m.number);
        if (m.to) { joins.push({ number: m.to, ref: m.ref, pin: m.number, name: `${m.ref}_${m.link.pin.name || m.number}` }); touch(wish.chip, m.to); }
      }
    }
    for (const m of moves.filter((x) => !x.from && x.to)) {
      const pin = pinOf(design, m.ref, m.number);
      if (others(pin).length) throw new Error(`${say(pin)} is connected to ${say(others(pin)[0])} in KiCad and not to the chip: take that off there first.`);
      joins.push({ number: m.to, ref: m.ref, pin: m.number, name: `${m.ref}_${pin.name || m.number}` }); touch(m.ref, m.number); touch(wish.chip, m.to);
    }
    for (const j of joins) {
      const mine = chip(j.number), theirs = pinOf(design, j.ref, j.pin);
      if (mine.net === theirs.net) continue;
      const busy = others(mine);
      if (j.chipMoves) {
        if (busy.length) throw new Error(`${say(mine)} is connected to ${say(busy[0])} in KiCad: free it there first.`);
        again(connect(design, mine, theirs, j.name, j.label));
      } else {
        if (mine.net.supply) throw new Error(`${say(mine)} is at the supply ${mine.net.name} in KiCad.`);
        const known = busy.filter((p) => !(wish.set || []).some((w) => w.ref === p.part.ref && String(w.to) === String(j.number)) && !PASSIVE.test(p.part.ref));
        const far = [...now()].find(([key, l]) => l.through && l.at.includes(String(j.number)) && !key.startsWith(`${j.ref}|`));
        if (!known.length && far) notes.push(`${say(mine)} now also has ${far[0].replace("|", " pin ")} on it, through ${far[1].through}.`);
        if (known.length) notes.push(`${say(mine)} now also has ${say(known[0])} on it.`);
        again(connect(design, theirs, mine, j.name));
      }
    }

    for (const a of wish.add || []) {
      const made = place(design, chip((a.pins.find((p) => p.to) || {}).to || design.parts.get(wish.chip).pins[0].number).page, a);
      again(made.files); added[a.key] = made.ref;
      for (const [n, p] of made.pins.entries()) {
        touch(made.ref, String(n + 1));
        const pin = () => pinOf(design, made.ref, n + 1);
        if (p.to) { touch(wish.chip, p.to); again(connect(design, pin(), chip(p.to), `${made.ref}_${p.name}`)); }
        else if (p.supply) {
          const mcu = design.parts.get(wish.chip).pins.filter((q) => q.net.supply && others(q).length + q.net.labels.length), ground = /gnd|vss/i;
          const source = mcu.find((q) => ground.test(`${q.name} ${q.net.name}`) === (p.supply === "GND"));
          if (source) again(connect(design, pin(), source, p.supply === "GND" ? "GND" : "VDD")); else notes.push(`${made.ref} ${p.name}: the chip has no such supply in the schematic, connect it in KiCad.`);
        }
      }
    }

    // read again: what was asked for is there, and nothing else has changed
    const after = now();
    for (const w of wish.set || []) {
      if ((wish.remove || []).includes(w.ref)) continue;
      const got = after.get(`${w.ref}|${w.number}`)?.at || [];
      if (w.to ? !got.includes(String(w.to)) : got.length) throw new Error(`${w.ref} pin ${w.number} could not be put on ${w.to || "nothing"} safely. Nothing was written: change it in KiCad.`);
    }
    for (const a of wish.add || []) for (const [n, p] of a.pins.entries()) if (p.to && !after.get(`${added[a.key]}|${n + 1}`)?.at.includes(String(p.to))) throw new Error(`${a.value} ${p.name} could not be connected. Nothing was written.`);
    const shape = (d) => {
      const seen = new Map();
      for (const net of d.nets.values()) {
        const pins = [...new Set(net.pins.map((p) => `${p.part.ref}|${p.number}`).filter((k) => !touched.has(k) && !Object.values(added).includes(k.split("|")[0])))].sort();
        if (pins.length) seen.set(pins.join(" "), 1);
      }
      return [...seen.keys()].sort();
    };
    const was = shape(before), is = shape(design), wrong = is.find((k) => !was.includes(k)) || was.find((k) => !is.includes(k));
    if (wrong) throw new Error(`The change would also touch ${wrong.split(" ").slice(0, 3).map((k) => k.replace("|", " pin ")).join(", ")}. Nothing was written: change it in KiCad.`);
    return { files: Object.fromEntries(Object.entries(design.files).filter(([path, text]) => text !== files[path])), added, notes };
  }

  // ── a new part ───────────────────────────────────────────────────────────
  const PAPER = { A5: [210, 148], A4: [297, 210], A3: [420, 297], A2: [594, 420], A1: [841, 594], A0: [1189, 841], A: [279.4, 215.9], B: [431.8, 279.4], C: [558.8, 431.8], D: [863.6, 558.8] };
  function place(design, page, a) {
    single(design, page);
    const s = page.sheet;
    if (s.version < 20230121) throw new Error("New parts need a schematic of KiCad 7 or later: open it in KiCad and save it once.");
    const pins = a.pins, rows = Math.max(pins.length, 1), h = (rows + 1) * 2.54, w = Math.max(10.16, Math.ceil(Math.max(...pins.map((p) => p.name.length), 4) * 1.6 / 2.54) * 2.54 + 2.54);
    const refs = new Set([...design.parts.values()].map((p) => p.ref)); let n = 1; while (refs.has(`${a.prefix}${n}`)) n++;
    const ref = `${a.prefix}${n}`, name = `embeddyn:${a.name.replace(/[^\w.+-]+/g, "_")}`, hide = s.version >= 20241004 ? " (hide yes)" : " hide";
    // a free place on the sheet, or right of everything when it is full
    const [W, H] = s.paper[0] === "User" ? s.paper.slice(1, 3).map(Number) : s.paper.includes("portrait") ? [...(PAPER[s.paper[0]] || PAPER.A4)].reverse() : PAPER[s.paper[0]] || PAPER.A4;
    const used = [...s.wires.map((x) => [Math.min(x.p[0][0], x.p[1][0]), Math.min(x.p[0][1], x.p[1][1]), Math.max(x.p[0][0], x.p[1][0]), Math.max(x.p[0][1], x.p[1][1])]), ...s.labels.map((l) => [l.p[0] - 15, l.p[1] - 2, l.p[0] + 15, l.p[1] + 2]), ...s.sheets.map((x) => [x.at[0], x.at[1], x.at[0] + x.size[0], x.at[1] + x.size[1]]),
      ...s.symbols.map((x) => { const xs = [x.at[0], ...x.pins.map((p) => p.p[0])], ys = [x.at[1], ...x.pins.map((p) => p.p[1])]; return [Math.min(...xs) - 3, Math.min(...ys) - 4, Math.max(...xs) + 3, Math.max(...ys) + 4]; })];
    const box = (x, y) => [x - 20, y - h / 2 - 8, x + w + 6, y + h / 2 + 8], free = (x, y) => { const b = box(x, y); return !used.some((u) => u[0] < b[2] && u[2] > b[0] && u[1] < b[3] && u[3] > b[1]); };
    let spot = null;
    for (let y = 30.48; !spot && y + h / 2 + 8 < H - 35; y += 5.08) for (let x = 38.1; !spot && x + w + 6 < W - 12; x += 5.08) if (free(x, y)) spot = [x, y];
    spot ||= [Math.ceil((Math.max(W, ...used.map((u) => u[2])) + 30) / 2.54) * 2.54, 50.8];
    const [x, y] = spot.map((v) => near(Math.round(v / 2.54) * 2.54)), top = Math.floor(rows / 2) * 2.54, font = "(effects (font (size 1.27 1.27))";
    const prop = (key, value, px, py, hidden) => `    (property ${quote(key)} ${quote(value)} (at ${near(px)} ${near(py)} 0)\n      ${font}${hidden ? hide : ""})\n    )\n`;
    const symbol = `    (symbol ${quote(name)} (in_bom yes) (on_board yes)\n${prop("Reference", a.prefix, 0, top + 5.08)}${prop("Value", a.value, 0, top + 2.54 + 1.27)}${prop("Footprint", "", 0, 0, true)}${prop("Datasheet", "", 0, 0, true)}`
      + `      (symbol ${quote(`${name.split(":")[1]}_0_1`)}\n        (rectangle (start 2.54 ${near(top + 2.54)}) (end ${near(2.54 + w)} ${near(top - rows * 2.54)})\n          (stroke (width 0.254) (type default)) (fill (type background)))\n      )\n      (symbol ${quote(`${name.split(":")[1]}_1_1`)}\n`
      + pins.map((p, i) => `        (pin ${p.supply ? "power_in" : "bidirectional"} line (at 0 ${near(top - i * 2.54)} 0) (length 2.54)\n          (name ${quote(p.name)} ${font})) (number ${quote(i + 1)} ${font})))\n`).join("") + "      )\n    )\n";
    const project = design.root.split(/[\\/]/).pop().replace(/\.kicad_sch$/i, ""), text = design.files[page.path], library = one(s.root, "lib_symbols");
    const instance = `\n  (symbol (lib_id ${quote(name)}) (at ${x} ${y} 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)\n    (uuid ${quote(uuid())})\n${prop("Reference", ref, x + 2.54, y - top - 5.08)}${prop("Value", a.value, x + 2.54, y - top - 3.81)}${prop("Footprint", "", x, y, true)}${prop("Datasheet", "", x, y, true)}`
      + pins.map((p, i) => `    (pin ${quote(i + 1)} (uuid ${quote(uuid())}))\n`).join("") + `    (instances (project ${quote(project)} (path ${quote(page.id)} (reference ${quote(ref)}) (unit 1))))\n  )`;
    const cuts = s.library.has(name) ? [] : library ? [{ a: library.b - 1, b: library.b - 1, text: `\n${symbol}  ` }] : [];
    const more = library ? instance : `\n  (lib_symbols\n${symbol}  )${instance}`;
    return { ref, pins, files: { ...design.files, [page.path]: patch(text, cuts, more) } };
  }

  scope.KiCad = { parse, read, children, chips, links, write, supply: (name) => SUPPLY.test(name), plain };
  if (typeof module !== "undefined") module.exports = scope.KiCad;
})(typeof window !== "undefined" ? window : globalThis);
