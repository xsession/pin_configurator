# SPDX-License-Identifier: Apache-2.0
"""Write an STM32 board definition from the STM32CubeMX MCU database.

    python scripts/maintenance/generate_stm32_board_from_cubemx.py <cubemx db dir> <MCU RefName> <board id> [board name]

    e.g. ... ~/STM32CubeIDE/plugins/com.st.stm32cube.common.mx_*/db "STM32F427V(G-I)Tx" stm32f427_lqfp100

<cubemx db dir> is the ``db`` folder of STM32CubeMX (or of STM32CubeIDE's
``com.st.stm32cube.common.mx_*`` plugin). It holds ``mcu/<RefName>.xml`` (the
package pinout) and ``mcu/IP/GPIO-*_Modes.xml`` (the alternate-function numbers).

Writes ``boards/<board id>.py`` in the layout the other STM32 boards use:
each I/O pin lists its alternate functions as ``_AF(af, "USART2_TX", "usart2",
"tx", dir)`` plus the plain GPIO entry (function -1). Ball numbers of BGA
packages are encoded as row * 100 + column (A1 -> 101), as before.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.pdf_parser import _guess_dir, _norm_periph  # noqa: E402  (same naming as the datasheet importer)

NS = {"m": "http://mcd.rou.st.com/modules.php?name=mcu"}
_IO = re.compile(r"P([A-K])(\d+)")


def _ball_number(position: str) -> int:
    match = re.fullmatch(r"([A-Z]+)(\d+)", position)
    if not match:
        return int(position)
    row = 0
    for ch in match[1]:
        row = row * 26 + (ord(ch) - 64)
    return row * 100 + int(match[2])


def _alternate_functions(db: Path, gpio_ip: str) -> dict[str, list[tuple[int, str]]]:
    modes = ET.parse(db / "mcu" / "IP" / f"GPIO-{gpio_ip}_Modes.xml").getroot()
    result: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for pin in modes.iterfind("m:GPIO_Pin", NS):
        name = _IO.match(pin.get("Name", ""))
        if not name:
            continue
        for signal in pin.iterfind("m:PinSignal", NS):
            value = signal.findtext("m:SpecificParameter[@Name='GPIO_AF']/m:PossibleValue", "", NS)
            af = re.match(r"GPIO_AF(\d+)_", value)
            if af:
                result[name[0]].append((int(af[1]), signal.get("Name")))
    return result


def _side(number: int, count: int) -> str:
    quarter = count // 4
    return "L" if number <= quarter else "B" if number <= 2 * quarter else "R" if number <= 3 * quarter else "T"


def generate(db: Path, ref_name: str, board_id: str, board_name: str) -> str:
    mcu = ET.parse(db / "mcu" / f"{ref_name}.xml").getroot()
    package = mcu.get("Package", "")
    soc = re.match(r"STM32[A-Z]\d+", ref_name)[0]
    gpio_ip = next(ip.get("Version") for ip in mcu.iterfind("m:IP", NS) if ip.get("Name") == "GPIO")
    afs = _alternate_functions(db, gpio_ip)
    bga = "BGA" in package or "CSP" in package
    nominal = int(re.search(r"(\d+)", package)[1])
    flash = max(int(f.text) for f in mcu.iterfind("m:Flash", NS))
    ram = max(int(r.text) for r in mcu.iterfind("m:Ram", NS))
    ccm = int(mcu.findtext("m:CCMRam", "0", NS) or 0)
    clock_mhz = int(mcu.findtext("m:Frequency", "0", NS))

    rows: list[tuple[int, str]] = []
    used: dict[str, set[str]] = defaultdict(set)
    for pin in mcu.iterfind("m:Pin", NS):
        number = _ball_number(pin.get("Position"))
        full_name, kind = pin.get("Name"), pin.get("Type")
        side = "T" if bga else _side(number, nominal)
        io = _IO.match(full_name)
        if kind == "I/O" and io:
            name, port, bit = io[0], io[1], int(io[2])
            extra = full_name[len(name):].lstrip("-_/ ")
            # The GPIO table is shared by related parts (F427/F429/...); keep the
            # signals this device has on this pin.
            present = {signal.get("Name") for signal in pin.iterfind("m:Signal", NS)}
            alts = []
            for af, signal in sorted(afs.get(name, []), key=lambda item: (item[0], item[1])):
                periph, sig = _norm_periph(signal)
                if not sig or signal not in present:
                    continue
                used[periph].add(sig)
                alts.append(f'    _AF({af}, "{signal}", "{periph}", "{sig}", "{_guess_dir(signal, sig)}"),')
            used[f"gpio{port.lower()}"].add(str(bit))
            alts.append(f'    _AF(-1, "GPIO{port}{bit}", "gpio{port.lower()}", "{bit}", "io"),')
            pincm = (ord(port) - ord("A")) * 16 + bit + 1
            default = f', default="{extra}"' if extra else ""
            rows.append((number, f'_io({number}, "{name}", "{port}", {bit}, {side}, {pincm}, [\n' + "\n".join(alts) + f"\n]{default}),"))
        elif kind == "Power" and full_name.startswith("VSS"):
            rows.append((number, f'_gnd({number}, "{full_name}", {side}),'))
        elif kind == "Power":
            rows.append((number, f'_pwr({number}, "{full_name}", {side}),'))
        else:
            rows.append((number, f'_spec({number}, "{full_name}", {side}),'))
    rows.sort()

    def _sort_key(name: str):
        match = re.match(r"([a-z_]+?)(\d*)$", name)
        return (match[1], int(match[2] or 0)) if match else (name, 0)

    peripherals = []
    for periph in sorted(used, key=_sort_key):
        signals = ", ".join(f'"{s}"' for s in sorted(used[periph], key=lambda s: (len(s), s) if periph.startswith("gpio") else (0, s)))
        peripherals.append(f'        Peripheral("{periph}", "{periph.upper()}", "", [{signals}], "", "&{periph}"),')

    layout = (
        "    Ball identifiers are encoded as row * 100 + column (A1 -> 101)."
        if bga else
        f"    Pin numbering follows the {package} package, counter-clockwise from pin 1."
    )
    note = f" plus {ccm} KB CCM RAM" if ccm else ""
    func = f"build_{board_id}"
    return f'''"""
{soc} - {package} board definition for the Pin Configurator.

