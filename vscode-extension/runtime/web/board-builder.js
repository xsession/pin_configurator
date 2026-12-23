// The board builder: the chip in the middle, parts around it, wires between their pins. What is drawn is the same board
// JSON as before (external_devices, mcu_modules, manual_connections). It is the same board as in Pins: every change here
// sets the pin functions there (push), and what is changed there comes back (pull). The drawing is saved in the project
// file (document/load), which the embeddyn Lab keeps in step with its own board (host-link.js).
// main.js keeps the library of parts, the board format (normalizeBoardEditorBoard) and the saved boards.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KEPT = "zpincfg_board_builder", FRAMED = window.parent !== window, PITCH = 24, PAD = 34, ROW = 22, HEAD = 42, CARD = 190;
  const BUSES = { i2c: ["VCC", "GND", "SDA", "SCL"], spi: ["VCC", "GND", "SCK", "MOSI", "MISO", "CS"], uart: ["VCC", "GND", "TX", "RX"], can: ["VCC", "GND", "CAN_TX", "CAN_RX"], "": ["VCC", "GND", "OUT"] };
  const B = { board: null, file: "", dirty: false, sel: null, start: null, view: { x: 0, y: 0, k: 1 }, fitted: true, undo: [], redo: [], kind: "all", find: "", hover: null, drag: null };

  // ── what pins and signals mean ───────────────────────────────────────────
  const bare = (name) => String(name || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
  function power(name) {
    const n = String(name || "").trim();
    if (/^([adp]|pg|sg)?gnd|^v(ss|ee)|^(ep|epad|0v)$/i.test(n)) return "GND";
    if (/^[adp]?v(cc|dd|in|bat|bus|io|ref|s|sys)|^\+?\d(v\d?|\.\dv?)|^\+?\d\dv/i.test(n)) return "power";
    return /^(nc|n\/c|dnc)$/i.test(n) ? "nc" : "";
  }
  function family(device) {
    const bus = String(device.bus || "").toLowerCase();
    if (/^i\d?[c2]/.test(bus)) return "i2c";
    if (/spi/.test(bus)) return "spi";
    if (/u[s]?art/.test(bus)) return "uart";
    if (/can/.test(bus)) return "can";
    if (device.bus_family) return device.bus_family;
    const have = new Set(device.pins.map(bare));
    if (have.has("sda") && have.has("scl")) return "i2c";
    if (have.has("mosi") || have.has("sck") || have.has("sclk")) return "spi";
    if (have.has("cantx")) return "can";
    return have.has("tx") || have.has("txd") ? "uart" : "";
  }
  const OF_FAMILY = { i2c: /^i2c/, spi: /^(spi|qspi|quadspi|ssp)/, uart: /^(lp)?(uart|usart)/, can: /^(fd|m)?can/ };
  const buses = (name) => (B.board.peripherals || []).filter((p) => OF_FAMILY[name]?.test(p.name)).map((p) => p.name);
  const COMMON = { i2c: ["sda", "scl"], spi: ["sck", "sclk", "clk", "mosi", "miso", "copi", "cipo", "pico", "poci"], uart: ["tx", "rx", "txd", "rxd"], can: ["tx", "rx"] };

  /** The names the chip may have for what a pin of a part is called. The TX of a part goes to the RX of the chip. */
  function wanted(device, pin) {
    let signal = bare(pin).replace(/^(i2c|spi|uart|usart|can)\d*(?=[a-z])/, "");
    const fam = family(device);
    if (fam === "i2c" && ["sdi", "sck", "sclk", "clk"].includes(signal)) signal = signal === "sdi" ? "sda" : "scl";
    if (fam === "spi") signal = { sdi: "mosi", din: "mosi", sda: "mosi", sdo: "miso", dout: "miso", scl: "sck", clk: "sck", csb: "cs", csn: "cs", ncs: "cs", ce: "ce" }[signal] || signal;
    if (fam === "uart") signal = { ro: "rx", di: "tx",  tx: "rx", txd: "rx", rx: "tx", rxd: "tx" }[signal] || signal;
    return signalAliasTokens(signal);
  }
  const ofBus = (device, pin) => wanted(device, pin).some((s) => (COMMON[family(device)] || []).includes(s));
  const isGpio = (af) => /^(gpio|pio|sio|port)/i.test(af.peripheral || "") || /^gpio/i.test(af.name || "");
  const debugPin = (pin) => pin.kind === "special" || /swd|swclk|nrst|^boot/i.test(pin.name) || (pin.alt_functions || []).some((a) => /swdio|swclk|swdclk|swo?clk|jtms|jtck/i.test(`${a.name} ${a.peripheral}`));
  const chipPin = (number) => B.pins.get(Number(number));
  const isSelect = (name) => /^(cs|csn|ce|nss|ss|ncs)$/.test(bare(name));
  const analog = (name) => /^(analog|ao|adc)/i.test(name);
  // most STM32 files do not list the ADC inputs: then those pins count that have one in all families
  const listsAdc = () => B.board.pins.some((p) => p.alt_functions?.some((a) => /^adc/i.test(a.peripheral || "")));
  // the crystals' pins, and the three of the STM32 backup supply that can drive next to nothing
  const crystal = (pin) => /osc|xtal|xin|xout|lfx|hfx/i.test(pin.name) || (/^STM32/i.test(B.board.soc) && /^(PC1[345]|PH[01])\b/.test(pin.name));
  /** The function that the chip's pin needs for this wire, or undefined when it cannot do it. */
  function functionFor(pin, device, name, bus = device.bus) {
    const all = pin?.alt_functions || [], tokens = wanted(device, name), set = pinStates?.[pin?.number]?.af;
    if (/^pwm/i.test(name)) return (/^(tim|pwm|ta|tb)/.test(set?.peripheral || "") && set) || all.find((a) => /^(tim|pwm)/.test(a.peripheral || "") && /^(ch\d|out|ccp?\d|[ab])$/.test(bare(a.signal))) || all.find(isGpio);
    if (analog(name)) return all.find((a) => /^adc/i.test(a.peripheral || "")) || (listsAdc() || (/^STM32/i.test(B.board.soc) && !/^(PA[0-7]|PB[01]|PC[0-5])\b/.test(pin?.name)) ? undefined : all.find(isGpio));
    // several parts share an SPI, each with a chip select of its own: a plain output, unless Pins has the hardware's there
    if (isSelect(name) && family(device) === "spi" && !(set && set.peripheral === bus && tokens.includes(bare(set.signal)))) return all.find(isGpio);
    const own = all.find((a) => a.peripheral === bus && tokens.includes(bare(a.signal)));
    return own || (ofBus(device, name) ? undefined : all.find(isGpio));
  }

  // ── the board and its history ────────────────────────────────────────────
  const devices = () => [...(B.board?.mcu_modules || []), ...(B.board?.external_devices || [])];
  const device = (id) => devices().find((d) => d.id === id);
  const wires = () => B.board.manual_connections;
  const wiresOf = (id, pin) => wires().filter((w) => w.device_id === id && (pin === undefined || w.device_pin === pin));
  /** The schematic has all parts at this pin on one net: a header beside a button, both sides of a USB plug. */
  const oneNet = (w) => { const base = B.board.builder?.kicad?.base, on = (x) => base?.[`${x.device_id}|${x.device_pin}`]; return Boolean(on(w)) && wiresAt(w.board_pin).every((x) => on(x) === on(w)); };
  const wiresAt = (number) => wires().filter((w) => Number(w.board_pin) === Number(number));
  const about = () => (B.board.builder ||= { name: B.board.board, base: "", wired: [] });
  const copy = () => ({ ...B.board, builder: structuredClone(B.board.builder), external_devices: structuredClone(B.board.external_devices), mcu_modules: structuredClone(B.board.mcu_modules), manual_connections: structuredClone(B.board.manual_connections) });

  function say(text, tone = "") { const s = $("boardEditorStatus"); s.textContent = text; s.className = `bb-status ${tone}`; }

  /** One step that can be undone. ``change`` gets the board; what it returns is told. */
  function step(change) {
    const before = copy();
    const told = change(B.board);
    if (told === false) return;
    B.undo.push(before); if (B.undo.length > 100) B.undo.shift();
    B.redo = [];
    changed();
    if (typeof told === "string") say(told, "ok");
  }
  function changed() { B.dirty = true; keep(); push(); render(); }
  function history(from, to) {
    if (!B[from].length) return;
    const { wired, names, board, synced, kicad } = about();     // what Pins has from here, what the Lab and KiCad know are facts, not steps
    B[to].push(copy()); B.board = B[from].pop(); Object.assign(about(), { wired, names, board, synced, ...(kicad ? { kicad } : {}) }); index(); B.start = null;
    if (B.sel && !exists(B.sel)) B.sel = null;
    changed(); say(from === "undo" ? "Undone." : "Done again.");
  }
  const exists = (s) => (s.type === "device" ? device(s.id) : s.type === "wire" ? wires()[s.id] : true);
  function keep() {
    clearTimeout(B.later);
    B.later = setTimeout(() => { try { localStorage.setItem(KEPT, JSON.stringify({ board: B.board, file: B.file, dirty: B.dirty })); } catch { /* too large or switched off: the file on the server is what counts */ } }, 300);
  }
  function index() { B.pins = new Map((B.board?.pins || []).map((p) => [Number(p.number), p])); }

  /** Shows another board, here and in Pins. */
  async function open(board, { file = "", dirty = false, name, base } = {}) {
    take(board, { file, dirty, name, base });
    B.pinsBoard = null;                                  // Pins has the board of before
    await toChip();
    push();
    keep(); render(); fit();
  }
  function take(board, { file = "", dirty = false, name, base } = {}) {
    const places = new Map([...(board.mcu_modules || []), ...(board.external_devices || [])].map((d) => [d.id, d]));
    B.board = normalizeBoardEditorBoard(board);
    const b = about();
    if (name) b.name = name;
    if (base !== undefined) b.base = base;
    index();
    Object.assign(B, { file, dirty, sel: null, start: null, undo: [], redo: [], fitted: true });
    // boards of the older editor have the chip at (360, 420) and no place for some parts: laid out anew
    if (!b.v || devices().some((d) => !Number.isFinite(places.get(d.id)?.x))) arrange(B.board);
    b.v = 2;
  }

  // ── where everything lies ────────────────────────────────────────────────
  function chipLayout() {
    const sides = { left: [], bottom: [], right: [], top: [] }, all = B.board.pins;
    const grid = isBgaPackage(B.board.package) || all.some((p) => !sides[p.side]);
    if (grid) {                                          // balls lie under the chip: shown as a symbol, its pins around it
      const order = [...all].sort((a, b) => String(a.name).localeCompare(String(b.name), undefined, { numeric: true })), quarter = Math.ceil(order.length / 4);
      order.forEach((p, i) => sides[["left", "bottom", "right", "top"][Math.min(3, Math.floor(i / quarter))]].push(p));
    } else all.forEach((p) => sides[p.side].push(p));
    const tall = Math.max(sides.left.length, sides.right.length, 4), wide = Math.max(sides.top.length, sides.bottom.length, 6);
    const w = Math.max(190, wide * PITCH + 24), h = Math.max(130, tall * PITCH + 24), x = -w / 2, y = -h / 2, pins = new Map();
    const put = (p, side, px, py, pw, ph) => pins.set(Number(p.number), { p, side, x: px, y: py, w: pw, h: ph, ax: side === "left" ? px : side === "right" ? px + pw : px + pw / 2, ay: side === "top" ? py : side === "bottom" ? py + ph : py + ph / 2 });
    sides.left.forEach((p, i) => put(p, "left", x - PAD, y + 15 + i * PITCH, PAD, 18));
    sides.right.forEach((p, i) => put(p, "right", x + w, y + h - 33 - i * PITCH, PAD, 18));
    sides.bottom.forEach((p, i) => put(p, "bottom", x + 15 + i * PITCH, y + h, 18, PAD));
    sides.top.forEach((p, i) => put(p, "top", x + w - 33 - i * PITCH, y - PAD, 18, PAD));
    return { x, y, w, h, pins, grid };
  }
  /** Pins that carry signals first; what is only fed comes last. */
  function rows(d) {
    const names = [...new Set(d.pins)];
    return [...names.filter((n) => !power(n)), ...names.filter((n) => power(n))];
  }
  function cardLayout(d) {
    const names = rows(d), two = names.length > 14, lines = two ? Math.ceil(names.length / 2) : names.length, w = two ? CARD + 70 : CARD;
    const side = d.x + w / 2 < 0 ? "right" : "left", pins = new Map();
    names.forEach((name, i) => {
      const at = two ? (i < lines ? "left" : "right") : side, y = d.y + HEAD + (two ? i % lines : i) * ROW;
      pins.set(name, { name, side: at, y, ax: at === "left" ? d.x : d.x + w, ay: y + ROW / 2, x: two && at === "right" ? d.x + w / 2 : d.x, w: two ? w / 2 : w });
    });
    return { d, x: d.x, y: d.y, w, h: HEAD + lines * ROW + 8, pins };
  }

  /** Parts go to the side of the chip where their wires are, one below the other. */
  function arrange(board) {
    const chip = chipLayout(), groups = { left: [], right: [], top: [], bottom: [] };
    const all = [...board.mcu_modules, ...board.external_devices];
    for (const d of all) {
      const at = board.manual_connections.filter((w) => w.device_id === d.id).map((w) => chip.pins.get(Number(w.board_pin))).filter(Boolean);
      const count = {}; at.forEach((p) => { count[p.side] = (count[p.side] || 0) + 1; });
      let side = Object.keys(count).sort((a, b) => count[b] - count[a])[0];
      if (!side) side = groups.right.length <= groups.left.length ? "right" : "left";
      const mean = (key) => at.filter((p) => p.side === side).reduce((s, p) => s + p[key], 0) / (count[side] || 1);
      groups[side].push({ d, card: cardLayout(d), at: at.length ? mean(side === "left" || side === "right" ? "ay" : "ax") : 0 });
    }
    const room = 40 + PAD + 70 + Math.min(16, board.manual_connections.length) * 7;
    for (const side of ["left", "right"]) {
      const list = groups[side].sort((a, b) => a.at - b.at), total = list.reduce((s, g) => s + g.card.h + 26, -26);
      let y = -total / 2;
      for (const g of list) { g.d.x = side === "left" ? chip.x - room - g.card.w : chip.x + chip.w + room; g.d.y = Math.round(y); y += g.card.h + 26; }
    }
    for (const side of ["top", "bottom"]) {
      const list = groups[side].sort((a, b) => a.at - b.at), total = list.reduce((s, g) => s + g.card.w + 40, -40);
      let x = -total / 2;
      // a row that is wider than the space between the columns goes past their ends
      const beside = [...groups.left, ...groups.right].filter((g) => g.d.x < total / 2 + 26 && g.d.x + g.card.w > -total / 2 - 26);
      const above = Math.min(chip.y - room, ...beside.map((g) => g.d.y - 26)), below = Math.max(chip.y + chip.h + room, ...beside.map((g) => g.d.y + g.card.h + 26));
      for (const g of list) { g.d.x = Math.round(x); g.d.y = side === "top" ? above - g.card.h : below; x += g.card.w + 40; }
    }
    board.manual_connections.forEach((w) => { w.route_points = []; });
  }

  // ── wires ────────────────────────────────────────────────────────────────
  const OUT = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };
  const tidy = (points) => points.filter((p, i) => { const a = points[i - 1], b = points[i + 1]; return !i || !b || !((Math.abs(a.x - p.x) < .1 && Math.abs(b.x - p.x) < .1) || (Math.abs(a.y - p.y) < .1 && Math.abs(b.y - p.y) < .1)); });
  function route(from, to, lane, boxes) {
    const [ax, ay] = OUT[from.side], [bx, by] = OUT[to.side], gap = 62 + lane * 7;
    const s = { x: from.ax + ax * gap, y: from.ay + ay * gap }, e = { x: to.ax + bx * (12 + lane * 3), y: to.ay + by * (12 + lane * 3) };
    const tries = [[{ x: s.x, y: e.y }], [{ x: e.x, y: s.y }]];
    for (const b of boxes) {
      for (const x of [b.x - 16 - lane * 6, b.x + b.w + 16 + lane * 6]) tries.push([{ x, y: s.y }, { x, y: e.y }]);
      for (const y of [b.y - 16 - lane * 6, b.y + b.h + 16 + lane * 6]) tries.push([{ x: s.x, y }, { x: e.x, y }]);
    }
    let best, least = Infinity;
    for (const mid of tries) {
      const line = [s, ...mid, e]; let cost = mid.length * 25;
      for (let i = 1; i < line.length; i++) {
        const p = line[i - 1], q = line[i], x1 = Math.min(p.x, q.x), x2 = Math.max(p.x, q.x), y1 = Math.min(p.y, q.y), y2 = Math.max(p.y, q.y);
        cost += x2 - x1 + y2 - y1;
        for (const b of boxes) if (x2 > b.x && x1 < b.x + b.w && y2 > b.y && y1 < b.y + b.h) cost += 4000;
      }
      if (cost < least) { least = cost; best = line; }
    }
    return tidy([{ x: from.ax, y: from.ay }, ...best, { x: to.ax, y: to.ay }]);
  }
  function wireLayouts(chip, cards) {
    const edge = PAD + 56;                               // the names of the pins too
    const boxes = [{ x: chip.x - edge, y: chip.y - edge, w: chip.w + 2 * edge, h: chip.h + 2 * edge }, ...cards.map((c) => ({ x: c.x - 4, y: c.y - 4, w: c.w + 8, h: c.h + 8 }))];
    const list = wires().map((w, i) => ({ w, i, from: chip.pins.get(Number(w.board_pin)), to: cards.find((c) => c.d.id === w.device_id)?.pins.get(w.device_pin) })).filter((l) => l.from && l.to);
    // neighbours keep their order: of those that go up the lowest turns last, of those that go down the highest
    const groups = {};
    for (const l of list) {
      const flat = l.from.side === "left" || l.from.side === "right", way = flat ? l.to.ay - l.from.ay : l.to.ax - l.from.ax;
      l.at = (flat ? l.from.ay : l.from.ax) * (way < 0 ? 1 : -1);
      (groups[`${l.from.side}${way < 0}`] ||= []).push(l);
    }
    for (const g of Object.values(groups)) g.sort((a, b) => a.at - b.at).forEach((l, n) => { l.lane = n % 14; });
    for (const l of list) l.points = l.w.route_points?.length ? [{ x: l.from.ax, y: l.from.ay }, ...l.w.route_points, { x: l.to.ax, y: l.to.ay }] : route(l.from, l.to, l.lane, boxes);
    return list;
  }

  // ── is it right? ─────────────────────────────────────────────────────────
  function problems() {
    const out = [], seen = new Map();
    const say_ = (level, text, sel) => out.push({ level, text, sel });
    wires().forEach((w, i) => {
      const d = device(w.device_id), pin = chipPin(w.board_pin), sel = { type: "wire", id: i };
      if (!d || !pin) return void say_("error", `A wire leads to ${d ? `pin ${w.board_pin}, which the chip` : `${w.device_id}, which the board`} does not have`, sel);
      const kind = power(w.device_pin);
      if (kind === "GND" ? pin.kind !== "ground" && !power(pin.name) : kind === "power" && pin.kind === "ground") say_("error", `${d.display} ${w.device_pin} is on ${pin.name}`, sel);
      if (kind) return;
      if (pin.kind === "power" || pin.kind === "ground") return void say_("error", `${d.display} ${w.device_pin} is on ${pin.name}, a supply pin`, sel);
      const af = functionFor(pin, d, w.device_pin);
      if (!af) say_("error", `${pin.name} cannot be ${w.device_pin}${d.bus ? ` of ${d.bus.toUpperCase()}` : ""} (${d.display})`, sel);
      if (analog(w.device_pin) && isGpio(af || {})) say_("warning", `${pin.name}: the chip file lists no ADC inputs, check in the data sheet that it has one (${d.display})`, sel);
      if (debugPin(pin)) say_("warning", `${pin.name} is needed for debugging or start-up (${d.display} ${w.device_pin})`, sel);
      const key = Number(w.board_pin), signal = af && ofBus(d, w.device_pin) ? `${af.peripheral}.${bare(af.signal)}` : `${d.id}.${w.device_pin}`;
      if (seen.has(key) && seen.get(key) !== signal && !oneNet(w)) say_("error", `${pin.name} has two different signals`, sel);
      else if (seen.has(key) && family(d) === "uart") say_("warning", `${pin.name}: two parts on one serial line`, sel);
      seen.set(key, signal);
    });
    const addresses = new Map();
    for (const d of devices()) {
      const sel = { type: "device", id: d.id }, open_ = rows(d).filter((n) => !power(n) && !wiresOf(d.id, n).length);
      const must = open_.filter((n) => ofBus(d, n));
      if (must.length) say_("warning", `${d.display}: ${must.join(", ")} not connected`, sel);
      if (family(d) !== "i2c") continue;
      const address = Number(d.address);
      if (d.address && !(address > 0 && address < 0x80)) say_("error", `${d.display}: ${d.address} is no I2C address`, sel);
      else if (d.address) {
        const key = `${d.bus}@${address}`;
        if (addresses.has(key)) say_("error", `${d.display} and ${addresses.get(key)} have the same address ${d.address} on ${String(d.bus).toUpperCase()}`, sel); else addresses.set(key, d.display);
      }
    }
    return out.sort((a, b) => a.level.localeCompare(b.level));
  }

  // ── drawing ──────────────────────────────────────────────────────────────
  const NS = "http://www.w3.org/2000/svg";
  function sceneOf() { const chip = chipLayout(), cards = devices().map(cardLayout); return { chip, cards, lines: wireLayouts(chip, cards) }; }
  /** The pins of the chip that fit the pin a wire is being drawn from. */
  function fitting() {
    const s = B.start;
    if (!s || s.type !== "device") return null;
    const d = device(s.id), kind = power(s.pin);
    if (!d) return null;
    const ok = (p) => (kind === "GND" ? p.kind === "ground" : kind ? p.kind === "power" : functionFor(p, d, s.pin) || (ofBus(d, s.pin) && !wiresOf(d.id).some((w) => ofBus(d, w.device_pin)) && buses(family(d)).some((b) => functionFor(p, d, s.pin, b))));
    return new Set(B.board.pins.filter(ok).map((p) => Number(p.number)));
  }
  const NAME = (name, side, p) => {
    const cx = p.x + p.w / 2, cy = p.y + p.h / 2;
    return side === "left" ? `<text x="${p.x - 5}" y="${cy + 4}" text-anchor="end"` : side === "right" ? `<text x="${p.x + p.w + 5}" y="${cy + 4}"`
      : side === "top" ? `<text transform="translate(${cx + 4} ${p.y - 5}) rotate(-90)"` : `<text transform="translate(${cx + 4} ${p.y + p.h + 5}) rotate(-90)" text-anchor="end"`;
  };
  function draw() {
    const svg = $("bbCanvas");
    if (!B.board) { svg.innerHTML = ""; return; }
    const { chip, cards, lines } = B.scene = sceneOf(), fits = fitting(), out = [], bad = new Set(B.problems.filter((p) => p.level === "error" && p.sel?.type === "wire").map((p) => p.sel.id));
    const chosen = (type, id) => B.sel?.type === type && String(B.sel.id) === String(id);
    const lit = (l) => chosen("wire", l.i) || chosen("device", l.w.device_id) || chosen("pin", l.w.board_pin);
    const color = (l) => (power(l.w.device_pin) ? "power" : family(device(l.w.device_id)) && ofBus(device(l.w.device_id), l.w.device_pin) ? family(device(l.w.device_id)) : "gpio");
    for (const l of [...lines].sort((a, b) => lit(a) - lit(b))) {
      const path = l.points.map((p, i) => `${i ? "L" : "M"}${p.x} ${p.y}`).join("");
      const d = device(l.w.device_id), t = `${chipPin(l.w.board_pin).name} – ${d.display} ${l.w.device_pin}`;
      out.push(`<g class="bb-wire ${color(l)}${lit(l) ? " lit" : ""}${B.sel && !lit(l) ? " dim" : ""}${bad.has(l.i) ? " bad" : ""}" data-wire="${l.i}"><title>${esc(t)}</title><path class="hit" d="${path}"/><path d="${path}"/></g>`);
      if (chosen("wire", l.i)) for (let i = 1; i < l.points.length - 2; i++) {
        const p = l.points[i], q = l.points[i + 1], level = Math.abs(p.y - q.y) < .5;
        out.push(`<rect class="bb-grip" data-grip="${l.i}" data-part="${i}" x="${(p.x + q.x) / 2 - 5}" y="${(p.y + q.y) / 2 - 5}" width="10" height="10" style="cursor:${level ? "ns" : "ew"}-resize"><title>Drag this piece of the wire</title></rect>`);
      }
    }
    out.push(`<rect class="bb-chip" data-chip="1" x="${chip.x}" y="${chip.y}" width="${chip.w}" height="${chip.h}" rx="4"/>`);
    if (!chip.grid) out.push(`<circle class="bb-one" cx="${chip.x + 14}" cy="${chip.y + 14}" r="4"/>`);
    out.push(`<text class="bb-chipname" y="-4" text-anchor="middle">${esc(B.board.soc)}</text><text class="bb-sub" y="14" text-anchor="middle">${esc(B.board.package)}${chip.grid ? " · drawn as a symbol" : ""}</text>`);
    for (const e of chip.pins.values()) {
      const n = e.p.number, at = wiresAt(n), state = B.board.pin_states?.[n], used = at.length ? " used" : state?.af ? " set" : "";
      const tip = [`${n} ${e.p.name}`, at.map((w) => `${device(w.device_id)?.display} ${w.device_pin}`).join(", ") || (state?.af ? `${state.af.name} (set in Pins)` : ""), [...new Set((e.p.alt_functions || []).map((a) => a.name))].slice(0, 14).join("  ")].filter(Boolean).join("\n");
      out.push(`<g class="bb-pin ${esc(e.p.kind || "io")}${used}${fits ? (fits.has(Number(n)) ? " fits" : " dim") : ""}${chosen("pin", n) || (B.start?.type === "pin" && Number(B.start.pin) === Number(n)) ? " chosen" : ""}" data-pin="${n}"><title>${esc(tip)}</title>`
        + `<rect x="${e.x}" y="${e.y}" width="${e.w}" height="${e.h}" rx="2"/><text class="num" x="${e.x + e.w / 2}" y="${e.y + e.h / 2 + 3.5}" text-anchor="middle"${e.side === "top" || e.side === "bottom" ? ` transform="rotate(-90 ${e.x + e.w / 2} ${e.y + e.h / 2})"` : ""}>${n}</text>${NAME(e.p.name, e.side, e)} class="name">${esc(e.p.name)}</text></g>`);
    }
    for (const c of cards) {
      const d = c.d, warn = B.problems.find((p) => p.sel?.type === "device" && p.sel.id === d.id || p.sel?.type === "wire" && wires()[p.sel.id]?.device_id === d.id);
      const sub = [d.bus ? d.bus.toUpperCase() : d.category, d.address].filter(Boolean).join(" · ");
      out.push(`<g class="bb-card${chosen("device", d.id) ? " chosen" : ""}" data-device="${esc(d.id)}"><rect class="body" x="${c.x}" y="${c.y}" width="${c.w}" height="${c.h}" rx="4"/>`
        + `<text class="title" x="${c.x + 10}" y="${c.y + 17}">${esc(d.display.length > 24 ? `${d.display.slice(0, 23)}…` : d.display)}</text><text class="bb-sub" x="${c.x + 10}" y="${c.y + 32}">${esc(sub)}</text>`
        + (warn ? `<circle class="bb-warn ${warn.level}" cx="${c.x + c.w - 12}" cy="${c.y + 13}" r="4"><title>${esc(warn.text)}</title></circle>` : ""));
      for (const p of c.pins.values()) {
        const kind = power(p.name), on = wiresOf(d.id, p.name), chosenPin = B.start?.type === "device" && B.start.id === d.id && B.start.pin === p.name;
        const to = on.map((w) => chipPin(w.board_pin)?.name).join(", ") || (kind === "GND" ? "⏚" : kind === "power" ? "supply" : kind);
        const left = p.side === "left";
        out.push(`<g class="bb-dpin ${kind ? "fed" : ""}${on.length ? " used" : ""}${chosenPin ? " chosen" : ""}" data-dpin="${esc(p.name)}"><rect x="${p.x + 1}" y="${p.y}" width="${p.w - 2}" height="${ROW}"/><circle cx="${p.ax}" cy="${p.ay}" r="4.5"/>`
          + `<text x="${left ? p.x + 12 : p.x + p.w - 12}" y="${p.ay + 4}" text-anchor="${left ? "start" : "end"}">${esc(p.name)}</text><text class="to" x="${left ? p.x + p.w - 8 : p.x + 8}" y="${p.ay + 4}" text-anchor="${left ? "end" : "start"}">${esc(to)}</text></g>`);
      }
      out.push("</g>");
    }
    out.push('<path id="bbRubber" class="bb-rubber" d=""/>');
    svg.innerHTML = `<g id="bbScene">${out.join("")}</g>`;
    look();
  }
  function look() {
    $("bbScene")?.setAttribute("transform", `translate(${B.view.x} ${B.view.y}) scale(${B.view.k})`);
    $("boardEditorZoomLevel").textContent = `${Math.round(B.view.k * 100)}%`;
  }
  function fit() {
    const svg = $("bbCanvas"), box = svg.getBoundingClientRect();
    B.fitted = true;
    if (!B.scene || box.width < 50) return;
    const { chip, cards, lines } = B.scene;
    const xs = [chip.x - 110, chip.x + chip.w + 110, ...cards.flatMap((c) => [c.x, c.x + c.w]), ...lines.flatMap((l) => l.points.map((p) => p.x))], ys = [chip.y - 110, chip.y + chip.h + 110, ...cards.flatMap((c) => [c.y, c.y + c.h]), ...lines.flatMap((l) => l.points.map((p) => p.y))];
    const x1 = Math.min(...xs), x2 = Math.max(...xs), y1 = Math.min(...ys), y2 = Math.max(...ys);
    const k = Math.min(1.4, (box.width - 32) / (x2 - x1), (box.height - 32) / (y2 - y1));
    B.view = { k, x: box.width / 2 - k * (x1 + x2) / 2, y: box.height / 2 - k * (y1 + y2) / 2 };
    look();
  }
  function zoom(factor, cx, cy) {
    const box = $("bbCanvas").getBoundingClientRect(), v = B.view, k = Math.max(.1, Math.min(4, v.k * factor)), x = cx ?? box.width / 2, y = cy ?? box.height / 2;
    B.view = { k, x: x - (x - v.x) * k / v.k, y: y - (y - v.y) * k / v.k }; B.fitted = false; look();
  }
  function at(event) { const box = $("bbCanvas").getBoundingClientRect(); return { x: (event.clientX - box.left - B.view.x) / B.view.k, y: (event.clientY - box.top - B.view.y) / B.view.k }; }

  function render() {
    if (!B.board) return;
    B.problems = problems();
    draw(); inspector(); bar();
    const editor = $("boardEditorJson");
    if (!editor.hidden && document.activeElement !== editor) editor.value = `${JSON.stringify(B.board, null, 2)}\n`;
  }
  function bar() {
    const name = $("bbName");
    if (document.activeElement !== name) name.value = about().name;
    $("bbDirty").hidden = !B.dirty;
    $("bbUndo").disabled = !B.undo.length; $("bbRedo").disabled = !B.redo.length;
    const errors = B.problems.filter((p) => p.level === "error").length, other = B.problems.length - errors, chip = $("bbProblems");
    chip.className = `bb-problems ${errors ? "error" : other ? "warning" : "ok"}`;
    chip.textContent = errors || other ? [errors && `${errors} error${errors > 1 ? "s" : ""}`, other && `${other} to look at`].filter(Boolean).join(", ") : devices().length ? "No problems" : "";
  }

  // ── the panel on the right ───────────────────────────────────────────────
  const field = (label, key, value, more = "") => `<label class="bb-field"><span>${label}</span><input data-set="${key}" value="${esc(value)}" ${more}></label>`;
  function inspector() {
    const box = $("bbInspector");
    if (box.contains(document.activeElement) && document.activeElement.matches("input, textarea") && B.typing) return;
    const s = B.sel;
    if (s?.type === "device") box.innerHTML = devicePanel(device(s.id));
    else if (s?.type === "wire") box.innerHTML = wirePanel(wires()[s.id]);
    else if (s?.type === "pin") box.innerHTML = pinPanel(chipPin(s.id));
    else box.innerHTML = boardPanel();
  }
  function devicePanel(d) {
    const fam = family(d), list = buses(fam);
    const line = (name) => {
      const on = wiresOf(d.id, name), kind = power(name);
      const options = kind ? B.board.pins.filter((p) => (kind === "GND" ? p.kind === "ground" : p.kind === "power")) : B.board.pins.filter((p) => p.kind !== "power" && p.kind !== "ground" && functionFor(p, d, name));
      const now = on[0] ? Number(on[0].board_pin) : 0;
      if (now && !options.some((p) => Number(p.number) === now)) options.unshift(chipPin(now));
      return `<div class="bb-line"><input data-pinname="${esc(name)}" value="${esc(name)}" aria-label="Name of the pin ${esc(name)}"><select data-wireto="${esc(name)}" aria-label="Where ${esc(name)} is connected"><option value="">${kind === "nc" ? "not connected" : kind ? "supply net" : "–"}</option>${options.filter(Boolean).map((p) => {
        const taken = wiresAt(p.number).some((w) => !(w.device_id === d.id && w.device_pin === name));
        return `<option value="${p.number}"${Number(p.number) === now ? " selected" : ""}>${esc(p.name)} (${p.number})${taken ? " · in use" : ""}</option>`; }).join("")}</select><button type="button" data-do="drop-pin" data-pinof="${esc(name)}" title="Remove this pin" aria-label="Remove the pin ${esc(name)}">×</button></div>`;
    };
    const screen = d.category === "display";
    return `<h3>Part</h3>${field("Name", "display", d.display)}`
      + (fam && list.length ? `<label class="bb-field"><span>Bus</span><select data-set="bus">${[...new Set([...(list.includes(d.bus) ? [] : [d.bus || ""]), ...list])].map((b) => `<option value="${esc(b)}"${b === d.bus ? " selected" : ""}>${esc(b ? b.toUpperCase() : "choose")}${b && !list.includes(b) ? " (not on this chip)" : ""}</option>`).join("")}</select></label>` : "")
      + (fam === "i2c" ? field("Address", "address", d.address, 'placeholder="0x76"') : "") + field("compatible", "compatible", d.compatible, 'placeholder="vendor,part" title="The devicetree name of its driver, for Zephyr"')
      + (screen ? `<div class="bb-field"><span>Pixels</span><span class="bb-size"><input data-set="width" type="number" min="8" max="4096" value="${esc(d.width || "")}" aria-label="Width in pixels"> × <input data-set="height" type="number" min="8" max="4096" value="${esc(d.height || "")}" aria-label="Height in pixels"></span></div>
        <div class="bb-buttons"><button type="button" class="btn btn-accent" data-do="screen"${FRAMED ? "" : ' disabled title="Open the pin configurator in the embeddyn Lab (Pins workspace): its UI designer draws the screens"'}>Design the screens (LVGL)</button></div>` : "")
      + `<div class="bb-buttons"><button type="button" class="btn btn-accent" data-do="wire" title="Chooses free pins that can do it">Connect</button><button type="button" class="btn" data-do="unwire"${wiresOf(d.id).length ? "" : " disabled"}>Disconnect</button><button type="button" class="btn" data-do="double">Duplicate</button><button type="button" class="btn" data-do="delete">Delete</button></div>`
      + `<h3>Pins</h3><div class="bb-lines">${rows(d).map(line).join("")}</div><form class="bb-line" data-form="pin"><input name="pin" placeholder="another pin, e.g. INT" aria-label="Name of a new pin" spellcheck="false"><button type="submit" class="btn">Add pin</button></form>`
      + (d.notes ? `<h3>Notes</h3><p>${esc(d.notes)}</p>` : "");
  }
  function wirePanel(w) {
    const d = device(w.device_id), pin = chipPin(w.board_pin), af = d && pin && functionFor(pin, d, w.device_pin);
    const wrong = B.problems.filter((p) => p.sel?.type === "wire" && p.sel.id === B.sel.id);
    return `<h3>Wire</h3><p><b>${esc(pin?.name || w.board_pin)}</b> (pin ${esc(w.board_pin)}) – <b>${esc(d?.display || w.device_id)}</b> ${esc(w.device_pin)}</p><p>${power(w.device_pin) ? "Supply" : af ? `The chip uses it as ${esc(af.name)}.` : ""}</p>${wrong.map((p) => `<p class="bb-${p.level}">${esc(p.text)}</p>`).join("")}`
      + `<div class="bb-buttons"><button type="button" class="btn" data-do="delete">Remove the wire</button><button type="button" class="btn" data-do="straight"${w.route_points?.length ? "" : " disabled"}>Route it again</button></div>`;
  }
  function pinPanel(p) {
    const at_ = wiresAt(p.number), state = B.board.pin_states?.[p.number];
    return `<h3>Pin ${esc(p.number)}</h3><p><b>${esc(p.name)}</b> · ${esc(p.kind || "io")}${debugPin(p) ? " · debugging or start-up" : ""}</p>`
      + (at_.length ? `<div class="bb-list">${at_.map((w) => `<button type="button" data-go="wire:${wires().indexOf(w)}">${esc(device(w.device_id)?.display)} ${esc(w.device_pin)}</button>`).join("")}</div>` : `<p>${state?.af ? `${esc(state.af.name)}, set in Pins` : "Free. Drag from the pin to a pin of a part."}</p>`)
      + `<h3>What it can do</h3><p class="bb-funcs">${[...new Set((p.alt_functions || []).map((a) => a.name))].map((n) => `<span>${esc(n)}</span>`).join("") || "nothing else"}</p>`;
  }
  function boardPanel() {
    const b = B.board, used = new Set(wires().map((w) => Number(w.board_pin))).size;
    return `<h3>Board</h3><p><b>${esc(b.soc)}</b> · ${esc(b.package)} · ${b.pins.length} pins, ${used} wired</p>${field("Flash (KB)", "flash_size_kb", b.flash_size_kb, 'type="number" min="0"')}${field("RAM (KB)", "sram_size_kb", b.sram_size_kb, 'type="number" min="0"')}${field("Clock (Hz)", "clock_hz", b.clock_hz, 'type="number" min="0"')}`
      + (B.problems.length ? `<h3>To look at</h3><div class="bb-list">${B.problems.map((p, i) => `<button type="button" class="bb-${p.level}" data-problem="${i}">${esc(p.text)}</button>`).join("")}</div>` : "")
      + (devices().length ? `<h3>Parts</h3><div class="bb-list">${devices().map((d) => `<button type="button" data-go="device:${esc(d.id)}">${esc(d.display)}<small>${esc([d.bus?.toUpperCase(), `${wiresOf(d.id).length} wire${wiresOf(d.id).length === 1 ? "" : "s"}`].filter(Boolean).join(" · "))}</small></button>`).join("")}</div>`
        : `<h3>How it works</h3><p>Click a part on the left: it is placed and connected to free pins. Drag from one pin to another to wire by hand; the pins that fit light up. Pins has the same board: what you wire here is set there, and the other way round.</p>`);
  }

  // ── what one can do ──────────────────────────────────────────────────────
  function freeId(text) { const base = slugifyBoardEditorToken(text).replace(/_\d+$/, ""); let id = base, n = 2; while (device(id)) id = `${base}_${n++}`; return id; }
  function connect(d, number, name) {
    const rest = B.board.manual_connections.filter((w) => !(w.device_id === d.id && w.device_pin === name));
    rest.push({ board_pin: Number(number), device_id: d.id, device_pin: name, route_points: [] });
    B.board.manual_connections = rest;
  }

  /** Free pins for all that is not connected yet. The bus is the one where most of it fits; wires that are there stay. */
  function autoWire(d) {
    const names = rows(d).filter((n) => !power(n)), fam = family(d), open_ = names.filter((n) => !wiresOf(d.id, n).length);
    if (!open_.length) return [];
    const chip = chipLayout(), spot = (p) => chip.pins.get(Number(p.number)), wired = wiresOf(d.id).map((w) => chip.pins.get(Number(w.board_pin))).filter(Boolean);
    // near the part; one that has no place yet wants its pins beside each other
    let here = d.x || d.y ? { ax: d.x + CARD / 2, ay: d.y + 60 } : wired[0] || null;
    const far = (p) => (here ? Math.hypot(spot(p).ax - here.ax, spot(p).ay - here.ay) / 100 : 0);
    const others = (p) => wiresAt(p.number).filter((w) => w.device_id !== d.id), own = (p) => wiresAt(p.number).some((w) => w.device_id === d.id);
    const plan = (bus) => {
      if (here) return planFrom(bus);
      const [first] = open_.filter((x) => ofBus(d, x)), starts = first ? B.board.pins.filter((p) => functionFor(p, d, first, bus)) : [];
      const tried = starts.map((p) => { here = spot(p); const made = planFrom(bus); here = null; return made; }).sort((a, b) => a.cost - b.cost);
      return tried[0] || planFrom(bus);
    };
    const planFrom = (bus) => {
      const got = new Map(); let cost = 0;
      for (const n of open_.filter((x) => ofBus(d, x))) {
        let best, least = Infinity;
        for (const p of B.board.pins) {
          const af = functionFor(p, d, n, bus);
          if (!af || own(p) || [...got.values()].includes(p)) continue;
          const there = others(p), shares = there.length && fam !== "uart" && there.every((w) => { const o = device(w.device_id); return o.bus === bus && ofBus(o, w.device_pin) && functionFor(p, o, w.device_pin) === af; });
          if (there.length && !shares) continue;
          const state = B.board.pin_states?.[p.number]?.af, c = far(p) - (shares ? 1000 : 0) + (state ? (state.peripheral === bus && state.name === af.name ? -500 : 300) : 0) + (debugPin(p) ? 400 : 0);
          if (c < least) { least = c; best = p; }
        }
        if (best) { got.set(n, best); cost += least; } else cost += 5000;
      }
      return { bus, got, cost };
    };
    let bus = d.bus;
    const list = buses(fam), kept = wiresOf(d.id).some((w) => ofBus(d, w.device_pin));
    // a bus that a part of this kind is on already is shared, except a serial line
    const common = fam !== "uart" && devices().find((o) => o !== d && family(o) === fam && list.includes(o.bus) && wiresOf(o.id).length)?.bus;
    const plans = (kept && list.includes(bus) ? [bus] : list).map(plan).map((p) => ({ ...p, cost: p.cost - (p.bus === common ? 800 : 0) - (d.chose && p.bus === d.bus ? 4000 : 0) })).sort((a, b) => a.cost - b.cost);
    const got = plans[0]?.got || new Map();
    if (plans[0]) bus = plans[0].bus;
    d.bus = bus || d.bus;
    got.forEach((p, n) => connect(d, p.number, n));
    if (!here && got.size) here = spot([...got.values()][0]);
    for (const n of names.filter((x) => !ofBus(d, x) && !wiresOf(d.id, x).length)) {
      const free = B.board.pins.filter((p) => (p.kind || "io") === "io" && !debugPin(p) && !wiresAt(p.number).length && !B.board.pin_states?.[p.number]?.af && functionFor(p, d, n));
      const native = (p) => (functionFor(p, d, n)?.peripheral === d.bus ? -3 : 0) + (crystal(p) ? 50 : 0);
      const p = free.sort((a, b) => far(a) + native(a) - far(b) - native(b))[0];
      if (p) connect(d, p.number, n);
    }
    return names.filter((n) => !wiresOf(d.id, n).length);
  }

  function add(entry, where) {
    if (!B.board) return;
    step((board) => {
      const template = structuredClone(entry.device), twin = boardParts.find((p) => p.lab && p.compatible && p.compatible === template.compatible && p.bus_family === template.bus_family);
      if (twin) { template.lab ||= twin.lab; template.width ||= twin.width; template.height ||= twin.height; }      // a part of the Zephyr list that is known here
      for (const [signal] of Object.entries(template.gpio_properties || {})) if (!template.required_signals.includes(signal)) template.required_signals.push(signal);
      const fam = template.bus_family || "", signals = template.required_signals?.length ? template.required_signals : BUSES[fam] || BUSES[""];
      const known = new Set(signals.map(bare)), full = template.category === "mcu" ? signals : [...signals, ...(BUSES[fam] || BUSES[""]).filter((n) => power(n) && !known.has(bare(n)))];
      const d = normalizeBoardEditorDevice({ ...template, id: freeId(template.id || template.display), pins: full.map((n) => String(n).toUpperCase()), required_signals: signals }, 0);
      d.package_info = null;
      if (devices().length) d.address = freeAddress(d);
      Object.assign(d, where || { x: 0, y: 0 });
      delete d.wires; delete d.at;
      (entry.kind === "mcu" || template.category === "mcu" ? board.mcu_modules : board.external_devices).push(d);
      const left = autoWire(d);
      if (!where) place(d);
      B.sel = { type: "device", id: d.id }; B.start = null;
      return `${d.display} added${wiresOf(d.id).length ? ` on ${d.bus ? d.bus.toUpperCase() : "free pins"}` : ""}.${left.length ? ` No free pin for ${left.join(", ")}.` : ""}`;
    });
    if (B.fitted || !where) fit();
  }
  /** The address after the one that is taken: 0x76, 0x77. Many parts have a pin for that. */
  function freeAddress(d) { return family(d) === "i2c" && devices().some((o) => o.id !== d.id && o.address && Number(o.address) === Number(d.address) && family(o) === "i2c") ? "" : d.address; }
  /** Beside the pins it is wired to, where nothing is yet. */
  function place(d) {
    const chip = chipLayout(), pins = wiresOf(d.id).map((w) => chip.pins.get(Number(w.board_pin))), count = {};
    pins.forEach((p) => { count[p.side] = (count[p.side] || 0) + 1; });
    const side = Object.keys(count).sort((a, b) => count[b] - count[a])[0] || "right", flat = side === "left" || side === "right";
    const c = cardLayout(d), mid = pins.length ? pins.reduce((s, p) => s + (flat ? p.ay : p.ax), 0) / pins.length : 0, taken = devices().filter((o) => o !== d).map(cardLayout);
    for (let ring = 0; ring < 8; ring++) for (let n = 0; n < 24; n++) {
      const off = Math.ceil(n / 2) * 40 * (n % 2 ? 1 : -1), room = 190 + ring * (flat ? 250 : 220);
      const x = flat ? (side === "left" ? chip.x - room - c.w : chip.x + chip.w + room) : mid + off - c.w / 2, y = flat ? mid + off - c.h / 2 : side === "top" ? chip.y - room - c.h : chip.y + chip.h + room;
      if (taken.every((o) => x > o.x + o.w + 20 || x + c.w + 20 < o.x || y > o.y + o.h + 20 || y + c.h + 20 < o.y)) { d.x = Math.round(x); d.y = Math.round(y); return; }
    }
  }
  function remove() {
    const s = B.sel;
    if (s?.type === "wire") step((b) => { b.manual_connections.splice(s.id, 1); B.sel = null; return "Wire removed. Ctrl+Z brings it back."; });
    if (s?.type === "device") step((b) => {
      const name = device(s.id).display;
      b.external_devices = b.external_devices.filter((d) => d.id !== s.id); b.mcu_modules = b.mcu_modules.filter((d) => d.id !== s.id);
      b.manual_connections = b.manual_connections.filter((w) => w.device_id !== s.id); B.sel = null; return `${name} removed. Ctrl+Z brings it back.`;
    });
  }
  function double() {
    const d = B.sel?.type === "device" && device(B.sel.id);
    if (d) add({ kind: d.category, device: { ...structuredClone(d), required_signals: d.pins, bus_family: family(d) } });
  }
  function join(from, to) {
    const part = from.type === "device" ? from : to, pin = from.type === "pin" ? from : to;
    B.start = null;
    if (from.type === to.type) { render(); say(from.type === "pin" ? "A wire goes from a pin of the chip to a pin of a part." : "Parts are wired through the chip: go to one of its pins.", "error"); return; }
    step(() => {
      const d = device(part.id), p = chipPin(pin.pin), first = !wiresOf(d.id).some((w) => w.device_pin !== part.pin && ofBus(d, w.device_pin));
      if (ofBus(d, part.pin) && first && !functionFor(p, d, part.pin)) { const other = buses(family(d)).find((b) => functionFor(p, d, part.pin, b)); if (other) d.bus = other; }      // the first wire chooses the bus
      connect(d, pin.pin, part.pin);
      B.sel = { type: "wire", id: wires().length - 1 };
      return `${p.name} – ${d.display} ${part.pin}`;
    });
  }
  function run(name) {
    const s = B.sel, d = s?.type === "device" && device(s.id);
    if (name === "delete") return remove();
    if (name === "double") return double();
    if (name === "screen") {
      if (!(d?.width && d?.height)) return say("How many pixels has the display? Enter its width and height.", "error");
      return window.toLab({ part: d.id });
    }
    if (name === "wire") return d && step(() => { const left = autoWire(d); wiresOf(d.id).forEach((w) => { w.route_points = []; }); return left.length ? `No free pin for ${left.join(", ")}.` : `${d.display} is connected.`; });
    if (name === "unwire") return d && step((b) => { b.manual_connections = b.manual_connections.filter((w) => w.device_id !== d.id); return `${d.display} is disconnected.`; });
    if (name === "straight") return step(() => { wires()[s.id].route_points = []; });
    if (name === "arrange") { step((b) => { arrange(b); return "Arranged around the chip."; }); return fit(); }
    if (name === "undo") return history("undo", "redo");
    if (name === "redo") return history("redo", "undo");
    if (name === "fit") return fit();
    if (name === "clear") return step((b) => { if (!b.manual_connections.length) return false; b.manual_connections = []; B.sel = null; return "All wires removed. Ctrl+Z brings them back."; });
  }

  // ── files and the Pins page ──────────────────────────────────────────────
  async function sure() {
    const pins = window.pinsUnsaved?.() && Object.keys(pinStates).length;
    return (!pins && !(B.board && B.dirty && (devices().length || pins))) || window.askSure(`${B.board ? about().name : "This board"} has changes that are not saved.\nLeave them?`, "Leave them", true);
  }
  async function save(as = false) {
    if (!B.board) return;
    if (!as && loadedProjectExtras?.path) { await window.saveOpenProject(); return; }
    const b = about(), file = `${b.name.trim().replace(/[^\w.-]+/g, "_").replace(/^[._]+/, "") || "board"}.json`;
    if ((as || file !== B.file) && boardEditorDrafts.some((d) => d.filename.toLowerCase() === file.toLowerCase()) && !(await window.askSure(`There is already a board ${file.replace(/\.json$/, "")}.\nReplace it?`, "Replace", true))) return;
    const res = await fetch("/api/board-editor/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ filename: file, board: B.board }) }), result = await res.json();
    if (!res.ok) throw new Error(result.error || "The board could not be saved.");
    Object.assign(B, { file: result.filename, dirty: false }); keep(); bar();
    await loadBoardEditorDrafts();
    say(`Saved as ${result.filename}.`, "ok");
  }
  // ── the same board in Pins ───────────────────────────────────────────────
  const usable = (id) => id && [...boardSelect.options].some((o) => o.value === id);
  /** Pins shows the chip of this board. */
  async function toChip() {
    const b = about();
    b.base ||= availableBoards.find((x) => x.board === B.board.board && x.package === B.board.package)?.id || "";
    if (boardData && B.pinsBoard === boardData) return;
    boardSelect.value = usable(b.base) ? b.base : "";      // no package of the list: a chip out of a schematic
    const plain_ = structuredClone(B.board);
    await applyBoardDefinition(plain_, { syncEditor: false });
    pinStates = structuredClone(B.board.pin_states || {});
    B.pinsBoard = boardData;
  }
  /** What is wired here is set in Pins: the pin functions, the peripherals that are on, the parts. */
  function push() {
    if (!B.board || B.pinsBoard !== boardData) return;
    const b = about(), now = new Map(), names = new Map();
    for (const w of wires()) {
      const d = device(w.device_id), pin = chipPin(w.board_pin), af = d && pin && !power(w.device_pin) && functionFor(pin, d, w.device_pin);
      if (af && !now.has(Number(w.board_pin))) { now.set(Number(w.board_pin), af); names.set(Number(w.board_pin), ofBus(d, w.device_pin) ? "" : `${d.id}_${w.device_pin}`.replace(/[^A-Za-z0-9]+/g, "_")); }
    }
    for (const n of b.wired || []) if (!now.has(Number(n))) delete pinStates[n];                       // its wire was taken away here
    const own = b.names || {};
    for (const [n, af] of now) {
      const old = pinStates[n] || {}, next = { ...(old.af?.name === af.name ? old : {}), af };
      const name = old.custom_name && old.custom_name !== own[n] ? old.custom_name : names.get(n);     // a name given in Pins stays
      if (name) next.custom_name = name; else delete next.custom_name;
      pinStates[n] = next;
      if (af.peripheral in periphStates) periphStates[af.peripheral] = true;
    }
    b.wired = [...now.keys()]; b.names = Object.fromEntries([...names].filter(([, name]) => name));
    for (const d of devices()) {
      d.wires = {}; d.at = {};
      for (const w of wiresOf(d.id)) {
        if (!power(w.device_pin) && chipPin(w.board_pin)) d.at[w.device_pin.toUpperCase()] = chipPin(w.board_pin).name;
        const af = now.get(Number(w.board_pin)), number = af && isGpio(af) && /(\d+)$/.exec(bare(af.signal) || bare(af.name));
        if (number) d.wires[w.device_pin.toUpperCase()] = `${af.peripheral} ${Number(number[1])}`;
      }
    }
    const had = new Set((boardData.external_devices || []).map((d) => d.id));
    boardData.external_devices = structuredClone(B.board.external_devices);
    boardData.mcu_modules = structuredClone(B.board.mcu_modules);
    boardData.manual_connections = structuredClone(wires());
    for (const id of had) if (!device(id) && externalDeviceStates[id]) externalDeviceStates[id] = { ...externalDeviceStates[id], selected: false };
    for (const d of B.board.external_devices) externalDeviceStates[d.id] = { selected: true, bus: d.bus };
    B.board.pin_states = structuredClone(pinStates);
    B.pinsStale = true; B.pinsWere = pinsAre();
  }
  const pinsAre = () => JSON.stringify([Object.entries(pinStates).map(([n, s]) => [n, s.af?.name, s.custom_name]), Object.entries(externalDeviceStates).filter(([, s]) => s.selected).map(([id, s]) => [id, s.bus])]);
  /** Takes over at once what was changed in Pins (looked for a few times a second). */
  function sync() {
    if (!B.board || B.pinsBoard !== boardData || B.drag || B.pinsWere === pinsAre()) return;
    const told = pull(), here = onScreen();
    B.pinsWere = pinsAre();
    if (here) render(); else if (told.length) { B.pinsStale = false; renderConfigPanel(); toast(`Board: ${told.join(", ")}`); }
  }
  /** What was changed in Pins since: a function on another pin moves the wire, a pin set free or used for something else
   *  loses it, a part switched on or off there comes or goes. Returns what was done, in words. */
  function pull() {
    const done = [], chosen = selectedExternalDevices(), before = copy();
    for (const d of [...B.board.external_devices]) {
      const state = externalDeviceStates[d.id];
      if (state && !state.selected) {
        B.board.external_devices = B.board.external_devices.filter((o) => o !== d);
        B.board.manual_connections = wires().filter((w) => w.device_id !== d.id);
        done.push(`${d.display} removed`);
      } else if (state?.bus && state.bus !== d.bus) {
        B.board.manual_connections = wires().filter((w) => w.device_id !== d.id || !ofBus(d, w.device_pin));
        d.bus = state.bus; done.push(`${d.display} on ${d.bus.toUpperCase()}`);
      }
    }
    for (const c of chosen) if (!device(c.id)) {
      const d = normalizeBoardEditorDevice({ ...c, pins: [...c.required_signals.map((n) => n.toUpperCase()), "VCC", "GND"] }, 0);
      B.board.external_devices.push(d); place(d); done.push(`${d.display} added`);
    }
    const setTo = (test) => Object.keys(pinStates).filter((n) => pinStates[n]?.af && chipPin(n) && test(pinStates[n], n)).map(Number);
    const own = about().names || {};
    for (const w of [...wires()]) {
      const d = device(w.device_id), pin = chipPin(w.board_pin);
      if (!d || !pin || power(w.device_pin)) continue;
      const have = pinStates[w.board_pin]?.af, want = functionFor(pin, d, w.device_pin);
      // a wire that cannot work was never in Pins; of several wires at one pin Pins has the function of only one
      if (!want || (have && wiresAt(w.board_pin).some((o) => device(o.device_id) && functionFor(pin, device(o.device_id), o.device_pin)?.name === have.name))) continue;
      const name = own[w.board_pin];
      const [to] = setTo((s, n) => n !== String(w.board_pin) && !wiresAt(n).length && (ofBus(d, w.device_pin) ? s.af.peripheral === want.peripheral && s.af.signal === want.signal : name && s.custom_name === name));
      if (to) { w.board_pin = to; w.route_points = []; done.push(`${d.display} ${w.device_pin} is on ${chipPin(to).name}`); }
      else { B.board.manual_connections = wires().filter((o) => o !== w); done.push(`${d.display} ${w.device_pin} is off ${pin.name}`); }
    }
    for (const d of B.board.external_devices) for (const n of d.pins) {
      if (!ofBus(d, n) || wiresOf(d.id, n).length) continue;
      const [to] = setTo((s) => s.af.peripheral === d.bus && wanted(d, n).includes(bare(s.af.signal)));
      if (to) { connect(d, to, n); done.push(`${d.display} ${n} is on ${chipPin(to).name}`); }
    }
    if (done.length) { B.undo.push(before); B.redo = []; B.dirty = true; }
    B.board.pin_states = structuredClone(pinStates);
    push();
    return done;
  }
  /** The board of Pins: this one, brought up to date, or another chip. */
  function fromPins({ file = "", dirty = false, drawn } = {}) {
    const board = { ...structuredClone(boardData), ...(drawn || { external_devices: [], manual_connections: [], mcu_modules: [], builder: undefined }), pin_states: structuredClone(pinStates) };
    take(board, { file, dirty, name: drawn?.builder?.name || loadedProjectExtras?.path?.split(/[\\/]/).pop().replace(/\.zpinproj$/i, "") || boardData.board, base: boardSelect.value });
    B.pinsBoard = boardData;
    if (drawn) for (const d of B.board.external_devices) externalDeviceStates[d.id] = { selected: true, bus: d.bus };
    const lab = B.board.builder.from === "lab";
    if (lab) { fromLab(); push(); }                      // its board is newer than the pin functions in the file
    const told = pull();
    if (!drawn && devices().length) arrange(B.board);
    B.undo = []; B.dirty = dirty || lab;
    return told;
  }
  /** The Lab's board says at which pin of the chip a signal is, by name; new parts get their bus pins here. */
  function fromLab() {
    const named = (name) => B.board.pins.find((p) => p.name === name) || B.board.pins.find((p) => p.name.split(/[-/_ (]/)[0] === String(name).split(/[-/ (]/)[0]);
    delete B.board.builder.from;
    for (const d of devices()) {
      for (const [signal, name] of Object.entries(d.at || {})) {
        const pin = d.pins.find((n) => n.toUpperCase() === signal), p = pin && named(name);
        if (p && !wiresOf(d.id, pin).some((w) => Number(w.board_pin) === Number(p.number))) connect(d, p.number, pin);
      }
      const at = d.at || {}, stays = (w) => (ofBus(d, w.device_pin) ? functionFor(chipPin(w.board_pin), d, w.device_pin)          // no: the bus was changed
        : power(w.device_pin) || !d.at || w.device_pin.toUpperCase() in at);                                                      // no: taken off in the Lab
      B.board.manual_connections = wires().filter((w) => w.device_id !== d.id || stays(w));
      if (d.fresh) { delete d.fresh; d.chose = true; autoWire(d); place(d); }
      else if (rows(d).some((n) => ofBus(d, n) && !wiresOf(d.id, n).length)) { d.chose = true; autoWire(d); }
    }
  }
  /** What the project file would hold now, without looking at Pins first: to see whether anything changed. */
  function drawing() {
    if (!B.board || B.pinsBoard !== boardData) return loadedProjectExtras?.builder || {};
    const { external_devices, mcu_modules, manual_connections, builder } = B.board;
    return { builder, external_devices, mcu_modules, manual_connections };
  }
  /** For the project file: the drawing. The pins of the chip and its functions are the package's own. */
  function document_() {
    if (!boardData) return loadedProjectExtras?.builder || {};
    if (!B.board || B.pinsBoard !== boardData) {
      if (!selectedExternalDevices().length) return loadedProjectExtras?.builder || {};
      fromPins();
    } else if (!B.drag) pull();
    const { external_devices, mcu_modules, manual_connections, builder } = B.board;
    // a chip that is in no list (out of a KiCad schematic) goes with the drawing
    const chip = usable(builder.base) ? undefined : { ...B.board, external_devices: [], mcu_modules: [], manual_connections: [], pin_states: {}, builder: undefined };
    return structuredClone({ ...builder, ...(chip ? { chip } : {}), external_devices, mcu_modules, manual_connections });
  }
  /** A project file was opened (or changed by another program): its drawing, beside the pins it has set. */
  function load(drawing) {
    const { external_devices = [], mcu_modules = [], manual_connections = [], chip: _chip, ...builder } = drawing || {};
    if (!external_devices.length && !mcu_modules.length && !selectedExternalDevices().length && !builder.name) { B.board = null; B.pinsBoard = null; if (onScreen()) show(); return; }
    const view = { ...B.view }, sel = B.sel, same = B.board && about().base === boardSelect.value;
    fromPins({ drawn: { external_devices, mcu_modules, manual_connections, builder: { ...builder, v: builder.v || undefined } } });
    if (same) { B.view = view; B.fitted = false; if (sel && exists(sel)) B.sel = sel; } else say("");
    if (onScreen()) { render(); if (!same) fit(); }
  }
  const onScreen = () => Boolean(document.querySelector('.tab-content.active[data-app-content="board-editor"]'));
  /** Pins comes on the screen: drawn again when something was changed here. */
  function pinsShown() {
    if (!B.pinsStale) return;
    B.pinsStale = false;
    renderPeripherals(); renderChip(); renderConfigPanel(); interruptRender();
  }
  async function fresh() {
    if (!(await sure())) return;
    const box = $("bbNew"), find = $("bbNewFind"), list = $("bbNewList");
    const show = () => {
      const words = find.value.toLowerCase().split(/\s+/).filter(Boolean), found = availableBoards.filter((b) => words.every((w) => `${b.name} ${b.package} ${b.id} ${b.board}`.toLowerCase().includes(w)));
      list.innerHTML = found.slice(0, 200).map((b) => `<button type="button" data-chipid="${esc(b.id)}">${esc(b.name)}<small>${esc([b.package, `${b.pin_count} pins`].filter(Boolean).join(" · "))}</small></button>`).join("") || "<p>No chip of that name. Packages reads one from its data sheet.</p>";
    };
    find.value = ""; find.oninput = show; show();
    list.onclick = async (event) => {
      const id = event.target.closest("[data-chipid]")?.dataset.chipid;
      if (!id) return;
      box.close();
      const res = await fetch(`/api/board/${encodeURIComponent(id)}`), board = await res.json();
      if (!res.ok) { say(board.error || "This chip could not be loaded.", "error"); return; }
      await open({ ...board, pin_states: {} }, { name: $("bbNewName").value.trim() || "my_board", base: id, dirty: true });
      say(`A new board with ${board.soc}. Add parts from the left.`, "ok");
    };
    box.onkeydown = (event) => {                          // Enter takes the first chip, not the Cancel button
      if (event.key !== "Enter" || event.target.closest("button")) return;
      event.preventDefault();
      list.querySelector("[data-chipid]")?.click();
    };
    box.showModal(); find.focus();
  }

  // ── the parts on the left ────────────────────────────────────────────────
  const KINDS = [["all", "All"], ["sensor", "Sensors"], ["display", "Displays"], ["input", "Inputs"], ["output", "Outputs"], ["memory", "Memory"], ["comms", "Radio & bus"], ["mcu", "Modules"], ["parsed", "From PDFs"]];
  function library() {
    const list = $("bbParts");
    if (!list) return;
    const words = B.find.toLowerCase().split(/\s+/).filter(Boolean);
    const known = new Set(boardParts.map((p) => p.compatible).filter(Boolean));
    const found = boardEditorDeviceLibrary.filter((e) => {
      if (e.source === "zephyr-catalog" && known.has(e.device?.compatible)) return false;
      const kind = String(e.kind || e.device?.category || "").toLowerCase();
      if (B.kind === "input" && kind === "touch") { /* a touch panel is an input too */ } else if (B.kind === "parsed" ? !["sensor", "parsed-pdf"].includes(e.source) : B.kind !== "all" && kind !== B.kind) return false;
      const text = [e.label, e.device?.display, e.device?.compatible, e.device?.package, e.device?.notes].filter(Boolean).join(" ").toLowerCase();
      return words.every((w) => text.includes(w));
    });
    // a name that begins with what was typed first, then the known parts before the long Zephyr list
    const rank = (e) => (words.length && bare(e.device.display).includes(bare(B.find)) ? 0 : 2) + (e.source === "zephyr-catalog" ? 1 : 0);
    found.sort((a, b) => rank(a) - rank(b));
    list.innerHTML = found.slice(0, 80).map((e) => `<button type="button" class="bb-part" data-part-key="${esc(e.key)}" title="${esc(`${e.device.notes || e.device.compatible || ""}\nClick to add it, or drag it to a place`.trim())}"><b>${esc(e.device.display)}</b><small>${esc([e.device.bus_family?.toUpperCase(), e.device.compatible && e.device.compatible !== e.device.display ? e.device.compatible : e.device.category].filter(Boolean).join(" · "))}</small></button>`).join("")
      + (found.length > 80 ? `<p>${found.length - 80} more: type a name.</p>` : found.length ? "" : `<p>Nothing found. <button type="button" class="bb-link" data-own="1">Make ${esc(B.find || "a part")} yourself</button></p>`);
    document.querySelectorAll("[data-kind]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.kind === B.kind)));
  }
  function own(name = "") { const box = $("bbOwn"); box.open = true; const f = box.querySelector("form"); if (name) f.name.value = name; f.name.focus(); }

  // ── the mouse and the keys ───────────────────────────────────────────────
  function target(node) {
    const pin = node.closest?.("[data-pin]"), dpin = node.closest?.("[data-dpin]"), card = node.closest?.("[data-device]"), wire = node.closest?.("[data-wire]");
    if (pin) return { type: "pin", pin: Number(pin.dataset.pin) };
    if (dpin) return { type: "device", id: card.dataset.device, pin: dpin.dataset.dpin };
    if (card) return { type: "card", id: card.dataset.device };
    return wire ? { type: "wire", id: Number(wire.dataset.wire) } : null;
  }
  function select(sel) { B.sel = sel; draw(); inspector(); }
  function down(event) {
    const svg = $("bbCanvas"); window.contextMenu?.close();
    if (event.button === 2 || !B.board) return;
    svg.focus({ preventScroll: true });
    const grip = event.target.closest?.("[data-grip]"), on = event.button === 1 ? null : target(event.target), from = at(event);
    let moved = false;
    const begin = { x: event.clientX, y: event.clientY }, view = { ...B.view };
    let move, end;
    if (grip) {
      const i = Number(grip.dataset.grip), part = Number(grip.dataset.part), points = B.scene.lines.find((l) => l.i === i).points.map((p) => ({ ...p })), level = Math.abs(points[part].y - points[part + 1].y) < .5, before = copy();
      move = (e) => { const p = at(e), key = level ? "y" : "x"; points[part][key] = points[part + 1][key] = Math.round(p[key]); wires()[i].route_points = points.slice(1, -1); draw(); };
      end = () => { if (moved) { B.undo.push(before); B.redo = []; changed(); } };
    } else if (on?.type === "pin" || on?.type === "device") {
      const start = B.start;                               // a click before chose the other end
      if (start && !(start.type === on.type && start.pin === on.pin && start.id === on.id)) { if (start.type !== on.type) { join(start, on); return; } }
      B.start = on; draw();
      const point = () => { const c = on.type === "pin" ? B.scene.chip.pins.get(on.pin) : B.scene.cards.find((k) => k.d.id === on.id).pins.get(on.pin); return { x: c.ax, y: c.ay }; };
      move = (e) => { const p = at(e), a = point(); $("bbRubber").setAttribute("d", `M${a.x} ${a.y}L${p.x} ${p.y}`); };
      end = (e) => {
        const to = moved && target(document.elementFromPoint(e.clientX, e.clientY) || svg);
        if (moved) { B.start = on; if (to && (to.type === "pin" || to.type === "device") && !(to.type === on.type && to.pin === on.pin && to.id === on.id)) join(on, to); else { B.start = null; draw(); } return; }
        if (start && start.type === on.type && start.pin === on.pin && start.id === on.id) { B.start = null; draw(); say(""); return; }
        B.sel = on.type === "pin" ? { type: "pin", id: on.pin } : { type: "device", id: on.id }; draw(); inspector();
        say(on.type === "pin" ? "Now click the pin of a part, or Esc." : "Now click one of the pins that light up, or Esc.");
      };
    } else if (on?.type === "card") {
      const d = device(on.id), offset = { x: from.x - d.x, y: from.y - d.y }, before = copy();
      if (!(B.sel?.type === "device" && B.sel.id === d.id)) select({ type: "device", id: d.id });
      move = (e) => { const p = at(e); d.x = Math.round((p.x - offset.x) / 6) * 6; d.y = Math.round((p.y - offset.y) / 6) * 6; wiresOf(d.id).forEach((w) => { w.route_points = []; }); draw(); };
      end = () => { if (moved) { B.undo.push(before); B.redo = []; changed(); } };
    } else if (on?.type === "wire") { select({ type: "wire", id: on.id }); return; }
    else {
      move = (e) => { B.view = { k: view.k, x: view.x + e.clientX - begin.x, y: view.y + e.clientY - begin.y }; B.fitted = false; look(); };
      end = () => { if (!moved && event.button === 0) { B.start = null; select(null); say(""); } };
    }
    event.preventDefault();
    let frame = 0;
    const onMove = (e) => {
      if (!moved && Math.hypot(e.clientX - begin.x, e.clientY - begin.y) < 4) return;
      moved = B.drag = true; cancelAnimationFrame(frame); frame = requestAnimationFrame(() => move(e));
      B.last = e;
    };
    const stop = (e) => {
      window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", stop); window.removeEventListener("pointercancel", stop);
      cancelAnimationFrame(frame); B.drag = false; if (moved) move(e.type === "pointerup" ? e : B.last); end(e);
    };
    window.addEventListener("pointermove", onMove); window.addEventListener("pointerup", stop); window.addEventListener("pointercancel", stop);
  }
  function menu(event) {
    if (!B.board) return;
    const on = target(event.target), open_ = window.contextMenu.open;
    if (on?.type === "card" || on?.type === "device") {
      select({ type: "device", id: on.id }); const d = device(on.id);
      return open_(event, [d.display, ...(d.category === "display" && FRAMED ? [{ label: "Design the screens (LVGL)", run: () => run("screen") }] : []), { label: "Connect to free pins", run: () => run("wire") }, { label: "Disconnect", off: !wiresOf(d.id).length, run: () => run("unwire") }, { label: "Duplicate", run: double }, null, { label: "Delete", danger: true, run: remove }]);
    }
    if (on?.type === "wire") { select({ type: "wire", id: on.id }); return open_(event, ["Wire", { label: "Route it again", off: !wires()[on.id].route_points?.length, run: () => run("straight") }, { label: "Remove", danger: true, run: remove }]); }
    if (on?.type === "pin") { select({ type: "pin", id: on.pin }); return open_(event, [chipPin(on.pin).name, { label: "Remove its wires", off: !wiresAt(on.pin).length, danger: true, run: () => step((b) => { b.manual_connections = b.manual_connections.filter((w) => Number(w.board_pin) !== on.pin); }) }]); }
    return open_(event, [{ label: "Arrange", run: () => run("arrange") }, { label: "Fit to the window", run: fit }, { label: "A part of your own…", run: () => own() }, null, { label: "Remove all wires", off: !wires().length, danger: true, run: () => run("clear") }]);
  }
  function key(event) {
    if (!document.querySelector('.tab-content.active[data-app-content="board-editor"]') || document.querySelector("dialog[open]")) return;
    const typing = event.target.closest?.("input, textarea, select"), command = event.ctrlKey || event.metaKey, k = event.key.toLowerCase();
    const take = (work) => { event.preventDefault(); event.stopImmediatePropagation(); work(); };
    if (command && k === "s") return take(() => { typing?.blur(); attempt(() => save()); });
    if (typing || !B.board) return;
    if (command && k === "z") return take(() => run(event.shiftKey ? "redo" : "undo"));
    if (command && k === "y") return take(() => run("redo"));
    if (command && k === "d") return take(double);
    if (command || event.altKey) return;
    if (k === "delete" || k === "backspace") return take(remove);
    if (k === "escape") return take(() => { B.start = null; select(null); say(""); });
    if (k === "f") return take(fit);
    if (k === "/") return take(() => $("bbFind").focus());
    if (k === "+" || k === "=") return take(() => zoom(1.2));
    if (k === "-") return take(() => zoom(1 / 1.2));
    const go = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] }[k];
    if (go && B.sel?.type === "device" && document.activeElement === $("bbCanvas")) take(() => step(() => { const d = device(B.sel.id), by = event.shiftKey ? 48 : 12; d.x += go[0] * by; d.y += go[1] * by; wiresOf(d.id).forEach((w) => { w.route_points = []; }); }));
  }
  async function attempt(work) { try { await work(); } catch (error) { say(error.message, "error"); } }

  function init() {
    const svg = $("bbCanvas"), on = (id, work) => $(id).addEventListener("click", () => attempt(work));
    svg.addEventListener("pointerdown", down);
    svg.addEventListener("contextmenu", menu);
    svg.addEventListener("wheel", (e) => { e.preventDefault(); const box = svg.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * (e.deltaMode ? .05 : .0015)), e.clientX - box.left, e.clientY - box.top); }, { passive: false });
    svg.addEventListener("dblclick", (e) => { if (!target(e.target)) fit(); });
    new ResizeObserver(() => { if (B.fitted && B.scene) fit(); }).observe(svg);
    document.addEventListener("keydown", key, true);
    on("bbUndo", () => run("undo")); on("bbRedo", () => run("redo")); on("bbArrange", () => run("arrange"));
    on("boardEditorZoomIn", () => zoom(1.2)); on("boardEditorZoomOut", () => zoom(1 / 1.2)); on("boardEditorZoomFit", fit);
    on("bbNewBoard", fresh); on("bbSave", () => save()); on("boardEditorBtnApply", () => openAppTab("configurator"));
    on("bbSaveAs", () => save(true));
    on("bbLab", () => window.toLab()); $("bbPlace").hidden = !FRAMED; on("bbPlace", () => window.toLab({ place: "library" }));
    on("bbProblems", () => select(null));
    on("bbJson", () => { const editor = $("boardEditorJson"), shown = editor.hidden; editor.hidden = !shown; $("bbJson").setAttribute("aria-pressed", String(shown)); $("bbWork").classList.toggle("with-json", shown); render(); });
    $("boardEditorJson").addEventListener("input", (event) => {
      clearTimeout(B.reading);
      B.reading = setTimeout(() => {
        try {
          const board = normalizeBoardEditorBoard(JSON.parse(event.target.value));
          const { wired, names } = about(); B.undo.push(copy()); B.redo = []; B.board = board; Object.assign(about(), { wired, names }); index(); B.sel = null; changed(); say("Read from the JSON.", "ok");
        } catch (error) { say(`The JSON cannot be read yet: ${error.message}`, "error"); }
      }, 400);
    });
    $("bbName").addEventListener("change", (e) => step(() => { about().name = e.target.value.trim() || "my_board"; }));
    $("bbName").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
    on("boardEditorBtnExport", () => {
      const link = document.createElement("a"); link.href = URL.createObjectURL(new Blob([`${JSON.stringify(B.board, null, 2)}\n`], { type: "application/json" })); link.download = `${about().name}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
    const file = $("boardEditorFileInput");
    on("boardEditorBtnImport", async () => { if (await sure()) { file.value = ""; file.click(); } });
    file.addEventListener("change", () => attempt(async () => { const [f] = file.files; if (!f) return; const board = JSON.parse(await f.text()); await open(board, { name: board.builder?.name || f.name.replace(/\.json$/i, ""), dirty: true }); say(`Read ${f.name}.`, "ok"); }));
    on("boardEditorBtnImportFolder", async () => {
      if (!(await sure())) return;
      const ask = async (url, body) => { const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), data = await res.json(); if (!res.ok) throw new Error(data.error || "That did not work."); return data; };
      const { path, cancelled } = await ask("/api/path-dialog", { dialog_kind: "directory", title: "Select Zephyr board folder" });
      if (cancelled || !path) return;
      const { board } = await ask("/api/board-editor/import-zephyr-folder", { path });
      await open(board, { dirty: true }); say(`Read the Zephyr board ${board.board}.`, "ok");
    });
    document.querySelectorAll(".bb-more button").forEach((b) => b.addEventListener("click", () => { b.closest("details").open = false; }));
    document.addEventListener("pointerdown", (e) => { const more = document.querySelector(".bb-more[open]"); if (more && !more.contains(e.target)) more.open = false; });

    // parts
    $("bbKinds").innerHTML = KINDS.map(([k, t]) => `<button type="button" data-kind="${k}">${t}</button>`).join("");
    $("bbKinds").addEventListener("click", (e) => { const k = e.target.dataset.kind; if (k) { B.kind = k; library(); } });
    $("bbFind").addEventListener("input", (e) => { B.find = e.target.value.trim(); library(); });
    $("bbFind").addEventListener("keydown", (e) => { if (e.key === "Enter") $("bbParts").querySelector("[data-part-key]")?.click(); if (e.key === "Escape") svg.focus(); });
    const parts = $("bbParts");
    let dropped = false;
    parts.addEventListener("click", (e) => {
      if (dropped) { dropped = false; return; }
      if (e.target.closest("[data-own]")) { own(B.find); return; }
      const entry = boardEditorDeviceLibrary.find((x) => x.key === e.target.closest("[data-part-key]")?.dataset.partKey);
      if (entry) add(entry);
    });
    parts.addEventListener("pointerdown", (e) => {
      const button = e.target.closest("[data-part-key]"), entry = button && boardEditorDeviceLibrary.find((x) => x.key === button.dataset.partKey);
      if (!entry || e.button) return;
      let ghost;
      const move = (m) => {
        if (!ghost && Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) < 6) return;
        if (!ghost) { ghost = document.createElement("div"); ghost.className = "bb-ghost"; ghost.textContent = entry.device.display; document.body.append(ghost); }
        ghost.style.transform = `translate(${m.clientX + 8}px, ${m.clientY + 8}px)`;
      };
      const up = (m) => {
        window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up);
        if (!ghost) return;
        ghost.remove(); dropped = true; setTimeout(() => { dropped = false; }, 0);
        const box = svg.getBoundingClientRect();
        if (m.type === "pointerup" && m.clientX > box.left && m.clientX < box.right && m.clientY > box.top && m.clientY < box.bottom) { const p = at(m); add(entry, { x: Math.round(p.x - CARD / 2), y: Math.round(p.y - 16) }); }
      };
      window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
    });
    const form = $("bbOwn").querySelector("form"), fill = () => { form.pins.value = BUSES[form.bus.value].join(", "); };
    form.bus.addEventListener("change", fill); fill();
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const name = form.name.value.trim(), pins = [...new Set(form.pins.value.split(/[,\s]+/).filter(Boolean))];
      if (!name || !pins.length) { say("A part needs a name and at least one pin.", "error"); return; }
      add({ kind: "manual", device: { id: name, display: name, category: "manual", bus_family: form.bus.value, required_signals: pins } });
      form.name.value = ""; $("bbOwn").open = false;
    });

    // the panel on the right
    const panel = $("bbInspector");
    panel.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.go) { const [type, ...id] = b.dataset.go.split(":"); select({ type, id: type === "wire" ? Number(id[0]) : id.join(":") }); }
      else if (b.dataset.problem) select(B.problems[Number(b.dataset.problem)].sel);
      else if (b.dataset.do === "drop-pin") step((x) => { const d = device(B.sel.id), n = b.dataset.pinof; if (d.pins.length < 2) return false; d.pins = d.pins.filter((p) => p !== n); d.required_signals = d.required_signals.filter((p) => p.toUpperCase() !== n.toUpperCase()); x.manual_connections = x.manual_connections.filter((w) => !(w.device_id === d.id && w.device_pin === n)); });
      else if (b.dataset.do) run(b.dataset.do);
    });
    panel.addEventListener("change", (e) => {
      const { set, wireto, pinname } = e.target.dataset, value = e.target.value.trim();
      if (wireto !== undefined) step((b) => { const d = device(B.sel.id); if (value) connect(d, value, wireto); else b.manual_connections = b.manual_connections.filter((w) => !(w.device_id === d.id && w.device_pin === wireto)); });
      else if (pinname !== undefined) step(() => { const d = device(B.sel.id); if (!value || d.pins.includes(value)) return false; d.pins = d.pins.map((p) => (p === pinname ? value : p)); wiresOf(d.id, pinname).forEach((w) => { w.device_pin = value; }); return `${pinname} is now ${value}.`; });
      else if (set && B.sel?.type === "device") step(() => {
        const d = device(B.sel.id);
        if (set === "width" || set === "height") { d[set] = Math.max(8, Math.min(4096, Math.round(Number(value)) || 0)); return `${d.display}: ${d.width || "?"} × ${d.height || "?"} pixels.`; }
        d[set] = value || (set === "display" ? d.display : "");
        if (set !== "bus") return undefined;
        d.chose = true;                                  // the bus was chosen by hand: its wires move there
        B.board.manual_connections = wires().filter((w) => w.device_id !== d.id || !ofBus(d, w.device_pin));
        const left = autoWire(d); return left.length ? `${value.toUpperCase()}: no free pin for ${left.join(", ")}.` : `${d.display} is on ${d.bus.toUpperCase()}.`;
      });
      else if (set) step((b) => { b[set] = Number(value) || 0; });
      if (!e.target.isConnected) return;
      e.target.blur(); inspector();
    });
    panel.addEventListener("submit", (e) => {
      e.preventDefault(); const name = e.target.pin.value.trim(); if (!name) return;
      step(() => { const d = device(B.sel.id); if (d.pins.includes(name)) return false; d.pins.push(name); const left = autoWire(d); return left.includes(name) ? `${name}: no free pin.` : `${name} added.`; });
      panel.querySelector("[data-form=pin] input")?.focus();
    });

    window.addEventListener("beforeunload", () => { if (B.board && B.dirty) { clearTimeout(B.later); try { localStorage.setItem(KEPT, JSON.stringify({ board: B.board, file: B.file, dirty: true })); } catch { /* see keep() */ } } });
  }

  /** The page is shown: the board of Pins, with what was changed there since. */
  async function show() {
    library();
    if (!boardData) return;
    if (B.board && B.pinsBoard !== boardData && B.dirty && devices().length
        && !(await window.askSure(`Pins shows ${boardData.soc} now, and ${about().name} is not saved.\nStart a board with ${boardData.soc}?`, "Start it", true))) {
      await toChip(); push();
    }
    let told = [];
    if (!B.board || B.pinsBoard !== boardData) { fromPins(); say(devices().length ? "" : `${boardData.soc}, as in Pins. Add parts from the left.`); }
    else { told = pull(); if (told.length) say(`From Pins: ${told.join(", ")}.`, "ok"); }
    if (told.length) keep();
    render();
    requestAnimationFrame(() => { if (B.fitted) fit(); });
  }
  /** What was not saved when the page was closed comes back, unless another project is being opened. */
  async function restore() {
    let kept = null;
    try { kept = JSON.parse(localStorage.getItem(KEPT) || "null"); } catch { /* nothing kept */ }
    if (!kept?.dirty || !kept.board || !(kept.board.external_devices?.length || kept.board.mcu_modules?.length) || Object.keys(pinStates).length) return;
    await open(kept.board, { file: kept.file, dirty: true });
    toast(`${about().name} from last time, not saved yet`);
  }
  function saved() { B.dirty = false; keep(); if (B.board && onScreen()) bar(); }
  /** Parts that another program wired (KiCad): the bus is the one that has a function at each of their pins. */
  function busOf(d) {
    const wired = wiresOf(d.id).filter((w) => ofBus(d, w.device_pin) && !isSelect(w.device_pin));
    const best = buses(family(d)).map((bus) => [wired.filter((w) => functionFor(chipPin(w.board_pin), d, w.device_pin, bus)).length, bus]).sort((x, y) => y[0] - x[0])[0];
    return wired.length && best?.[0] ? best[1] : "";
  }
  function settle(ids, all = true) {
    for (const d of devices()) if (ids.includes(d.id)) { d.bus = busOf(d); if (!all) place(d); }
    if (all) arrange(B.board);
    push(); keep(); render(); fit();
  }
  /** One step made by another program; ``fresh``: the parts that came with it. */
  function change(work, fresh = []) {
    step((board) => {
      work(board);
      board.external_devices = board.external_devices.map((d, i) => (fresh.includes(d.id) ? { ...normalizeBoardEditorDevice(d, i), x: 0, y: 0 } : d));
      for (const d of devices()) if (fresh.includes(d.id) || (!busOk(d) && busOf(d))) { d.bus = busOf(d); if (fresh.includes(d.id)) place(d); }
    });
  }
  const busOk = (d) => wiresOf(d.id).every((w) => !ofBus(d, w.device_pin) || functionFor(chipPin(w.board_pin), d, w.device_pin));
  const touch = () => { B.dirty = true; keep(); render(); };
  window.BoardBuilder = { settle, change, touch, say, power, init, show, open, add, library, sure, load, restore, saved, pinsShown, sync, drawing, document: document_, state: B };
})();
