# User guide

## What it is

Pin Configurator is a local tool for the first hour of a firmware project: which pin does what, which peripherals
are on, which clocks run, and the files that say so. You work on a drawing of the chip. The tool checks the plan
for conflicts and writes the configuration for Zephyr, Arduino, PlatformIO or bare metal.

It is for embedded developers and students who start a board or port a project to another chip, and for hardware
designers who want the schematic and the firmware to agree on the pins. It runs on your own computer; nothing is
sent to a service.

New here? Do the ten-minute walkthrough in [Getting started](getting-started.md) first.

## Features

- Pin assignment on a drawing of the package, with conflict detection and one-click fixes.
- Output for several frameworks from one plan: Zephyr (`.overlay`, `prj.conf`), Arduino, PlatformIO, bare metal on
  the vendor SDKs, TI SysConfig for MSPM0, MPLAB-style code for Microchip PIC and dsPIC, avr-gcc code for AVR.
- Import of an existing Zephyr overlay and `prj.conf`, or of a whole project folder.
- Peripheral, clock, interrupt and Zephyr module (Kconfig) settings.
- Board builder: displays, sensors and other parts wired to the chip; reads and writes KiCad schematics.
- Board packages made from MCU datasheets (PDF), and register maps and driver skeletons made from sensor datasheets.
- CANopen object dictionary and PDO editor with EDS, DCF, XDD and XDC files.
- NeoPixel pattern and matrix editor with WLED JSON import and export.
- FPGA pins with constraint files (QSF, SDC, XDC, PCF, LPF, UCF, CST, PDC), and FPGA bring-up with openFPGALoader.
- One project file (`.zpinproj`) holds the whole plan.
- Runs in the browser, as a desktop app (Electron) or inside VS Code.

## The screen

```text
+--------------------------------------------------------------+
| header: workspace name, target chip, description   [theme]   |
+-----------+--------------------------------------------------+
| workspace |                                                  |
| bar       |               the open workspace                 |
|           |                                                  |
| Collapse  |                                                  |
+-----------+--------------------------------------------------+
```

- **Workspace bar** (left). Three groups: **Configure**, **Design**, **Import and assets**. **Collapse** at the
  bottom leaves only the symbols.
- **Header** (top). Name and purpose of the open workspace, and a chip that says what its work is good for:
  *Zephyr only*, *Zephyr and others* or *Any firmware*.
- **Theme button** (top right). Switches between light and dark.
- A violet dot marks what is **for Zephyr only**. Bare metal, Arduino and vendor projects do not use those settings.
- Every workspace has an address of its own, for example `#clock` or `#board-editor`. Reload, bookmarks and the
  back button keep it. The page opens on **Pins**.

## Workspaces

### Configure

| Workspace | What it is for |
|---|---|
| **Pins** | Assign pin functions, see conflicts, generate the files. The centre of the tool; described below. |
| **Peripherals** (Zephyr) | Set the parameters of a peripheral instance of the board, for example the speed of a UART, and generate the matching overlay and `prj.conf` parts. |
| **Clock** | Sources, PLLs, dividers and the frequencies they give. It works on the clocks of a firmware project that was loaded from a project file, or on a clock tree for a Zephyr overlay. The limits of the chip are checked where the tool has them. |
| **System** | Watchdog, configuration bits, clock settings and the memory map of a loaded firmware project. **Undo my changes** puts every value back as the project has it. |
| **Interrupts** (Zephyr) | A review of the interrupt-driven features that follow from the enabled peripherals and modules, with their priorities. It does not invent interrupt numbers that the board model does not have. |
| **Modules** (Zephyr) | Choose a Zephyr module from the list (logging, display drivers, networking and others) and set its Kconfig options. |

### Design

| Workspace | What it is for |
|---|---|
| **Board** | The board builder: add parts to the chip and wire them. It is the same board as in **Pins**. |
| **Protocols** (Zephyr) | Compose Bluetooth, USB and serial interface building blocks; **Generate Protocol Stack** writes the code. |
| **CANopen** | Object dictionary, PDO mapping, EDS/DCF/XDD/XDC files and a CANopenNode/Zephyr starter bundle. |
| **NeoPixel** | Patterns for addressable LED strips and matrices, with a preview and WLED, Zephyr and Arduino output. |
| **FPGA pins** | Which signal of an FPGA design is on which pin of the package, I/O standards and clocks. |
| **FPGA bring-up** | Find the programmer, check the JTAG chain, configure the FPGA and make a smoke-test bundle. |

### Import and assets

