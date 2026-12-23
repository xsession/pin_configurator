# Troubleshooting

The messages you can meet, what they mean and what to do. Messages from the page appear as a short note at the
edge of the window; messages from the launcher appear in the terminal.

First check that the server is alive:

```bash
curl http://127.0.0.1:5100/api/health
```

It answers `{"status": "ok", ...}`. Use your own port when it is not 5100.

## Starting

| Message or sign | Cause | What to do |
|---|---|---|
| `Python 3.10 or newer is required.` | `start.sh` found no fitting Python. | Install Python 3.10 or newer. |
| `Could not create .venv. On Debian/Ubuntu: sudo apt install python3-venv` | The `venv` module is missing. | Install it as the message says, then start again. |
| `ModuleNotFoundError: No module named 'boards'` | The `boards/` folder is not beside `server.py`, for example after an incomplete unpack. | Unpack or clone the whole repository again. Start with `python run.py` from the repository folder. |
| `ModuleNotFoundError: No module named 'flask'` (or another package) | The packages are not installed in the Python that runs. | Activate `.venv` and run `pip install -e .`, or use `./start.sh`. |
| `Refusing to listen on <host> without an access token.` | `--host` is not a loopback address and no token is set. | Set `PIN_CONFIGURATOR_API_TOKEN` (for example `openssl rand -hex 24`). On a trusted network only, `--allow-unauthenticated` starts without one. |
| The browser shows nothing at port 5100. | The start scripts use port 4124, `run.py` uses 5100. | Read the address in the banner that the launcher prints. |
| The port is in use. | Another program, or an older server, has it. | Start with `--port` and another number. |
| `Some Zephyr environment variables are missing.` | `ZEPHYR_BASE` or `ZEPHYR_TOOLCHAIN_VARIANT` is not set. | Answer the assistant, or type `skip` or `offline`. Everything but Zephyr builds works without them. `./start.sh --reset-zephyr` asks again later. |

## Signing in to a server

| Message | Cause | What to do |
|---|---|---|
| A page "This server needs an access token." | The server runs with `PIN_CONFIGURATOR_API_TOKEN`. | Type the token once. Ask the person who runs the server for it. |
| `That token is not correct.` | The token does not match. | Copy it again, without spaces or line ends. |
| `{"error": "An access token is required."}` (status 401) | A script called the API without the token. | Send the header `Authorization: Bearer <token>`. |

## Projects and files

| Message | Cause | What to do |
|---|---|---|
| `Error: File not found: <path>` | The path of **Load Project File** does not exist on the computer the server runs on. | Check the path. With a server on another computer or in Docker, the path is one of that computer; the Compose setup shows your projects as `/projects/<name>`. |
| `Error: Invalid project file: ...` | The file is not valid JSON. | Open a file written by **Save Project File**, or repair the JSON. |
| `Board "<id>" not found in board list` | The project names a board package that this installation does not have. | Add the board package (see **Packages**), or point `PIN_CONFIGURATOR_BOARDS_DIR` at the folder that has it. Project files from an older version can carry an old board name; choose the board by hand and assign the pins again. |
| `The file was changed by another program.` | The `.zpinproj` changed on disk since the page read it. | Load the project again, then repeat your change. Nothing was overwritten. |
| `Directory does not exist: <path>` | **Write to Zephyr Project** or **Scan Project** got a folder that is not there. | Create the folder first, or correct the path. |
| `Output directory is not empty: <path>` | An export will not write over an existing folder. | Choose an empty or new folder. |
| `Native file dialogs are unavailable: ...` | **Browse** needs Tk (`tkinter`) and a desktop on the computer the server runs on. A headless server or a container has none. | Type the path into the field by hand. On a desktop Linux, install the Tk package of your Python (on Debian and Ubuntu: `python3-tk`). |

!!! note "Whose paths?"
    Every path you type, and every **Browse** dialog, is about the computer the **server** runs on. When the
    browser is on another computer, your own folders are not what the server sees.

## Pins and generating

