// The FPGA pins workspace: the page of fpga-pins.js with the files around it. What is in it goes with the project file.
(() => {
  "use strict";
  const KEPT = "pin-configurator.fpga-pins.v1", $ = (id) => document.getElementById(id);
  let page = null, file = null, dirty = false;                     // file: the openhdl_designer project it came from, {path, stamp}
  const say = (text) => { $("fpStatus").textContent = text; };
  async function post(url, body) {
    const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), data = await res.json();
    if (!res.ok) throw Object.assign(new Error(data.error || "That did not work."), data);
    return data;
  }
  function bar() { $("fpSave").disabled = !file || !dirty; $("fpFile").textContent = file ? `\u200e${file.path}${dirty ? " (changed)" : ""}\u200e` : ""; $("fpFile").title = file?.path || ""; }
  function keep() { try { localStorage.setItem(KEPT, JSON.stringify({ doc: page.get(), file, dirty })); } catch { /* no room: the project file has it */ } bar(); }
  const used = (doc) => Boolean(doc && (doc.pins?.length || doc.clocks?.length || doc.signals?.length || doc.device?.part));
  const sure = async () => !dirty || !file || window.askSure(`The pins of ${file.path.split(/[\\/]/).slice(-2).join("/")} are not saved into it.\nGo on without them?`, "Go on", true);

  async function open(path) {
    if (!path) { const got = await post("/api/path-dialog", { dialog_kind: "open-file", title: "FPGA project or constraint file", initial_path: file?.path || "", filetypes: [{ name: "FPGA projects and pins", patterns: ["*.ohdl.json", "*.qsf", "*.xdc", "*.pcf", "*.lpf", "*.ucf", "*.sdc", "*.cst", "*.pdc"] }] }); if (got.cancelled || !got.path) return; path = got.path; }
    const got = await post("/api/fpga/design/read", { path });
    if (/\.ohdl\.json$/i.test(path)) {
      if (!(await sure())) return;
      const doc = window.FpgaPins.fromProject(JSON.parse(got.text)); page.set(doc); file = { path: got.path, stamp: got.stamp }; dirty = false; keep();
      say(`${doc.signals.length} signals of ${doc.top || doc.name}, ${doc.pins.filter((p) => p.location).length} on pins.`);
    } else page.importText(path.split(/[\\/]/).pop(), got.text);
  }
  async function save() {
    try { Object.assign(file, await post("/api/fpga/design/write", { ...file, constraints: window.FpgaPins.constraintsOf(page.get()) })); dirty = false; keep(); say("Saved into the project."); } catch (error) {
      if (!error.changed) throw error;
      const theirs = await post("/api/fpga/design/read", { path: file.path });
      if (await window.askSure(`${error.message}\nWrite these pins into it as it is now? Its other changes stay; the pins that were set there are replaced.`, "Write the pins", true)) { file.stamp = theirs.stamp; await save(); }
    }
  }
  function bringup() {
    const doc = page.get(), at = (test) => doc.pins.find((p) => p.location && test.test(p.port))?.location, clock = doc.clocks.find((k) => k.port), fill = (id, value) => { const el = $(id); if (el && value) { el.value = value; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); } };
    const vendor = /artix|spartan|kintex|zynq|xc/i.test(doc.device.family) ? /xilinx|amd/i : /cyclone|max|arria|stratix/i.test(doc.device.family) ? /intel|altera/i : /gowin/i.test(doc.device.family) ? /gowin/i : /lattice/i, option = [...$("fpgaVendor").options].find((o) => vendor.test(`${o.value} ${o.text}`));
    fill("fpgaVendor", option?.value); fill("fpgaPart", `${doc.device.part}${/xc/i.test(doc.device.part) ? doc.device.package.toLowerCase() : ""}`);
    fill("fpgaClockPin", doc.pins.find((p) => p.port === clock?.port)?.location || at(/clk|clock/i)); fill("fpgaClockHz", clock?.periodNs > 0 ? String(Number((1e9 / clock.periodNs).toPrecision(6))) : ""); fill("fpgaLedPin", at(/led/i)); fill("fpgaResetPin", at(/rst|reset/i));
    void window.openAppTab("fpga-bringup");
  }
  function start() {
    if (page) return;
    page = window.FpgaPins.mount($("fpgaPins"), { onChange: () => { dirty = true; keep(); }, status: say });
    try { const kept = JSON.parse(localStorage.getItem(KEPT) || "null"); if (used(kept?.doc)) { page.set(kept.doc); ({ file = null, dirty = false } = kept); } } catch { /* nothing kept */ }
    const on = (id, work) => $(id).addEventListener("click", () => Promise.resolve().then(work).catch((error) => say(error.message)));
    on("fpOpen", () => open()); on("fpSave", save); on("fpBringup", bringup);
    on("fpNew", async () => { if (!(await sure())) return; page.set(window.FpgaPins.blank()); file = null; dirty = false; keep(); say(""); });
    bar();
  }
  document.addEventListener("DOMContentLoaded", start);
  window.FpgaPinsTab = {
    document: () => { const doc = page?.get(); return used(doc) ? doc : {}; },
    load: (doc) => { if (!page || !used(doc)) return; page.set(doc); file = null; dirty = false; keep(); },
    open, get page() { return page; },
  };
})();
