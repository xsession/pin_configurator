// Electron desktop shell for the Zephyr Pin Configurator.
//
// Installed builds start the frozen backend shipped in resources/backend
// (built by scripts/build_backend.py): no Python needed. From a checkout
// (`npm start` in electron/) it runs ../run.py with the project's virtualenv,
// or python3/python from PATH.
//
// Each launch picks a free port and a random access token, so other local
// programs and web pages cannot use the backend's file-writing API.
//
// Environment overrides:
//   PIN_CONFIGURATOR_PORT     fixed port instead of a free one
//   PIN_CONFIGURATOR_BACKEND  path to a backend executable to run instead
//   PIN_CONFIGURATOR_PYTHON   python interpreter for checkout runs
const { app, BrowserWindow, dialog, session, shell } = require("electron");
const { spawn } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

const APP_ROOT = path.resolve(__dirname, "..");
const BACKEND_HOST = "127.0.0.1";
const BACKEND_WAIT_TIMEOUT_MS = 60_000;
const BACKEND_WAIT_STEP_MS = 300;
const TOKEN_COOKIE = "pin_configurator_token";
const BACKEND_EXE = process.platform === "win32" ? "pin-configurator-backend.exe" : "pin-configurator-backend";

let mainWindow = null;
let backendProcess = null;
let backendUrl = null;
let backendLog = "";
let quitting = false;
const apiToken = crypto.randomBytes(24).toString("hex");

function fileExists(targetPath) {
  try {
    return fs.existsSync(targetPath);
  } catch {
    return false;
  }
}

function freePort() {
  const fixed = Number.parseInt(process.env.PIN_CONFIGURATOR_PORT || "", 10);
  if (Number.isInteger(fixed) && fixed > 0) {
    return Promise.resolve(fixed);
  }
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, BACKEND_HOST, () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

// Returns { command, args, cwd } for the backend to run.
function resolveBackend() {
  if (process.env.PIN_CONFIGURATOR_BACKEND) {
    return { command: process.env.PIN_CONFIGURATOR_BACKEND, args: [], cwd: undefined };
  }
  const bundled = app.isPackaged
    ? path.join(process.resourcesPath, "backend", BACKEND_EXE)
    : path.join(__dirname, "backend", BACKEND_EXE);
  if (app.isPackaged || (fileExists(bundled) && process.env.PIN_CONFIGURATOR_USE_SOURCE !== "1")) {
    return { command: bundled, args: [], cwd: path.dirname(bundled) };
  }
  const candidates = [
    process.env.PIN_CONFIGURATOR_PYTHON,
    path.join(APP_ROOT, ".venv", "Scripts", "python.exe"),
    path.join(APP_ROOT, ".venv", "bin", "python"),
  ].filter(Boolean);
  const python =
    candidates.find(fileExists) || (process.platform === "win32" ? "python" : "python3");
  return { command: python, args: [path.join(APP_ROOT, "run.py")], cwd: APP_ROOT };
}

function requestHealth(url) {
  return new Promise((resolve) => {
    const request = http.get(new URL("api/health", url), (response) => {
      response.resume();
      resolve(response.statusCode === 200);
    });
    request.on("error", () => resolve(false));
    request.setTimeout(2_000, () => {
      request.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(url, timeoutMs) {
  const startedAt = Date.now();
  while (Date.now() - startedAt < timeoutMs) {
    if (!backendProcess) {
      return false; // it exited: no point waiting
    }
    if (await requestHealth(url)) {
      return true;
    }
    await new Promise((resolve) => setTimeout(resolve, BACKEND_WAIT_STEP_MS));
  }
  return false;
}

function stopBackend() {
  if (!backendProcess || backendProcess.killed) {
    return;
  }
  try {
    backendProcess.kill();
  } catch {
    // Ignore shutdown errors during app exit.
  }
}

function keepLog(chunk, stream) {
  stream.write(`[pin-configurator] ${chunk}`);
  backendLog = (backendLog + chunk).slice(-4000);
}

async function startBackend() {
  const port = await freePort();
  backendUrl = `http://${BACKEND_HOST}:${port}/`;
  const backend = resolveBackend();
  const dataDir = path.join(app.getPath("userData"), "data");
  fs.mkdirSync(dataDir, { recursive: true });

  backendProcess = spawn(backend.command, [...backend.args, "--host", BACKEND_HOST, "--port", String(port), "--ui-path", "/"], {
    cwd: backend.cwd,
    env: {
      ...process.env,
      PYTHONIOENCODING: "utf-8",
      PIN_CONFIGURATOR_API_TOKEN: apiToken,
      // Installed builds keep uploads, drafts and generated boards here;
      // checkout runs keep using the checkout, as before.
      ...(app.isPackaged ? { PIN_CONFIGURATOR_DATA_DIR: dataDir } : {}),
    },
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });

  backendProcess.stdout.on("data", (chunk) => keepLog(chunk, process.stdout));
  backendProcess.stderr.on("data", (chunk) => keepLog(chunk, process.stderr));
  backendProcess.on("error", (error) => {
    keepLog(`${error.message}\n`, process.stderr);
    backendProcess = null;
  });
  backendProcess.on("exit", (code) => {
    backendProcess = null;
    if (!quitting && mainWindow && !mainWindow.isDestroyed()) {
      dialog.showErrorBox(
        "Pin Configurator backend stopped",
        `The backend exited with code ${code ?? "unknown"}.\n\n${backendLog.slice(-1500)}`,
      );
    }
  });
}

async function createMainWindow() {
  // The backend requires the token; the window gets it as a cookie, so the
  // web UI's requests carry it without any change.
  await session.defaultSession.cookies.set({
    url: backendUrl,
    name: TOKEN_COOKIE,
    value: apiToken,
    httpOnly: true,
    sameSite: "strict",
  });

  mainWindow = new BrowserWindow({
    width: 1500,
    height: 980,
    minWidth: 1180,
    minHeight: 760,
    backgroundColor: "#1e1e2e",
    autoHideMenuBar: true,
    title: "Zephyr Pin Configurator",
    titleBarStyle: process.platform === "linux" ? "default" : "hidden",
    titleBarOverlay:
      process.platform === "linux"
        ? false
        : {
            color: "#161821",
            symbolColor: "#edf1ff",
            height: 34,
          },
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(backendUrl)) {
      return { action: "allow" };
    }
    if (/^https?:\/\//i.test(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  await mainWindow.loadURL(backendUrl);
}

async function bootstrap() {
  try {
    await startBackend();
  } catch (error) {
    dialog.showErrorBox("Pin Configurator backend", `Could not start the backend: ${error.message}`);
    app.quit();
    return;
  }
  const ready = await waitForBackend(backendUrl, BACKEND_WAIT_TIMEOUT_MS);
  if (!ready) {
    dialog.showErrorBox(
      "Pin Configurator backend did not start",
      `The backend did not answer at ${backendUrl} within ${BACKEND_WAIT_TIMEOUT_MS / 1000} seconds.\n\n${backendLog.slice(-1500)}`,
    );
    stopBackend();
    app.quit();
    return;
  }
  await createMainWindow();
}

const singleInstance = app.requestSingleInstanceLock();
if (!singleInstance) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(bootstrap);
}

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  quitting = true;
  stopBackend();
});

app.on("activate", () => {
  if (!mainWindow && app.isReady()) {
    if (backendProcess && backendUrl) {
      void createMainWindow();
    } else {
      void bootstrap();
    }
  }
});
