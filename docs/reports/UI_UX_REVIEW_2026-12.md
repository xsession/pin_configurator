# UI/UX and layout review, December 2026

All 15 workspaces of `web/`, opened at 1366 x 768 (the size the page has inside the embeddyn Lab on a full-HD screen is
close to it), looked at and measured: clipped text, scroll bars, font sizes, contrast, controls without a style.
The review before this one is [UI_UX_REVIEW.md](UI_UX_REVIEW.md).

P1: gets in the way of the work or gives a wrong result. P2: costs time or misleads. P3: looks.

| ID | Sev. | Where | Finding | Status |
|---|---|---|---|---|
| L-01 | P1 | Start | The page opens on the Module Configurator; the pins, the reason to open the tool, are the ninth entry of a list | fixed: opens on **Pins** |
| L-02 | P1 | Navigation | 15 workspaces hidden in one drop-down: two clicks per change, no overview. Title, drop-down and description repeat the same name and take 98 px of height | fixed: a bar with all 15 workspaces in three groups, always open, can be collapsed; one title bar of 30 px. Windows up to 760 px keep the drop-down |
| L-03 | P1 | Pins | The side panels start at 180 px instead of 240 and 320: their widths are measured while the page is hidden. The inspector then scrolls sideways (249 px of content in 171) | fixed: a hidden panel is not measured |
| L-04 | P1 | Pins | Every generated `prj.conf` switches Bluetooth on: the Protocol Editor starts with a BLE interface nobody added | fixed: the composition starts empty |
| L-05 | P1 | Interrupts | Reports "Needs attention" for a board with nothing enabled: it counts all UARTs, also those that are off | fixed: peripherals that are off are not counted |
| L-06 | P1 | Pins | Opening the output takes half the window and leaves the chip at 20 % zoom; the height cannot be changed | fixed: about a third of the window, the edge can be dragged (or moved with the arrow keys), the height is remembered |
| L-07 | P2 | Pins | "Configuration Health: Clean" takes a line of its own all the time; a list of problems can push the chip out of the window | fixed: "no conflicts" is a badge in the toolbar; the list has one line per problem and at most a quarter of the window |
| L-08 | P2 | Pins | The chip area keeps a scroll bar although the chip fits: scaling the drawing leaves its box at full size | fixed: the box follows the drawing |
| L-09 | P2 | Pins | The output switch always shows an arrow up, cannot be reached by keyboard, and a click on a tab of the closed output does nothing | fixed: a button with a state; a click on a tab opens the output |
| L-10 | P2 | Pins | Descriptions of external devices are set in capitals (a rule for field titles also hits them); "Custom Pin Name" is a white box | fixed: rule limited to field titles; alias field styled |
| L-11 | P2 | Pins | Zoom buttons "[]" and an arrow: not clear which one fits the chip and which one goes to 100 % | fixed: − / + / Fit / 1:1 |
| L-12 | P2 | Clock | Node names cut off ("LFCLK S…"): the kind stands in each row twice, as text and as a badge | fixed: the kind stands once |
| L-13 | P2 | Board Editor | The canvas tools take three uneven rows; "Import JSON" stands alone in half a row; the canvas starts below half of the window | fixed: zoom, tools and JSON buttons grouped, the canvas starts higher |
| L-14 | P2 | Package Manager | The hint runs out of the upload box and the part lookup touches the edges of the panel | fixed: spacing corrected |
| L-15 | P2 | Arduino Importer | Seven fields have only a placeholder: once filled in, nothing says what they are | fixed: each field has a label |
| L-16 | P2 | System | Undo can be pressed with no project loaded; the empty text is larger than every other text | fixed: Undo is off without changes; text size corrected |
| L-17 | P2 | Everywhere | Check boxes and some fields are bright white on the dark page (no `color-scheme`) | fixed: `color-scheme` follows the theme |
| L-18 | P2 | Everywhere | Reloading the page, or the browser's back button, loses the open workspace; a workspace has no address | fixed: each workspace has an address (`#clock`); reload and back keep it |
| L-19 | P2 | Everywhere | The embeddyn Lab passes its theme (`?theme=`, `embeddyn:theme`), the page ignores it | fixed: dark and light, follows the Lab while running; a switch of its own outside of it |
| L-20 | P3 | Everywhere | A look of its own: blue-violet palette, a second navy palette in Interrupts, Protocols, CANopen and the Catalog, corners from 3 to 18 px, texts from 9 to 48 px, 32 px controls. The Lab: neutral greys, one amber accent, 2 px corners, 11 to 13 px texts, 22 px controls | fixed: colours, sizes and corners of the Lab (`web/lab-look.css`), one set of tokens for all pages |
| L-21 | P3 | Peripherals, Modules | Names cut off in the lists although the panel has room | fixed: the names use the free width |
| L-22 | P2 | Pins | The names of the pins on the top and bottom side lie over their pads, the functions are cut off at the edge of the drawing | fixed: names start at the edge of the pad, wider margin |
| L-23 | P2 | Pins | A conflict between two pins is listed twice; the table of used pins opens over the chip by itself | fixed: once, with a button for each pin; the table opens when asked for |
| L-24 | P2 | Pins | GPIO functions are marked as blocked, although a port needs no switching on | fixed |
| L-25 | P3 | Everywhere | Code and generated files are not set in a monospaced font where the system has no `ui-monospace`: the font token refers to itself | fixed |
| L-26 | P3 | Clock, System, Package Manager, Sensors, Arduino | Below 760 px the pages run out of the window | fixed: list above, page below |

## How it was checked afterwards

- All 15 workspaces at 1366, 1100 and 1920 px: no text cut off without an ellipsis, nothing outside the window; at 760 and 375 px
  nothing outside the window.
- Contrast of all visible text at least 4.5 : 1 in the dark and the light theme (disabled controls left out).
- Fresh start, a generator run, a double assignment, output height by keyboard, back button, `?board=` and the theme message.
- In the embeddyn Lab's Pins workspace.
- `tests/test_uiux_accessibility.py` holds the start page, the addresses, the contrast of the colour tokens and the empty defaults.