Pinout and alternate functions from the STM32CubeMX MCU database ({ref_name}),
written by scripts/maintenance/generate_stm32_board_from_cubemx.py. Zephyr
binding metadata is left unset until an exact board/family mapping is selected.
"""

from src.board_schema import (
    BoardDef, Pin, AltFunction, Peripheral, ExternalDevice,
    PinKind, PinSide,
)


def _io(number, name, port, gpio, side, pincm, alts, default="Reset"):
    """Shorthand for an I/O pin with alt-functions."""
    return Pin(
        number=number,
        name=name,
        port=port,
        gpio_num=gpio,
        kind=PinKind.IO,
        side=side,
        default_function=default,
        alt_functions=[
            AltFunction(
                function_id=fid,
                pincm=pincm,
                name=n,
                peripheral=per,
                signal=sig,
                direction=d,
            )
            for fid, n, per, sig, d in alts
        ],
    )


def _pwr(number, name, side):
    return Pin(number=number, name=name, kind=PinKind.PWR, side=side)


def _gnd(number, name, side):
    return Pin(number=number, name=name, kind=PinKind.GND, side=side)


def _spec(number, name, side, default=""):
    return Pin(number=number, name=name, kind=PinKind.SPEC, side=side,
               default_function=default or name)


# Alt-function tuples: (AF number or -1 for GPIO, label, peripheral, signal, dir)
_AF = lambda fid, label, periph, sig, d="io": (fid, label, periph, sig, d)


def {func}() -> BoardDef:
    """
    Return the {soc} {package} board definition ({len(rows)} pins).

{layout}
    """
    L, B, R, T = PinSide.LEFT, PinSide.BOTTOM, PinSide.RIGHT, PinSide.TOP

    pins: list[Pin] = [
{chr(10).join(text for _, text in rows)}
    ]

    peripherals = [
{chr(10).join(peripherals)}
    ]

    external_devices: list[ExternalDevice] = []

    return BoardDef(
        soc="{soc}",
        board="{board_name}",
        vendor="st",
        package="{package}",
        pin_count={nominal},
        pins=pins,
        peripherals=peripherals,
        external_devices=external_devices,
        dts_soc_include="",
        dts_pinctrl_include="",
        pinctrl_header="",
        flash_size_kb={flash},
        sram_size_kb={ram + ccm},  # {ram} KB SRAM{note}
        clock_hz={clock_mhz}_000_000,
    )
'''


def main(argv: list[str]) -> None:
    if len(argv) not in (3, 4):
        raise SystemExit(__doc__)
    db, ref_name, board_id = Path(argv[0]), argv[1], argv[2]
    board_name = argv[3] if len(argv) == 4 else "lp_" + board_id.split("_")[0]
    out = ROOT / "boards" / f"{board_id}.py"
    out.write_text(generate(db, ref_name, board_id, board_name), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
