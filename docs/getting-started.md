# Getting started

This page takes you from nothing to your first generated files. It needs about ten minutes.

Pin Configurator is a local web application. A small Python server runs on your computer and you work in the
browser. You choose a microcontroller, give functions to its pins, and the tool writes the configuration files of
your firmware project: a Zephyr devicetree overlay and `prj.conf`, an Arduino sketch, a PlatformIO project, or
bare-metal start-up code.

## What you need

| Need | For what |
|---|---|
| Python 3.10 or newer | running the server from a checkout |
| A web browser | the user interface |
| Node.js and npm | only for building the desktop app, the VS Code extension or the frontend |
| Zephyr SDK and a west workspace | only for building Zephyr projects; editing and generating work without them |
| openFPGALoader | only for live work in **FPGA bring-up** |
| Renode 1.15 or newer | only for the simulation test benches |

!!! note
    The prebuilt desktop app bundles its own backend. It needs no Python. See [Other ways to install](#other-ways-to-install).

## Install and start from a checkout

### The short way: the start script

On Linux and macOS:

```bash
git clone https://github.com/xsession/pin_configurator.git
cd pin_configurator
./start.sh
```

On Windows:

```bat
git clone https://github.com/xsession/pin_configurator.git
cd pin_configurator
start.bat
```

The script does four things, and prints each step:

1. It creates a virtual environment in `.venv`.
2. It installs the packages of `requirements.txt`.
3. It checks the Zephyr environment. When `ZEPHYR_BASE` or `ZEPHYR_TOOLCHAIN_VARIANT` is missing, an assistant asks
   for the paths. Type `skip` or `offline` to go on without Zephyr builds. The answers are kept, so it asks once.
4. It starts the server on `http://127.0.0.1:4124` and opens the browser.

Useful options of `start.sh`:

| Option | What it does |
|---|---|
| `--port 5200` | use another port |
| `--no-open` | do not open the browser |
| `--reset-zephyr` | ask for the Zephyr paths again |
| `--help` | the options of the script |
| `--help-run` | the options of `run.py`, which the script passes on |

### The manual way: pip and run.py

```bash
git clone https://github.com/xsession/pin_configurator.git
cd pin_configurator
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
python run.py --open
```

You should see this banner in the terminal:

```text
  +-----------------------------------------+
  |  Zephyr Pin Configurator                |
  |  http://127.0.0.1:5100                  |
  |  UI /                                   |
  |                                         |
  |  Ctrl+C to stop                         |
  +-----------------------------------------+
```

Open `http://127.0.0.1:5100/` in the browser (`--open` does it for you). Stop the server with `Ctrl+C`.

After `pip install -e .` the same launcher is also on your path as `pin-configurator`:

```bash
pin-configurator --port 5100 --open
```

!!! note "Two default ports"
    `run.py` and `pin-configurator` listen on port **5100**. The start scripts `start.sh` and `start.bat` use port
    **4124** unless you give `--port`. The banner always prints the address that is in use.

## Your first pin plan

This walkthrough uses a board package that ships in the repository: the STM32L476 in the LQFP64 package. Nothing
has to be connected and Zephyr does not have to be installed.

1. **Start the application** as shown above.
   *You should see* the **Pins** workspace: a list of peripherals on the left, a drawing of a chip in the middle,
   and the text "Click a pin to configure" on the right.

2. **Choose the chip.** In the **Board** list at the top left, choose `STM32L476 - LQFP64`.
   *You should see* a 64-pin package. The line beside the list shows flash, SRAM and clock of the part.

3. **Click pin 21 (`PA5`)** on the drawing.
   *You should see* the inspector on the right: the pin's name, a **Custom Pin Name** field, an **Alternate
   Function** list and the **Pin Properties** (Pull-up, Pull-down, Open-drain, Input enable).

4. **Click `SPI1_SCK`** in the **Alternate Function** list.
   *You should see* the pin change colour on the drawing. On the left, **SPI 1** is switched on by itself: giving
   a pin to a peripheral enables that peripheral.

5. **Name the pin.** Type `DISPLAY_SCK` into **Custom Pin Name** and press Enter.
   *You should see* the name on the drawing. The used pins are also listed in the summary on the drawing; open it
   with the **+** button. **Export** saves that list.

6. **Look at the health pill** in the toolbar.
   *You should see* `no conflicts`. When two pins claim the same signal, or a pin has pull-up and pull-down at
   once, the pill shows the number of problems and a list with a fix button for each.

7. **Click Generate Files.**
   *You should see* the output bar open at the bottom, with the tabs **.overlay**, **prj.conf** and **Files**.
   **.overlay** holds the devicetree overlay for Zephyr. **Files** lists everything that was generated, grouped
   by target: `arduino/`, `platformio/`, `baremetal/`. Click a file to read it. **Copy** and **Download** work on
   the file that is shown.

8. **Click Save Project File.** Give a path that ends in `.zpinproj`, or pick one with **Browse**, then click
   **Save Project**.
   *You should see* the message `Project saved to ...`. **Load Project File** opens the plan again later.

That is the whole loop: choose a chip, assign pins, check, generate, save.

!!! tip "What next"
    - Write the files into a Zephyr application: **Write to Zephyr Project** asks for the application folder.
    - Write bare-metal code into a firmware folder: in **Files**, type the folder and click **Save to folder**.
    - Start from an existing project: **Import Config** reads an `.overlay` and a `prj.conf`.
    - The other workspaces are described in the [user guide](user-guide.md).

## A second example: import a shipped project

The repository holds a small Zephyr application in `demo/real_blinky_import`. It shows how the tool reads an
existing project.

1. The demo was written for the TI LaunchPad of the MSPM0G3507. In **Pins**, choose `MSPM0G3507 - LQFP-64` in the
   **Board** list. An import is always applied to the board that is chosen there.
2. Open the **Arduino** workspace in the bar on the left.
3. Click **Load Real Blinky Demo**.
   *You should see* the message `Loaded real_blinky_import for lp_mspm0g3507` and the project path filled in. The
   folder is scanned at once, and the preview shows what was found in its overlay and `prj.conf`.
4. Click **Apply To Board**.
   *You should see* a message of the form `Imported N pin(s), M peripheral(s)`. The **Pins** workspace now shows
   these assignments.

## Other ways to install

Prebuilt packages are attached to every [GitHub release](https://github.com/xsession/pin_configurator/releases).

| Platform | How |
|---|---|
| Linux | `./install-linux.sh --release` downloads the latest release and installs the fitting package (.deb, .rpm, .pacman or AppImage). `--user` installs an AppImage without `sudo`. `--uninstall` removes it. |
| Windows | `install-windows.bat` installs the latest release for the current user, or run `PinConfigurator-Setup-<version>-x64.exe`. |
| macOS | `PinConfigurator-<version>-mac-<arch>.dmg` |
| VS Code | Install `pin-configurator-<version>.vsix` with **Extensions → … → Install from VSIX**. |
| Server | See below. |

The installers can also build the desktop app from a checkout: `./install-linux.sh` or `install-windows.bat -Build`.
To run the desktop app straight from a checkout, use `./start_electron.sh` or `start_electron.bat`.

### As a server

A server on a network interface must have an access token, because the application can write files as the user
it runs as.

```bash
PIN_CONFIGURATOR_API_TOKEN=$(openssl rand -hex 24) \
  docker compose -f installers/server/docker-compose.yml up -d
```

Then open `http://localhost:5100`. A sign-in page asks for the token once. Scripts send the header
`Authorization: Bearer <token>`. The compose file publishes the port on `127.0.0.1` only; put a TLS reverse proxy
in front for use from other computers. Zephyr projects in the folder named by `PIN_CONFIGURATOR_PROJECTS`
(default `~/zephyr-projects`) are seen by the server as `/projects/<name>`.

All settings are listed in the [reference](reference.md#environment-variables).

## Where to go from here

- [User guide](user-guide.md): every workspace and what it is for.
- [Reference](reference.md): command line, environment variables, file formats and the HTTP API.
- [Troubleshooting](troubleshooting.md): the messages you can meet and what to do.