| Workspace | What it is for |
|---|---|
| **Arduino** | Scan a Zephyr project, apply its pins to the board, and export an Arduino sketch, a PlatformIO project or a Renode validation bundle. |
| **Packages** | Upload an MCU datasheet (PDF) and make a board package, KiCad footprint and 3D model from it. **MCU Lookup** finds a datasheet by part number. |
| **Sensors** | Upload a sensor datasheet (PDF) to get its register map, register headers and a driver skeleton. |
| **Catalog** (Zephyr) | Browse the packaged Zephyr 4.4 database of boards, SoCs, sensors and displays, or point it at a local Zephyr tree and **Refresh Catalog**. |

## Pins

The **Pins** workspace has three columns and an output bar.

| Part | What you do there |
|---|---|
| **Board** list and toolbar | Choose the chip. The line beside it shows flash, SRAM and clock. The buttons load, import, generate and save. |
| **Peripherals** (left) | Peripherals in groups: GPIO, UART, SPI, I2C, CAN, Timers / PWM, Analog, Other. Click a row to light up the pins that can serve it. The switch at the right of a row turns the peripheral on or off. The small signal buttons light up the pins of one signal. |
| **Chip** (middle) | The package with its pins. Click a pin to select it. Right-click for a menu with *Name this pin…* and *Reset to default*. **−**, **+**, **Fit** and **1:1** zoom. |
| **Inspector** (right) | For the selected pin: **Custom Pin Name**, the **Alternate Function** list, and **Pin Properties** (Pull-up, Pull-down, Open-drain, Input enable). **Reset to Default** clears the pin. |
| **Used Pins** (on the chip) | A table of the configured pins: pin, signal, user name. **Export** saves it as Markdown, Excel, CSV, SVG, PNG or draw.io. |
| **Output bar** (bottom) | The generated files. **Show output** / **Hide output** opens and closes it. Drag its upper edge to change the height. |

### Assign a pin

1. Click the pin.
2. Click a function in **Alternate Function**. The peripheral of that function is switched on by itself.
3. Set pull-up, pull-down, open-drain or input enable when the circuit needs them.

A function with the badge **OFF** belongs to a peripheral that is switched off. Choosing it switches the
peripheral on. **Not assigned** at the top of the list frees the pin.

### Conflicts

The pill in the toolbar says `no conflicts` or the number of problems. Click it to show the list. Each problem
names the pins and offers a fix, for example clearing one of two pins that claim the same signal, or switching off
a pull-up where pull-up and pull-down are both set.

Problems stop **Generate Files**. Fix them, or click **Generate Anyway** in the list when you want the output as
it is.

### The toolbar buttons