| Message | Cause | What to do |
|---|---|---|
| `Resolve N configuration issue(s) before generating, or use Generate Anyway.` | The plan has conflicts. | Click the pill in the toolbar, use the fix buttons in the list, then **Generate Files** again. **Generate Anyway** generates in spite of them. |
| `N problems` in the toolbar | For example two pins on one signal, or pull-up and pull-down on one pin. | Open the list; each entry names the pins and offers the fix. |
| `No Zephyr overlay: <reason>` after generating | The chip's family has no Zephyr output in this tool (for AVR: Zephyr has no AVR port). | Use the Arduino, PlatformIO or bare-metal files in **Files**. |
| `Zephyr: N pin function(s) left out, named at the top of the overlay.` | Some functions could not be written as Zephyr pin nodes. | Read the comment at the top of the overlay and add those pins by hand. |
| `This board has no bare-metal generator` | **Save to folder** has no vendor-SDK output for this chip. | Use the generic pin table in **Files**, or another target. |
| `Enter the folder for the bare-metal project first` | The folder field is empty. | Type a folder or use **Browse**. |
| A function shows the badge **OFF** | Its peripheral is switched off. | Choose the function; the peripheral is switched on by itself. |
| The generated bare-metal project does not find its SDK. | The SDK path is not set when you build. | Set `MSPM0_SDK_PATH`, `PICO_SDK_PATH`, `STM32CUBE_L4_PATH` or `STM32CUBE_F4_PATH`. |

## Importing

| Message | Cause | What to do |
|---|---|---|
| `Enter a Zephyr project directory path` | The folder field is empty. | Type the application folder or use **Browse**. |
| `No .overlay or .conf files found` | The folder and its `boards/` subfolder hold no such files. | Point at the Zephyr application folder, where `prj.conf` is. |
| `No overlay or conf content provided` | **Import Config** was applied with nothing chosen or pasted. | Choose a file, scan a project or paste the text. |
| `No parsed data to apply` | **Apply To Board** before a preview, or with no board loaded. | Choose a board in **Pins**, then scan or preview first. |
| `Real blinky demo is not available in this workspace` | `demo/real_blinky_import` is not in this installation. | Use a checkout of the repository. |

## Datasheets (Packages and Sensors)

| Message | Cause | What to do |
|---|---|---|
| `Please drop a .pdf file`, `File must be a .pdf` | The upload is not a PDF. | Upload the datasheet as PDF. |
| `PDF parsing failed: ...`, `Sensor PDF parsing failed: ...` | The parser could not read the tables, for example in a scanned datasheet. | Try the manufacturer's original PDF. A scanned document without text cannot be read. |
| `No matching packages. Available: ...` | The package you asked for is not among those found in the datasheet. | Choose one of the listed packages. |
| `Job '<id>' not found. Parse an MCU or sensor PDF first.` | Parsed datasheets are kept in memory; the server was started again. | Upload the PDF again. |
| `No part_number provided` | **Lookup** or **Identify** with an empty field. | Type the part number. |

## KiCad

| Message | Cause | What to do |
|---|---|---|
| `<file>: this is no schematic` | The file is not a KiCad schematic of KiCad 6 or later. | Open the `.kicad_pro` or `.kicad_sch` of the project. |
| `<file> is open in KiCad.` | KiCad would write its own copy over the change. | Close the schematic in KiCad, then write again. |
| `<file> was changed since it was read here.` | The schematic changed on disk. | It is read again; look at the list of changes once more and write. |
| `Not written: ...` | The file could not be written, for example no write permission. | Check the permissions of the project folder. |

## FPGA

| Message | Cause | What to do |
|---|---|---|
| `openFPGALoader was not found. Install it or set an explicit tool path.` | The program is not on `PATH`. | Install openFPGALoader, or give its path in *openFPGALoader executable override* (**Browse**). |
| `openFPGALoader tool path not found: <path>` | The override points at nothing. | Correct the path. |
| `Bitstream not found: <path>` | The configuration image is not there any more. | Choose the file again. |
| `A bitstream path is required for SRAM configuration` (or `for flash programming`) | No image was chosen. | Choose a configuration image first. |
| `Unsupported FPGA image extension: ...` | The file type is not a known configuration image. | Use `.bit`, `.bin`, `.mcs`, `.sof`, `.pof`, `.jic`, `.fs` or `.jed`. |
| `Choose a project.ohdl.json, a constraint file or an HDL file` | **Open…** in FPGA pins got another kind of file. | Choose one of those. |

## Still stuck

- Start with `python run.py --debug` and read the terminal: the server prints the error there.
- Open the browser's developer tools (F12) and read the **Console** and **Network** tabs.
- Report a defect at <https://github.com/xsession/pin_configurator/issues>, with the message, the board and the
  steps. Do not report security problems in a public issue; see the README.
