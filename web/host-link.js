// The project file (.zpinproj) and the page: what another program opens here, what it hears back, and "keep in step".
//   ?project=/path/plan.zpinproj   ?board=stm32l476_lqfp64          in the address, or as messages from the page around:
//   {type: 'embeddyn:open-plan', project | board, pin, tab}         pin: the package pin number to select; tab: a workspace
//   {type: 'pinconfig:saved' | 'pinconfig:opened', project, board}  sent to the page around
//   {type: 'pinconfig:ready'}                                       the page listens now
//   {type: 'pinconfig:to-lab', project, document, part, place}      make or update the Lab's board; part: design its screens;
//                                                                   place: true puts it on the open schematic, "library" does not
// In a window of its own there is no page around: the server makes the board (/api/embeddyn/board), a Lab that runs sees it.
// Keep in step: what is changed here is written into the open project file, and a file that another program changed is
// read again. Work that is not saved is never dropped without asking.
(() => {
  const framed = window.parent !== window, KEY = "pinconfig_in_step";
  let kept = "", sent = "", asked = "", busy = false, seen = "", since = 0, checked = 0;
  // everything that belongs to the board: the pins, the parts that are on, and the builder's drawing
  const parts = () => Object.entries(externalDeviceStates).filter(([, s]) => s.selected).map(([id, s]) => [id, s.bus]);
  const now = () => JSON.stringify([serializePinStates(), parts(), window.BoardBuilder.drawing()]);
  const tell = (type, detail) => { if (framed) window.parent.postMessage({ type, ...detail }, "*"); };
  const inStep = () => (localStorage.getItem(KEY) ?? (framed ? "1" : "0")) === "1";
  const hasWork = () => Object.keys(pinStates).length > 0 || parts().length > 0;

  window.pinsUnsaved = () => Boolean(boardData) && hasWork() && now() !== kept;
  /** Save of the open project, asked for by a button or Ctrl+S. */
  window.saveOpenProject = () => locked(() => saveProjectFile(loadedProjectExtras.path));
  async function locked(work) {
    while (busy) await new Promise((resolve) => setTimeout(resolve, 60));
    busy = true;
    try { return await work(); } finally { busy = false; }
  }

  document.addEventListener("project-file", (event) => {
    // a file that the Lab changed brought its board; the pin functions that follow from it are not in the file yet
    kept = !event.detail.saved && window.BoardBuilder.state.dirty ? "" : now();
    asked = "";
    tell(event.detail.saved ? "pinconfig:saved" : "pinconfig:opened", { project: event.detail.path, board: event.detail.board });
    show();
  });

  async function ready() {
    while (!boardData) await new Promise((resolve) => setTimeout(resolve, 100));
    await boardLoadPromise.catch(() => {});
  }

  async function open({ project, board, pin, tab }) {
    await ready();
    const same = project ? loadedProjectExtras?.path === project : board && boardSelect.value === board;
    if (project || (board && !same)) {
      if (!(same && inStep()) && window.pinsUnsaved() && !(project && now() === sent) && !await askSure(`Open ${String(project || board).split(/[\\/]/).pop()}?\nThe pin assignments made here are not saved and would be lost.`, "Open", true)) return;
      if (project) { if (!(same && window.pinsUnsaved())) await locked(() => loadProjectFile(project, { quiet: same })); }
      else if ([...boardSelect.options].some((option) => option.value === board)) {
        loadedProjectExtras = null;                  // this board has no project yet
        await loadBoard(board);
        kept = now();
      } else toast(`Board "${board}" not found in board list`);
    }
    await openAppTab(tab || "configurator");
    if (pin && boardData.pins.some((item) => item.number === Number(pin))) selectPin(Number(pin));
  }

  /** The board as a board of the Lab. ``part``: a display on it, whose screens are to be designed. */
  window.toLab = async ({ part = "", place = true } = {}) => {
    if (loadedProjectExtras?.path && window.pinsUnsaved() && await window.saveOpenProject() === "changed") return;
    const document_ = { version: 3, board_id: boardSelect.value || boardData.board, soc: boardData.soc, package: boardData.package, pin_states: serializePinStates(), periph_states: { ...periphStates }, external_device_states: { ...externalDeviceStates }, builder: window.BoardBuilder.document() };
    sent = now();                                      // the Lab answers with a file that holds just this
    if (framed) return tell("pinconfig:to-lab", { project: loadedProjectExtras?.path || "", document: document_, part, place });
    const button = document.getElementById("bbLab"), text = button.textContent;
    button.disabled = true; button.textContent = "Generating…";
    try {
      const done = await fetch("/api/embeddyn/board", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: loadedProjectExtras?.path || "", document: document_ }) }).then((r) => (r.headers.get("content-type")?.includes("json") ? r.json() : { ok: false, error: "this pin configurator still runs its old program: close it and start it again" }));
      if (!done.ok) return toast(`embeddyn board: ${done.error || "it could not be made"}`);
      if (!loadedProjectExtras?.path && done.plan) await locked(() => loadProjectFile(done.plan, { quiet: true }));      // it has a file now
      toast(`${done.name} is ${done.made ? "a board of embeddyn now. The Lab offers it for the schematic; it is under Dev boards in Add component" : "up to date in embeddyn"}${done.notes?.length ? `. ${done.notes.join(" ")}` : ""}`);
    } catch (error) { toast(`embeddyn board: ${error.message}`); } finally { button.disabled = false; button.textContent = text; }
  };

  // -- keep in step ---------------------------------------------------------
  async function look() {
    window.BoardBuilder.sync();
    const path = loadedProjectExtras?.path;
    if (!path || !inStep() || busy || !boardData || window.BoardBuilder.state.drag || document.querySelector("dialog[open]")) return;
    const state = now(), time = Date.now();
    if (state !== seen) { seen = state; since = time; }
    if (state !== kept) {
      if (time - since < 1000 || asked === state) return;                          // still being worked on
      const outcome = await locked(() => saveProjectFile(path, { quiet: true }));
      if (outcome === "changed") {
        const file = path.split(/[\\/]/).pop();
        if (await askSure(`${file} was changed by another program while you changed it here.\nWrite what is here over it? Otherwise nothing is written until you save or open it again.`, "Write over it", true)) await locked(() => saveProjectFile(path, { quiet: true, force: true }));
        else asked = now();
      }
      return;
    }
    if (time - checked < 1800) return;
    checked = time;
    const answer = await fetch("/api/project-file/stamp", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ file_path: path }) }).then((r) => r.json()).catch(() => null);
    if (!answer?.stamp || answer.stamp === loadedProjectExtras?.stamp || loadedProjectExtras?.path !== path || now() !== kept) return;
    await locked(() => loadProjectFile(path, { quiet: true }));
    toast(`${path.split(/[\\/]/).pop()} was changed outside and is read again`);
  }
  function show() {
    const box = document.getElementById("inStep");
    if (!box) return;
    const path = loadedProjectExtras?.path;
    box.hidden = !path;
    box.title = path ? `${path}\nChanges are written into this file by themselves, and read again when another program changes it` : "";
    box.querySelector("input").checked = inStep();
    box.querySelector("span").textContent = `In step with ${path?.split(/[\\/]/).pop() || ""}`;
  }

  window.addEventListener("message", (event) => {
    if (framed && event.source === window.parent && event.data?.type === "embeddyn:open-plan") {
      open(event.data).catch((error) => toast(`Open: ${error.message}`));
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    const query = new URLSearchParams(location.search), named = query.get("project") || query.get("board");
    document.querySelector("#inStep input")?.addEventListener("change", (event) => { localStorage.setItem(KEY, event.target.checked ? "1" : "0"); show(); });
    ready().then(async () => {
      if (!named) {
        await window.BoardBuilder.restore();
        if (document.querySelector('.tab-content.active[data-app-content="board-editor"]')) await window.BoardBuilder.show();
      }
      tell("pinconfig:ready", {});
      setInterval(() => { look().catch((error) => { busy = false; toast(`Keep in step: ${error.message}`); }); }, 400);
    });
    if (named) open({ project: query.get("project"), board: query.get("board"), pin: query.get("pin") }).catch((error) => toast(`Open: ${error.message}`));
  });
})();