| Button | What it does |
|---|---|
| **Load Project File** | Opens a `.zpinproj` file. |
| **Import Config** (Zephyr) | Reads an existing `.overlay` and `prj.conf`. Three ways: **Upload Files**, **Scan Project** (a folder on the server's computer) or **Paste Text**. **Apply Configuration** puts the result on the chip. |
| **Generate Files** | Generates the files of every target from the current plan. |
| **Save Project File** | Saves the whole plan as a `.zpinproj` file. |
| **Write to Zephyr Project** (Zephyr) | Writes the generated overlay and `prj.conf` into a Zephyr application folder. |

### The output

After **Generate Files** the output bar has these tabs:

- **.overlay**: the devicetree overlay for Zephyr.
- **prj.conf**: the Kconfig settings for Zephyr.
- **Files**: every generated file, grouped by target (`arduino/`, `platformio/`, `baremetal/`, `ti-sysconfig/`).
  A search field filters the list. **Copy** and **Download** work on the file that is shown.

For bare metal, choose **Full project** or **Init code only** in **Files**. Type a folder, or pick it with
**Browse**, and click **Save to folder** to write the files there.

!!! note "Not every chip has every output"
    A Zephyr overlay is written for STM32, nRF and MSPM0. For another family the tool says that it has no Zephyr
    output instead of writing a file that does not build. Pin functions that could not be placed are named at the
    top of the overlay. TI SysConfig output exists only for MSPM0 parts.

!!! warning
    Read generated files before you use them, and build Zephyr output with a real `west build` for your board and
    Zephyr version.

## Board builder

The **Board** workspace draws the chip with the parts around it.

- Take a part from the list on the left (displays, sensors and others). It comes onto the board already wired to
  free pins of a fitting bus.
- Drag the end of a wire to another pin, or drag from a pin of a part to a pin of the chip. Pins that fit light up.
- **New** starts a board with another chip. **Arrange** places the parts beside the pins they use. **Undo** and
  **Redo** work as usual (`Ctrl+Z`, `Ctrl+Y`); **Save** is `Ctrl+S`.
- The problems button shows what is wrong, in a list on the right.
- **Show in Pins** opens the same board as pin functions. The two views always hold the same assignment.
- **More** holds **Save among the saved boards**, **Read a board file (JSON)…**, **Export as JSON**,
  **Read a Zephyr board folder…** and **Show the JSON**.

### KiCad

**KiCad** opens a `.kicad_pro` or `.kicad_sch` file of KiCad 6 or later.

1. Click **KiCad**, type the path or use **Browse…**, and click **Read**.
2. When the schematic has several microcontrollers, choose one, and its package. Click **Open in the builder**.
3. The parts at the pins of the chip come into the drawing.
4. Change the wiring. The **KiCad** button then counts the changes the schematic does not have yet.
5. Click it to see the list *Changes to write into KiCad*, and click **Write**. **Read again** takes in what was
   changed in KiCad meanwhile; **Unlink** keeps the drawing and stops following the schematic.

What you can rely on:

- The schematic files are edited in place. Before anything is written they are read again, and nothing is written
  when a connection that was not to change would change.
- The files as they were are copied to `embeddyn-backups/<time>/` beside them.
- A file that changed on disk since it was read is not overwritten. A file that KiCad has open is reported first.
- The PCB is not touched. In KiCad, use *Update PCB from Schematic* afterwards.

## FPGA pins

1. Choose the family, the device and the package.
2. Choose a signal, then click a pin. The next signal without a pin is chosen by itself, so a bus needs one click
   a bit.
3. Drag a used pin to move it. Drop it on another used pin to swap the two.

**Open…** reads a `project.ohdl.json` of OpenHDL Designer or a constraint file. The tool reads and writes QSF, SDC,
XDC, PCF, LPF, UCF, CST and PDC files.

Device tables ship for iCE40, ECP5, MachXO, MachXO2, MachXO3, MachXO3D, Spartan-6, Spartan-7 and Artix-7
(`web/fpga-parts/`).

## FPGA bring-up

A safe-first workflow for a new FPGA board.

1. **Refresh tools** lists the programmer tools found on the computer. When openFPGALoader is not on `PATH`, give
   its path in *openFPGALoader executable override*, or pick it with **Browse**.
2. Choose a configuration image (`.bit`, `.bin`, `.mcs`, `.sof`, `.pof`, `.jic`, `.fs`, `.jed`). The tool inspects it.
3. Build a command plan and read it before you run anything. The **Programmer log** shows what was run.
4. **Download bring-up bundle** gives a zip file with shell and PowerShell scripts, a manifest and a small LED and
   loopback smoke-test design with constraints.

!!! warning
    Configure the SRAM first; that is lost at power-off and cannot harm the board. Program or erase the flash only
    after the detected JTAG chain and flash device match the schematic.

## CANopen

A three-pane editor for one CANopen node: identity, heartbeat and SYNC, the object dictionary, and RPDO/TPDO
mapping with the 64-bit payload budget.

- **Sample** loads an example node to learn with.
- **Add OD Object** adds an entry. **Validate** checks the project.
- **Apply template** inserts a starter profile. **Network PDO report** shows the PDOs of the network.
- **Export EDS**, **Export DCF**, **Export XDD**, **Export XDC** write the description files. **Import pasted
  EDS** and **Import pasted XDD** read text you paste.
- **Preview files** shows the generated files. **Download bundle** gives them as a zip file.

## NeoPixel

Design patterns for addressable LED strips and matrices.

- **+ segment** adds a segment of the strip. **Render** draws the preview.
- **Import WLED JSON** and **Export WLED JSON** exchange patterns with WLED.
- **Preview files** shows the generated files; **Download pattern bundle** gives them as a zip file with WLED
  presets, a matrix LED map, Zephyr `led_strip` starter code and an Arduino/FastLED sketch.

## Project files

**Save Project File** writes one JSON file with the ending `.zpinproj`. It holds the chip, the pin and peripheral
states, the board builder's drawing, the FPGA pins and the last generated overlay and `prj.conf`. Keep it in
version control beside your firmware.

When another program changed the file since this page read it, saving is refused with *The file was changed by
another program*, so nothing is lost. Load the file again and repeat your change.

The format is described in the [reference](reference.md#the-project-file-zpinproj).

## Inside embeddyn

Pin Configurator is an independent project and needs nothing from embeddyn. The embeddyn Lab shows it in its
**Pins** workspace: the Lab starts the server on a free port and frames the page, which then takes the Lab's
theme. In the board builder, **Generate embeddyn board** makes the drawing a board of the Lab and puts it on the
schematic (pressed again, it brings that board up to date; from a window of its own, a Lab that runs offers it for the
schematic; **More**, **Generate it only into the library**, leaves the schematic alone) and keeps
the two in step.
