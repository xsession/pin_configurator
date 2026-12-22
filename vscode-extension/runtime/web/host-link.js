// The page inside another program (the embeddyn Lab's Pins workspace): what it opens here, and what it hears back.
//   ?project=/path/plan.zpinproj   ?board=stm32l476_lqfp64          in the address, or as messages from the page around:
//   {type: 'embeddyn:open-plan', project | board, pin}              pin: the package pin number to select
//   {type: 'pinconfig:saved' | 'pinconfig:opened', project, board}  sent to the page around
//   {type: 'pinconfig:ready'}                                       the page listens now
// Work that is not saved is never dropped without asking.
(() => {
  const framed = window.parent !== window;
  let kept = "{}";                                   // the pin states as last opened or saved
  const now = () => JSON.stringify(serializePinStates());
  const tell = (type, detail) => { if (framed) window.parent.postMessage({ type, ...detail }, "*"); };

  document.addEventListener("project-file", (event) => {
    kept = now();
    tell(event.detail.saved ? "pinconfig:saved" : "pinconfig:opened", { project: event.detail.path, board: event.detail.board });
  });

  async function ready() {
    while (!boardData) await new Promise((resolve) => setTimeout(resolve, 100));
    await boardLoadPromise.catch(() => {});
  }

  async function open({ project, board, pin }) {
    await ready();
    const same = project ? loadedProjectExtras?.path === project : board && boardSelect.value === board;
    const unsaved = Object.keys(pinStates).length > 0 && now() !== kept;
    if (project || (board && !same)) {
      if (unsaved && !await askSure(`Open ${String(project || board).split(/[\\/]/).pop()}?\nThe pin assignments made here are not saved and would be lost.`, "Open", true)) return;
      if (project) await loadProjectFile(project);
      else if ([...boardSelect.options].some((option) => option.value === board)) {
        loadedProjectExtras = null;                  // this board has no project yet
        await loadBoard(board);
        kept = now();
      } else toast(`Board "${board}" not found in board list`);
    }
    await openAppTab("configurator");
    if (pin && boardData.pins.some((item) => item.number === Number(pin))) selectPin(Number(pin));
  }

  window.addEventListener("message", (event) => {
    if (framed && event.source === window.parent && event.data?.type === "embeddyn:open-plan") {
      open(event.data).catch((error) => toast(`Open: ${error.message}`));
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    const query = new URLSearchParams(location.search);
    ready().then(() => tell("pinconfig:ready", {}));
    if (query.get("project") || query.get("board")) {
      open({ project: query.get("project"), board: query.get("board"), pin: query.get("pin") }).catch((error) => toast(`Open: ${error.message}`));
    }
  });
})();
