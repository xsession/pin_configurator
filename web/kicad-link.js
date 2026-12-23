// The board builder and a KiCad project: the schematic is read into the drawing (web/kicad.js does the reading), and what
// is changed in the drawing is written back into the same files. The drawing remembers what the two had in common the
// last time (builder.kicad.base), so that changes on both sides are brought together pin by pin.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id), K = window.KiCad;
  const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const B = () => window.BoardBuilder, state = () => B().state, link = () => state().board?.builder?.kicad;
  const short = (path) => String(path).split(/[\\/]/).pop().replace(/\.kicad_sch$/i, "");
  let source = null, newer = false, busy = false, looked = 0, trouble = "";          // source: {root, files: {path: {text, stamp}}, design}

  async function ask(url, body) {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), data = await res.json();
    if (!res.ok) throw Object.assign(new Error(data.error || "That did not work."), data);
    return data;
  }
  async function fetchAll(root) {
    const files = {}; let next = [root];
    while (next.length) {
      const got = await ask("/api/kicad/read", { paths: next });
      if (got.missing.includes(root)) throw new Error(`${root} is not there.`);
      Object.assign(files, got.files);
      next = [...new Set(Object.entries(got.files).flatMap(([path, f]) => K.children(f.text, path)))].filter((p) => !(p in files) && !got.missing.includes(p));
    }
    return { root, files, design: K.read(texts(files), root) };
  }
  const texts = (files) => Object.fromEntries(Object.entries(files).map(([path, f]) => [path, f.text]));

  // ── the chip ─────────────────────────────────────────────────────────────
  const tokens = (name) => K.plain(name).toUpperCase().split(/[^A-Z0-9]+/).map((t) => t.replace(/^(GPIO|GP|IO|DIO)(?=\d)/, "IO")).filter(Boolean);
  const alike = (a, b) => { const x = tokens(a), y = tokens(b); return x.some((t) => t.length > 1 && y.includes(t)); };
  /** Which pin of the package each pin of the symbol is: by its number when the names agree, else by its name. */
  function pinMap(part, board) {
    const byNumber = new Map(board.pins.map((p) => [String(p.number), p])), map = new Map(), sure = part.pins.filter((p) => byNumber.has(p.number) && alike(p.name, byNumber.get(p.number).name)).length;
    if (sure >= part.pins.length * .5) { for (const p of part.pins) if (byNumber.has(p.number) && (alike(p.name, byNumber.get(p.number).name) || p.type?.startsWith("power"))) map.set(p.number, Number(p.number)); }
    for (const p of part.pins) if (!map.has(p.number)) { const hits = board.pins.filter((q) => alike(p.name, q.name) && !B().power(q.name) && ![...map.values()].includes(Number(q.number))); if (hits.length === 1) map.set(p.number, Number(hits[0].number)); }
    return map;
  }
  /** The packages that this symbol can be, the fitting pin count first. */
  function packages(part) {
    const names = [part.value, part.lib.split(":").pop()].map((n) => n.toUpperCase().replace(/[^A-Z0-9]/g, "")), count = new Set(part.pins.map((p) => p.number)).size;
    return availableBoards.filter((b) => { const n = String(b.name).toUpperCase().replace(/[^A-Z0-9]/g, ""); return n.length > 4 && names.some((m) => m.includes(n)); })
      .sort((a, b) => Math.abs(a.pin_count - count) - Math.abs(b.pin_count - count) || b.name.length - a.name.length);
  }
  /** A chip that no package is known of: its pins and functions are those of the symbol. */
  function chipOf(part) {
    const seen = new Set(), pins = part.pins.filter((p) => !seen.has(p.number) && seen.add(p.number)), blocks = new Map(), matrix = /esp32|nrf5/i.test(`${part.value} ${part.lib}`), name = /\w{3}/.test(part.value) ? part.value : part.lib.split(":").pop();
    const af = (block, signal, label, id) => { blocks.set(block, (blocks.get(block) || new Set()).add(signal)); return { name: label, peripheral: block, signal, function_id: id, pincm: -1, direction: "io" }; };
    const xs = pins.map((p) => p.p[0]), ys = pins.map((p) => p.p[1]);
    const side = (p) => (p.away[0] < 0 ? "left" : p.away[0] > 0 ? "right" : p.away[1] < 0 ? "top" : "bottom");
    const list = pins.map((p, i) => {
      const supply = B().power(p.name) || (p.type?.startsWith("power") ? "power" : ""), io = !supply && !/^(nc|no_connect)$/i.test(p.type) && !/^(n?reset|nrst|en|chip_pu|xtal(?!_32k)|osc|xin|xout|nc|lna|ant|rf|exp?$)/i.test(p.name), functions = [];
      if (io) {
        const number = tokens(p.name).map((t) => /^IO(\d+)$/.exec(t) || /^P([A-Z]?)(\d+)$/.exec(t)).find(Boolean), n = number ? number[number.length - 1] : String(i);
        functions.push(af(number?.[2] !== undefined && number[1] ? `gpio${number[1].toLowerCase()}` : "gpio0", n, `GPIO${n}`, 0));
        for (const a of p.alternates) { const m = /^([A-Za-z]+\d*[A-Za-z]*?\d*)_(\w+)$/.exec(a); if (m) functions.push(af(m[1].toLowerCase(), m[2].toLowerCase(), a, functions.length)); }
        if (matrix) for (const [block, signals] of [["i2c0", ["sda", "scl"]], ["i2c1", ["sda", "scl"]], ["spi2", ["sck", "mosi", "miso", "cs"]], ["spi3", ["sck", "mosi", "miso", "cs"]], ["uart1", ["tx", "rx"]], ["uart2", ["tx", "rx"]], ["pwm0", ["out"]]]) for (const s of signals) functions.push(af(block, s, `${block}_${s}`.toUpperCase(), functions.length));
      }
      return { number: i + 1, name: p.name || p.number, port: "", gpio_num: -1, kind: supply === "GND" ? "ground" : supply ? "power" : io ? "io" : "special", side: side(p), alt_functions: functions, kicad: p.number, order: side(p) === "left" || side(p) === "right" ? ys[i] : xs[i] };
    });
    // around the chip as on the symbol: down the left side, along the bottom, up the right side, back along the top
    const order = { left: 1, bottom: 1, right: -1, top: -1 }, sides = ["left", "bottom", "right", "top"];
    list.sort((a, b) => sides.indexOf(a.side) - sides.indexOf(b.side) || (a.order - b.order) * order[a.side]).forEach((p) => { delete p.order; });
    return { board: name.toLowerCase().replace(/[^a-z0-9]+/g, "_"), soc: name, vendor: "kicad", package: `KiCad symbol, ${list.length} pins`, pin_count: list.length, pins: list, external_devices: [], output_targets: [], cores: [],
      peripherals: [...blocks].sort().map(([block, signals]) => ({ name: block, display: block.toUpperCase(), signals: [...signals], core_id: "", available_cores: [], enabled: false })) };
  }
  const mapOf = (part, board) => (board.vendor === "kicad" ? new Map(board.pins.map((p) => [p.kicad, p.number])) : pinMap(part, board));

  // ── the parts ────────────────────────────────────────────────────────────
  const SAME = [["SDA", "SDI", "I2C_SDA"], ["SCL", "SCK", "I2C_SCL", "I2C_SCK"], ["SCK", "SCLK", "CLK", "SCL", "SPI_SCLK", "SPI_SCK"], ["MOSI", "SDI", "DIN", "DI", "SI", "COPI", "SPI_SDIN", "SDA"], ["MISO", "SDO", "DOUT", "DO", "SO", "CIPO"], ["CS", "NCS", "CSN", "CSB", "SS", "NSS", "CE"], ["DC", "D_C", "RS", "A0"],
    ["RST", "RESET", "RES", "NRST"], ["INT", "IRQ", "INT1", "INTN", "NINT", "ALERT", "ALE"], ["TX", "TXD", "TXO"], ["RX", "RXD", "RXI"], ["BL", "LED", "BLK", "LEDA"], ["DATA", "DQ", "DOUT", "SIG", "OUT"]];
  const known = (name) => K.plain(name).toUpperCase().split("/").map((n) => n.trim().replace(/[^A-Z0-9+-]+/g, "_").replace(/^_+|_+$/g, "")).filter(Boolean);
  function fits(signal, pin) {
    const names = known(pin.name), s = signal.toUpperCase();
    if (names.includes(s)) return 2;
    return SAME.some((g) => g[0] === s && names.some((n) => g.includes(n))) ? 1 : 0;
  }
  const kind = (k) => boardParts.find((p) => p.lab?.kind === k);
  /** The part of the builder's list that this symbol is, or null. */
  function entryOf(part, pins) {
    const flat = (s) => String(s).toUpperCase().replace(/[^A-Z0-9]/g, ""), name = `${flat(part.value)} ${flat(part.lib.split(":").pop())}`, all = `${part.value} ${part.lib} ${part.description}`;
    const hits = boardParts.filter((p) => [p.display.split(/[\s(]/)[0], p.compatible.split(",").pop()].some((n) => flat(n).length >= 5 && name.includes(flat(n))));
    if (hits.length) {
      const wired = pins.filter((p) => p.at.length), family = hits.length < 2 ? "" : wired.some((p) => fits("CS", p.pin)) ? "spi" : wired.some((p) => /SDA|SCL/i.test(p.pin.name)) ? "i2c" : "";
      return hits.find((p) => p.bus_family === family) || hits[0];
    }
    if (pins.filter((p) => p.at.length).length !== 1) return null;
    if (/\bled\b|:LED/i.test(all) && part.pins.length <= 2) return kind("led");
    if (/button|SW_Push|tactile|\btact\b/i.test(all)) return kind("button");
    if (/potentiometer|trimmer/i.test(all) || /^rv\d/i.test(part.ref)) return kind("potentiometer");
    return /buzzer|speaker/i.test(all) ? kind("speaker") : null;
  }
  function deviceOf({ part, pins }, id) {
    const entry = entryOf(part, pins), names = new Map(), open = [], one = pins.filter((p) => p.at.length);
    const template = entry ? structuredClone(entry) : { category: "device", bus_family: "", compatible: "", address: "", required_signals: [], notes: part.description, frameworks: ["zephyr", "arduino"] };
    const left = [...pins];
    for (const level of [2, 1]) for (const signal of template.required_signals) {
      if (names.has(signal.toUpperCase())) continue;
      const hit = left.filter((p) => !p.supply && fits(signal, p.pin) >= level).sort((a, b) => b.at.length - a.at.length)[0];
      if (hit) { names.set(signal.toUpperCase(), hit); left.splice(left.indexOf(hit), 1); }
    }
    if (template.required_signals.length === 1 && !names.size && one.length === 1) { names.set(template.required_signals[0].toUpperCase(), one[0]); left.splice(left.indexOf(one[0]), 1); }
    for (const p of left) {
      if (p.supply && entry) continue;
      const plainName = known(p.pin.name).join("/") || `PIN_${p.pin.number}`; let name = plainName, n = 2;
      if (!p.at.length && entry) continue;
      if ([...names.values()].some((q) => q.pin.number === p.pin.number)) continue;
      while (names.has(name)) name = `${plainName}_${n++}`;
      names.set(name, p); if (p.at.length) open.push(name);
    }
    const supply = entry ? ["VCC", "GND"].filter((n) => !names.has(n)) : [], value = /\w/.test(part.value) ? part.value : part.lib.split(":").pop();
    const device = { ...template, id, display: `${part.ref} ${value}`.slice(0, 40), bus: "", required_signals: [...template.required_signals, ...open], pins: [...new Set([...template.required_signals.map((s) => s.toUpperCase()), ...names.keys(), ...supply])] };
    return { device, pins: Object.fromEntries([...names].map(([n, p]) => [n, p.pin.number])), at: Object.fromEntries([...names].map(([n, p]) => [n, p.at[0] || ""])) };
  }
  const idOf = (part, taken) => { const base = `${part.ref}_${/\w{2}/.test(part.value) ? part.value : part.lib.split(":").pop()}`.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 32); let id = base, n = 2; while (taken.has(id)) id = `${base}_${n++}`; taken.add(id); return id; };

  // ── KiCad into the drawing ───────────────────────────────────────────────
  async function bring(ref, choice) {
    const { design, root } = source, part = design.parts.get(ref), board = choice === "symbol" ? chipOf(part) : await fetch(`/api/board/${encodeURIComponent(choice)}`).then((r) => r.json());
    if (board.error) throw new Error(board.error);
    const map = mapOf(part, board), taken = new Set(), kicad = { root, chip: ref, parts: {}, base: {} }, devices = [], connections = [], lost = [];
    for (const l of K.links(design, ref)) {
      const id = idOf(l.part, taken), made = deviceOf(l, id);
      devices.push(made.device);
      kicad.parts[id] = { ref: l.part.ref, pins: made.pins };
      for (const [name, number] of Object.entries(made.at)) {
        kicad.base[`${id}|${name}`] = number;
        if (!number) continue;
        if (map.has(number)) connections.push({ board_pin: map.get(number), device_id: id, device_pin: name, route_points: [] });
        else { delete kicad.parts[id].pins[name]; lost.push(`${l.part.ref} ${name}`); }                 // left alone when written
      }
    }
    const name = short(root);
    await B().open({ ...board, pin_states: {}, external_devices: devices, manual_connections: connections, mcu_modules: [], builder: { name, wired: [], v: 0, kicad } }, { name, base: choice === "symbol" ? "" : choice, dirty: true });
    B().settle(devices.map((d) => d.id));
    newer = false; show();
    const said = [`${devices.length} parts read from ${name}`, ...(lost.length ? [`${lost.length} pins (${lost.slice(0, 3).join(", ")}) have no place on this package: is it the right one?`] : []), ...design.notes];
    B().say(said.join(". "), lost.length ? "warn" : "ok");
  }

  /** What the drawing has at each pin now, as numbers of KiCad's chip. */
  function drawn() {
    const { board } = state(), k = link(), part = source.design.parts.get(k.chip);
    if (!part) throw new Error(`${k.chip} is no longer in the schematic: open the project again.`);
    const back = new Map([...mapOf(part, board)].map(([kicad, number]) => [Number(number), kicad])), at = {};
    for (const [id, p] of Object.entries(k.parts)) for (const name of Object.keys(p.pins)) at[`${id}|${name}`] = "";
    for (const w of board.manual_connections) at[`${w.device_id}|${w.device_pin}`] = back.get(Number(w.board_pin)) || "";
    return at;
  }
  /** What the schematic has at each pin, as last read: of several pins of the chip the one known before. */
  function inKicad() {
    const k = link(), at = {}, all = new Map(K.links(source.design, k.chip).map((l) => [l.part.ref, l]));
    for (const [id, p] of Object.entries(k.parts)) {
      if (!source.design.parts.has(p.ref)) continue;
      for (const [name, number] of Object.entries(p.pins)) { const key = `${id}|${name}`, there = all.get(p.ref)?.pins.find((q) => q.pin.number === number)?.at || []; at[key] = there.includes(k.base[key]) ? k.base[key] : there[0] || ""; }
    }
    return at;
  }
  /** Has the schematic something that this drawing has not taken over yet? */
  function news() {
    const k = link(), at = inKicad(), have = new Set(Object.values(k.parts).map((p) => p.ref));
    return Object.values(k.parts).some((p) => !source.design.parts.has(p.ref)) || Object.entries(at).some(([key, value]) => value !== (k.base[key] || "")) || K.links(source.design, k.chip).some((l) => !have.has(l.part.ref));
  }
  const PREFIX = { led: "D", button: "SW", switch: "SW", encoder: "SW", potentiometer: "RV", speaker: "BZ", relay: "K", servo: "J", dc_motor: "J", stepper: "J" };
  /** The changes that KiCad does not have yet: [{text, set | add | remove}]. */
  function changes() {
    const k = link(); if (!k || !source) return [];
    const { board } = state(), at = drawn(), chip = source.design.parts.get(k.chip), out = [], pinName = (n) => (n ? K.plain(chip.pins.find((p) => p.number === n)?.name) || n : "nothing"), alive = new Map(board.external_devices.map((d) => [d.id, d]));
    for (const [id, p] of Object.entries(k.parts)) {
      if (!alive.has(id)) { out.push({ text: `Remove ${p.ref}`, remove: p.ref, id }); continue; }
      for (const [name, number] of Object.entries(p.pins)) { const key = `${id}|${name}`; if ((k.base[key] || "") !== at[key]) out.push({ text: `${alive.get(id).display}: ${name} from ${pinName(k.base[key])} to ${pinName(at[key])}`, set: { ref: p.ref, number, to: at[key] } }); }
    }
    for (const d of board.external_devices) if (!k.parts[d.id]) {
      const pins = [...new Set(d.pins)].map((name) => { const supply = B().power(name); return supply && supply !== "nc" ? { name, supply } : { name, to: at[`${d.id}|${name}`] || "" }; });
      out.push({ text: `Add ${d.display} (${pins.filter((p) => p.to).length} wires)`, add: { key: d.id, name: d.id.replace(/_\d+$/, ""), value: d.display, prefix: PREFIX[d.lab?.kind] || "U", pins } });
    }
    return out;
  }
  async function write(force = false) {
    const k = link(), list = changes();
    if (!list.length) return;
    const made = K.write(texts(source.files), k.root, { chip: k.chip, set: list.filter((c) => c.set).map((c) => c.set), remove: list.filter((c) => c.remove).map((c) => c.remove), add: list.filter((c) => c.add).map((c) => c.add) });
    let answer;
    try { answer = await ask("/api/kicad/write", { force, files: Object.fromEntries(Object.entries(made.files).map(([path, text]) => [path, { text, stamp: source.files[path].stamp }])) }); } catch (error) {
      if (error.changed) { newer = true; await look(true); throw new Error(`${error.message} It is read again: look at the changes once more.`); }
      if (error.open && await window.askSure(`${error.message}\nWhen you save there, KiCad writes its own copy over this. Close the schematic in KiCad first, or write now and reopen it there without saving.`, "Write now", true)) return write(true);
      if (error.open) return;
      throw error;
    }
    for (const c of list) {
      if (c.remove) { delete k.parts[c.id]; for (const key of Object.keys(k.base)) if (key.startsWith(`${c.id}|`)) delete k.base[key]; }
      if (c.add) k.parts[c.add.key] = { ref: made.added[c.add.key], pins: Object.fromEntries(c.add.pins.flatMap((p, i) => (p.supply ? [] : [[p.name, String(i + 1)]]))) };
    }
    source = await fetchAll(k.root);
    k.base = inKicad(); newer = false; B().touch(); show();
    $("bbKicadDo").close();
    B().say([`${list.length} change${list.length > 1 ? "s" : ""} written into ${Object.keys(made.files).map(short).join(", ")}. In KiCad: open the schematic again, then Update PCB from Schematic (F8)`, ...made.notes].join(". "), "ok");
  }

  /** KiCad has changed the files: its changes come into the drawing, what was changed here only stays. */
  async function again() {
    const k = link(), before = drawn(), was = { ...k.base };
    source = await fetchAll(k.root);
    const { board } = state(), chip = source.design.parts.get(k.chip);
    if (!chip) throw new Error(`${k.chip} is no longer in the schematic: open the project again.`);
    const map = mapOf(chip, board), all = K.links(source.design, k.chip), theirs = inKicad(), told = [], taken = new Set(board.external_devices.map((d) => d.id)), fresh = [];
    await B().change(() => {
      for (const [id, p] of Object.entries(k.parts)) {
        const device = board.external_devices.find((d) => d.id === id);
        if (!source.design.parts.has(p.ref)) {
          delete k.parts[id]; for (const key of Object.keys(k.base)) if (key.startsWith(`${id}|`)) delete k.base[key];
          state().board.external_devices = state().board.external_devices.filter((d) => d.id !== id);
          state().board.manual_connections = state().board.manual_connections.filter((w) => w.device_id !== id);
          if (device) told.push(`${p.ref} was removed`);
          continue;
        }
        for (const name of Object.keys(p.pins)) {
          const key = `${id}|${name}`, value = theirs[key];
          k.base[key] = value;
          if (!device || value === (was[key] || "") || value === before[key]) continue;
          state().board.manual_connections = state().board.manual_connections.filter((w) => !(w.device_id === id && w.device_pin === name));
          if (value && map.has(value)) state().board.manual_connections.push({ board_pin: map.get(value), device_id: id, device_pin: name, route_points: [] });
          told.push(`${p.ref} ${name} is on ${value ? K.plain(chip.pins.find((q) => q.number === value).name) : "nothing"}`);
        }
      }
      const have = new Set(Object.values(k.parts).map((p) => p.ref));
      for (const l of all.filter((x) => !have.has(x.part.ref))) {
        const id = idOf(l.part, taken), made = deviceOf(l, id);
        state().board.external_devices.push(made.device); fresh.push(id);
        k.parts[id] = { ref: l.part.ref, pins: made.pins };
        for (const [name, number] of Object.entries(made.at)) { k.base[`${id}|${name}`] = number; if (number && map.has(number)) state().board.manual_connections.push({ board_pin: map.get(number), device_id: id, device_pin: name, route_points: [] }); }
        told.push(`${l.part.ref} is new`);
      }
    }, fresh);
    newer = false; show();
    B().say(told.length ? `From KiCad: ${told.slice(0, 4).join(", ")}${told.length > 4 ? ` and ${told.length - 4} more` : ""}` : "KiCad has nothing new for this drawing.", "ok");
  }

  // ── the page ─────────────────────────────────────────────────────────────
  function show() {
    const button = $("bbKicad"), k = link();
    let text = "KiCad", title = "Read a KiCad project into the board builder, and write changes back into it";
    if (k) {
      let n = 0;
      if (source?.root === k.root) try { n = changes().length; } catch (error) { trouble = error.message; }
      text = `KiCad: ${trouble ? "cannot follow" : newer ? "changed there" : n ? `${n} to write` : short(k.root)}`;
      title = `${k.root}\n${trouble || newer ? trouble || "KiCad has changed the files: click to read them again" : n ? "Changes that the schematic does not have yet" : "The schematic and this drawing are the same"}`;
    }
    if (button.textContent !== text) button.textContent = text;
    button.title = title; button.classList.toggle("to-do", /to write|changed there/.test(text));
  }
  function fail(error) { const box = document.querySelector("dialog[open] .bb-kicad-error"); if (box) box.textContent = error.message; else B().say(error.message, "error"); }
  async function work(what) { if (busy) return; busy = true; document.querySelectorAll(".bb-kicad-error").forEach((e) => { e.textContent = ""; }); try { await what(); } catch (error) { fail(error); } finally { busy = false; show(); } }

  async function readPath() {
    const path = $("bbKicadPath").value.trim().replace(/\.kicad_(pro|pcb|prl)$/i, ".kicad_sch");
    if (!path) return;
    $("bbKicadChoice").hidden = true; $("bbKicadOpen").disabled = true;
    if (/\.sch$/i.test(path)) throw new Error("This is a schematic of KiCad 5 or older: open it in KiCad and save it, then choose the .kicad_sch file.");
    source = await fetchAll(path);
    $("bbKicadPath").value = path;
    const chips = K.chips(source.design);
    if (!chips.length) throw new Error("No microcontroller was found in this schematic.");
    $("bbKicadChip").innerHTML = chips.map((c) => `<option value="${esc(c.ref)}">${esc(c.ref)}  ${esc(/\w/.test(c.value) ? c.value : c.lib.split(":").pop())} (${c.pins} pins)</option>`).join("");
    choices();
    $("bbKicadChoice").hidden = false; $("bbKicadOpen").disabled = false;
  }
  function choices() {
    const ref = $("bbKicadChip").value, part = source.design.parts.get(ref), found = packages(part), n = K.links(source.design, ref).length;
    $("bbKicadPackage").innerHTML = found.map((b) => `<option value="${esc(b.id)}">${esc(b.name)} ${esc(b.package)}, ${b.pin_count} pins</option>`).join("") + '<option value="symbol">The symbol\'s own pins (no package is known, or none fits)</option>';
    $("bbKicadFound").textContent = `${source.design.parts.size} parts on ${source.design.pages.length} sheet${source.design.pages.length > 1 ? "s" : ""}, ${n} of them at pins of ${ref}. Resistors and capacitors stay in KiCad only.`;
  }
  function openDialog() { $("bbKicadNew").showModal(); $("bbKicadPath").focus(); }
  async function click() {
    const k = link(); trouble = "";
    if (!k) return openDialog();
    if (source?.root !== k.root) source = await fetchAll(k.root);
    if (newer) await again();
    const list = changes();
    $("bbKicadName").textContent = k.root;
    $("bbKicadChanges").innerHTML = list.map((c) => `<li>${esc(c.text)}</li>`).join("") || "<li>Nothing: the schematic and this drawing are the same.</li>";
    $("bbKicadWrite").disabled = !list.length;
    $("bbKicadDo").showModal();
  }
  /** Did KiCad save? Looked at every three seconds while a project is linked. */
  async function look(now = false) {
    const k = link();
    if (!k) { if ($("bbKicad").textContent !== "KiCad") show(); return; }
    if (!now && (Date.now() - looked < 3000 || state().drag || document.querySelector("dialog[open]"))) return;
    looked = Date.now(); trouble = "";
    if (source?.root !== k.root) source = await fetchAll(k.root);
    const { stamps } = await ask("/api/kicad/stamps", { paths: Object.keys(source.files) });
    if (Object.entries(stamps).some(([path, stamp]) => stamp !== source.files[path].stamp)) source = await fetchAll(k.root);
    newer = news();
    if (newer && (now || !changes().length)) await again();                 // with changes on both sides the user says when
    show();
  }
  document.addEventListener("DOMContentLoaded", () => {
    const on = (id, f) => $(id).addEventListener("click", () => work(f));
    on("bbKicad", click); on("bbKicadRead", readPath); on("bbKicadWrite", () => write());
    on("bbKicadBrowse", async () => {
      const got = await ask("/api/path-dialog", { dialog_kind: "open-file", title: "KiCad project or schematic", initial_path: $("bbKicadPath").value.trim(), filetypes: [{ name: "KiCad", patterns: ["*.kicad_pro", "*.kicad_sch"] }] });
      if (!got.cancelled && got.path) { $("bbKicadPath").value = got.path; await readPath(); }
    });
    on("bbKicadOpen", async () => { const ref = $("bbKicadChip").value, choice = $("bbKicadPackage").value; $("bbKicadNew").close(); if (await B().sure()) await bring(ref, choice); });
    on("bbKicadAgain", async () => { $("bbKicadDo").close(); await again(); });
    on("bbKicadOther", async () => { $("bbKicadDo").close(); openDialog(); });
    on("bbKicadUnlink", async () => { delete state().board.builder.kicad; $("bbKicadDo").close(); B().touch(); });
    $("bbKicadChip").addEventListener("change", choices);
    $("bbKicadPath").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); work(readPath); } });
    setInterval(() => { if (!busy) work(() => look().catch((error) => { trouble = error.message; })); }, 1000);
  });
  window.KicadLink = { bring, changes, write, again, look, get source() { return source; } };
})();
